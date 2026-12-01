"""
AWS Lambda function for weekly SENSE pipeline updates posted to Slack.

Fetches deals from Pipedrive, compares against last week's snapshot in
DynamoDB, and posts a summary to Slack.  Also handles Slack button
interactions to expand/collapse deal detail sections.
"""

import json
import logging
import os
import urllib.parse

import requests
from datetime import date, timedelta

from dynamodb_storage import load_snapshot, save_snapshot
from slack_formatters import create_slack_message, format_week_date
from slack_api import post_slack_message, update_slack_message

logger = logging.getLogger()
logger.setLevel(logging.INFO)

PIPEDRIVE_BASE_URL = os.environ.get("PIPEDRIVE_BASE_URL", "")
PIPEDRIVE_API_TOKEN = os.environ.get("PIPEDRIVE_API_TOKEN", "")

EXCLUDED_STAGES = {11, 59, 60}


def _api_response(status=200, body=""):
    """Format response for API Gateway."""
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": body if isinstance(body, str) else json.dumps(body),
    }


def lambda_handler(event, context):
    """Route to weekly update or interaction handler based on event shape."""
    body = event.get("body", "")

    # Decode base64 if API Gateway encoded it
    if event.get("isBase64Encoded") and body:
        import base64
        body = base64.b64decode(body).decode("utf-8")

    if body and "payload" in body:
        return _handle_interaction(body)

    if event.get("action") == "seed_snapshot":
        return _seed_last_week_snapshot()

    return _handle_weekly_update()


def _seed_last_week_snapshot():
    """
    Save the current Pipedrive deals as last week's snapshot.
    Invoke with {"action": "seed_snapshot"} to create test baseline data.
    Next time the weekly update runs, it will compare against this.
    """
    today = date.today()
    last_week = (today - timedelta(days=7)).isoformat()

    response = requests.get(
        PIPEDRIVE_BASE_URL + "/v2/deals",
        params={"api_token": PIPEDRIVE_API_TOKEN, "filter_id": 2512, "limit": 500},
    )
    deals_data = response.json().get("data", [])

    snapshot = {}
    for deal in deals_data:
        if deal["pipeline_id"] == 1:
            snapshot[str(deal["id"])] = deal

    save_snapshot(last_week, snapshot)
    logger.info("Seeded snapshot for %s with %d deals", last_week, len(snapshot))

    return _api_response(200, {"seeded": last_week, "deal_count": len(snapshot)})


def _handle_weekly_update():
    """Fetch deals, diff against last week, post to Slack, save snapshot."""
    today = date.today()
    last_week = (today - timedelta(days=7)).isoformat()

    # --- Fetch deals from Pipedrive (filter_id=2057) ---
    response = requests.get(
        PIPEDRIVE_BASE_URL + "/v2/deals",
        params={"api_token": PIPEDRIVE_API_TOKEN, "filter_id": 2512, "limit": 500},
    )
    deals_data = response.json().get("data", [])

    # --- Fetch stages for probabilities ---
    stages_response = requests.get(
        PIPEDRIVE_BASE_URL + "/v2/stages",
        params={"api_token": PIPEDRIVE_API_TOKEN},
    )
    stages_by_id = {
        str(s["id"]): s for s in stages_response.json().get("data", [])
    }

    # --- Filter to SENSE pipeline (id=1), compute totals ---
    sense_deals = [d for d in deals_data if d["pipeline_id"] == 1]
    current_snapshot = {}
    total_value = 0
    weighted_value = 0

    for deal in sense_deals:
        deal_id = str(deal["id"])
        value = deal["value"]
        current_snapshot[deal_id] = deal

        if deal["stage_id"] not in EXCLUDED_STAGES:
            total_value += value
            prob = stages_by_id[str(deal["stage_id"])]["deal_probability"] / 100
            weighted_value += value * prob

    logger.info("Deals: %d | Value: %s | Weighted: %s",
                len(sense_deals), total_value, weighted_value)

    # --- Load last week's snapshot from DynamoDB ---
    last_snapshot = load_snapshot(last_week)
    prev_total = 0
    prev_weighted = 0

    for deal_id, deal in last_snapshot.items():
        if deal.get("stage_id") not in EXCLUDED_STAGES:
            v = deal.get("value", 0)
            prev_total += v
            stage_info = stages_by_id.get(str(deal.get("stage_id")))
            if stage_info:
                prev_weighted += v * stage_info["deal_probability"] / 100

    # --- Diff current vs last week ---
    new_deals = []
    increased = []
    decreased = []

    for deal_id, deal in current_snapshot.items():
        prev = last_snapshot.get(deal_id)
        if not prev:
            new_deals.append(deal)
            continue
        delta = deal["value"] - prev.get("value", 0)
        if delta > 0:
            increased.append({"deal": deal, "delta": delta})
        elif delta < 0:
            decreased.append({"deal": deal, "delta": delta})

    def pct(curr, prev):
        return (curr - prev) / prev * 100 if prev > 0 else None

    diff = {
        "new_deals": new_deals,
        "increased": increased,
        "decreased": decreased,
        "pipeline_metrics": {
            "unweighted": {
                "current": total_value,
                "previous": prev_total,
                "delta": total_value - prev_total,
                "percent_change": pct(total_value, prev_total),
            },
            "weighted": {
                "current": weighted_value,
                "previous": prev_weighted,
                "delta": weighted_value - prev_weighted,
                "percent_change": pct(weighted_value, prev_weighted),
            },
        },
    }

    # --- Post to Slack ---
    week_date = format_week_date(today)
    message = create_slack_message(diff, week_date)
    posted = post_slack_message(message)

    # --- Save today's snapshot + diff to DynamoDB ---
    save_snapshot(today.isoformat(), current_snapshot)
    save_snapshot("diff-" + today.isoformat(), diff)

    return _api_response(200, {"posted": posted})


def _handle_interaction(body):
    """
    Handle Slack button clicks (View Details / Hide Details).

    Slack POSTs a URL-encoded body with a `payload` field containing JSON.
    We parse the action, toggle the section, re-render, and chat.update.
    """
    try:
        parsed = urllib.parse.parse_qs(body)
        payload = json.loads(parsed["payload"][0])

        action_id = payload["actions"][0]["action_id"]
        channel_id = payload["channel"]["id"]
        message_ts = payload["message"]["ts"]

        # Figure out which sections are currently expanded by inspecting
        # the existing message's action buttons. If a button says "collapse_X",
        # that section X is currently expanded.
        expanded = set()
        for block in payload["message"].get("blocks", []):
            if block.get("type") == "actions":
                for el in block.get("elements", []):
                    aid = el.get("action_id", "")
                    if aid.startswith("collapse_"):
                        expanded.add(aid.replace("collapse_", ""))

        # Toggle the clicked section
        section = action_id.replace("expand_", "").replace("collapse_", "")
        if section in expanded:
            expanded.discard(section)
        else:
            expanded.add(section)

        # Load the saved diff (try today, then yesterday)
        today = date.today()
        diff = load_snapshot("diff-" + today.isoformat())
        if not diff:
            yesterday = (today - timedelta(days=1)).isoformat()
            diff = load_snapshot("diff-" + yesterday)
        if not diff:
            logger.error("No saved diff found to re-render message")
            return _api_response(200, "")

        # Re-render with toggled sections and update the message in place
        week_date = format_week_date(today)
        message = create_slack_message(diff, week_date, expanded_sections=list(expanded))
        update_slack_message(channel_id, message_ts, message)

    except Exception as e:
        logger.exception("Interaction handler error: %s", e)

    # Slack expects 200 with empty body to acknowledge
    return _api_response(200, "")
