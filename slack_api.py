"""Slack API functions for posting and updating messages."""

import json
import logging
import os

import requests

logger = logging.getLogger(__name__)

# Environment variables
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_CHANNEL = os.environ.get("SLACK_CHANNEL", "")
# Debug mode: Set SLACK_DEBUG_MODE=true to log messages instead of sending them
SLACK_DEBUG_MODE = os.environ.get("SLACK_DEBUG_MODE", "false").lower() == "true"


def post_slack_message_via_webhook(message: dict) -> bool:
    """Post message to Slack via webhook (no interactive buttons supported)."""
    if SLACK_DEBUG_MODE:
        logger.info("🔍 DEBUG MODE: Would post message to Slack via webhook")
        logger.info("Message JSON:\n%s", json.dumps(message, indent=2))
        return True
    
    if not SLACK_WEBHOOK_URL:
        logger.warning("SLACK_WEBHOOK_URL not set; skipping Slack post.")
        return False
    
    try:
        response = requests.post(SLACK_WEBHOOK_URL, json=message)
        response.raise_for_status()
        logger.info("Posted message to Slack successfully")
        return True
    except requests.exceptions.HTTPError as e:
        logger.error("Error posting to Slack: %s - Response: %s", e, response.text if hasattr(e.response, 'text') else 'No response')
        return False
    except Exception as e:
        logger.error("Error posting to Slack: %s", e)
        return False


def post_slack_message_via_api(message: dict) -> bool:
    """Post message to Slack via chat.postMessage API (supports interactive buttons)."""
    if SLACK_DEBUG_MODE:
        logger.info("🔍 DEBUG MODE: Would post message to Slack via API")
        logger.info("Channel: %s", SLACK_CHANNEL)
        logger.info("Message JSON:\n%s", json.dumps(message, indent=2))
        return True
    
    if not SLACK_BOT_TOKEN:
        logger.warning("SLACK_BOT_TOKEN not set; cannot post via API.")
        return False
    
    try:
        blocks = message.get("blocks", [])
        block_count = len(blocks)
        
        # Validate block count
        if block_count > 50:
            logger.error(f"❌ ERROR: Message has {block_count} blocks (Slack limit: 50)")
            return False
        
        response = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={
                "Authorization": f"Bearer {SLACK_BOT_TOKEN}",
                "Content-Type": "application/json"
            },
            json={
                "channel": SLACK_CHANNEL,
                "blocks": blocks,
                "text": message.get("text", "Weekly Pipedrive Deal Updates")
            }
        )
        
        # Try to parse JSON response
        try:
            result = response.json()
        except ValueError:
            logger.error("Slack API returned non-JSON response: %s", response.text)
            return False
        
        if result.get("ok"):
            logger.info("Posted message to Slack via API successfully")
            return True
        else:
            error_msg = result.get("error", "unknown")
            logger.error("Slack API error: %s", error_msg)
            
            # Log detailed error information if available
            if "response_metadata" in result:
                metadata = result.get("response_metadata", {})
                if "messages" in metadata:
                    logger.error("Slack error details: %s", metadata.get("messages", []))
            
            if error_msg == "invalid_blocks":
                logger.error("Invalid blocks error. Check Slack API response for details.")
            return False
    except Exception as e:
        logger.error("Error posting to Slack via API: %s", e)
        return False


def post_slack_message(message: dict) -> bool:
    """
    Post message to Slack.
    Prefers API (supports buttons) if bot token is set, otherwise uses webhook (no buttons).
    """
    # Prefer API if bot token is available (supports buttons)
    if SLACK_BOT_TOKEN:
        # Use API which supports buttons
        return post_slack_message_via_api(message)
    elif SLACK_WEBHOOK_URL:
        # Webhook doesn't support buttons, remove them
        webhook_message = message.copy()
        webhook_blocks = [block for block in message.get("blocks", []) if block.get("type") != "actions"]
        webhook_message["blocks"] = webhook_blocks
        return post_slack_message_via_webhook(webhook_message)
    else:
        logger.warning("Neither SLACK_WEBHOOK_URL nor SLACK_BOT_TOKEN set; cannot post to Slack.")
        return False


def update_slack_message(channel: str, ts: str, message: dict) -> bool:
    """Update existing Slack message using chat.update API."""
    if SLACK_DEBUG_MODE:
        logger.info("🔍 DEBUG MODE: Would update Slack message")
        logger.info("Channel: %s, Timestamp: %s", channel, ts)
        logger.info("Message JSON:\n%s", json.dumps(message, indent=2))
        return True
    
    if not SLACK_BOT_TOKEN:
        logger.warning("SLACK_BOT_TOKEN not set; cannot update message.")
        return False
    
    try:
        response = requests.post(
            "https://slack.com/api/chat.update",
            headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"},
            json={
                "channel": channel,
                "ts": ts,
                "blocks": message.get("blocks", [])
            }
        )
        response.raise_for_status()
        result = response.json()
        
        if result.get("ok"):
            logger.info("Updated Slack message successfully")
            return True
        else:
            logger.error("Slack API error: %s", result.get("error"))
            return False
    except Exception as e:
        logger.error("Error updating Slack message: %s", e)
        return False
