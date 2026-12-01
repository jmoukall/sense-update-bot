"""Slack message formatting functions using Block Kit."""

import logging
from datetime import date
from typing import Dict, List

logger = logging.getLogger(__name__)


def format_currency(value: float) -> str:
    """Format currency value."""
    return f"${value:,.0f}"


def format_percent(value: float) -> str:
    """Format percentage with emoji indicator. Handles None for N/A cases."""
    if value is None:
        return "➡️ N/A"
    sign = "+" if value >= 0 else ""
    emoji = "📈" if value > 0 else "📉" if value < 0 else "➡️"
    return f"{emoji} {sign}{value:.1f}%"


def format_week_date(date_obj: date) -> str:
    """Format date for week display."""
    return date_obj.strftime("%B %d, %Y")


def create_expanded_section(section_type: str, items: List[Dict]) -> List[Dict]:
    """
    Create expanded blocks for a section (mobile-optimized: single column).
    Each deal gets its own section for better mobile readability.
    
    Limits to 20 deals per section to prevent exceeding Slack's 50 block limit.
    """
    blocks = []
    MAX_DEALS_TO_SHOW = 20  # Limit to prevent exceeding 50 block limit
    
    # Truncate items if needed
    items_to_show = items[:MAX_DEALS_TO_SHOW]
    remaining_count = len(items) - len(items_to_show)
    
    if section_type == "new_deals":
        for deal in items_to_show:
            deal_id = deal.get("id", "N/A")
            title = deal.get("title", "Untitled Deal")
            value = deal.get("value", 0)
            owner = deal.get("owner_name", "Unassigned")
            
            # Truncate title if too long (max ~200 chars to stay under 3000 char limit)
            title_display = title[:200] + "..." if len(title) > 200 else title
            
            # Single-column layout - better for mobile
            # Slack section text limit: 3000 characters
            text = f"*Deal #{deal_id}*\n{title_display}\n💰 *Value:* {format_currency(float(value))}\n👤 *Owner:* {owner}"
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": text[:3000]  # Enforce Slack limit
                }
            })
        
        # Add note if truncated
        if remaining_count > 0:
            blocks.append({
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"*...and {remaining_count} more deal{'s' if remaining_count != 1 else ''}*"}]
            })
    
    elif section_type == "increased":
        for item in items_to_show:
            deal = item.get("deal", {})
            delta = item.get("delta", 0)
            deal_id = deal.get("id", "N/A")
            title = deal.get("title", "Untitled Deal")
            value = deal.get("value", 0)
            
            # Truncate title if too long
            title_display = title[:200] + "..." if len(title) > 200 else title
            
            text = f"*Deal #{deal_id}*\n{title_display}\n💰 *Value:* {format_currency(float(value))}\n📊 *Increase:* +{format_currency(delta)}"
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": text[:3000]  # Enforce Slack limit
                }
            })
        
        if remaining_count > 0:
            blocks.append({
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"*...and {remaining_count} more deal{'s' if remaining_count != 1 else ''}*"}]
            })
    
    elif section_type == "decreased":
        for item in items_to_show:
            deal = item.get("deal", {})
            delta = item.get("delta", 0)
            deal_id = deal.get("id", "N/A")
            title = deal.get("title", "Untitled Deal")
            value = deal.get("value", 0)
            
            # Truncate title if too long
            title_display = title[:200] + "..." if len(title) > 200 else title
            
            text = f"*Deal #{deal_id}*\n{title_display}\n💰 *Value:* {format_currency(float(value))}\n📊 *Decrease:* {format_currency(delta)}"
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": text[:3000]  # Enforce Slack limit
                }
            })
        
        if remaining_count > 0:
            blocks.append({
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"*...and {remaining_count} more deal{'s' if remaining_count != 1 else ''}*"}]
            })
    
    return blocks


def create_slack_message(diff: Dict, week_date: str, expanded_sections: List[str] = None) -> Dict:
    """Create Slack message with expandable sections."""
    if expanded_sections is None:
        expanded_sections = []
    
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "📊 Weekly Pipedrive Deal Updates"
            }
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"Week of {week_date}"}]
        },
        {"type": "divider"}
    ]
    
    # Pipeline metrics section (mobile-friendly: fields auto-stack on mobile)
    pipeline_metrics = diff.get("pipeline_metrics")
    if pipeline_metrics:
        unweighted = pipeline_metrics.get("unweighted", {})
        weighted = pipeline_metrics.get("weighted", {})
        
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*📊 Pipeline Overview*"}
        })
        
        # Fields automatically stack vertically on mobile in Slack
        # Slack field text limit: 2000 characters per field
        # Show previous value for context if available
        unweighted_prev = unweighted.get('previous', 0)
        weighted_prev = weighted.get('previous', 0)
        
        if unweighted_prev > 0:
            unweighted_text = f"*Unweighted*\n{format_currency(unweighted.get('current', 0))}\n*Previous:* {format_currency(unweighted_prev)}\n{format_percent(unweighted.get('percent_change', 0))}"
        else:
            unweighted_text = f"*Unweighted*\n{format_currency(unweighted.get('current', 0))}\n{format_percent(unweighted.get('percent_change', 0))}"
        
        if weighted_prev > 0:
            weighted_text = f"*Weighted*\n{format_currency(weighted.get('current', 0))}\n*Previous:* {format_currency(weighted_prev)}\n{format_percent(weighted.get('percent_change', 0))}"
        else:
            weighted_text = f"*Weighted*\n{format_currency(weighted.get('current', 0))}\n{format_percent(weighted.get('percent_change', 0))}"
        
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": unweighted_text[:2000]  # Enforce Slack limit
                },
                {
                    "type": "mrkdwn",
                    "text": weighted_text[:2000]  # Enforce Slack limit
                }
            ]
        })
        blocks.append({"type": "divider"})
    
    # New deals section (mobile-friendly: button below text)
    new_count = len(diff.get("new_deals", []))
    is_expanded = "new_deals" in expanded_sections
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*🆕 New Deals ({new_count})*" if is_expanded else f"*🆕 New Deals: {new_count}*"
        }
    })
    
    # Button in separate actions block - better for mobile
    # Only show button if there are deals to view
    if new_count > 0 or is_expanded:
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "Hide Details" if is_expanded else "View Details",
                        "emoji": True
                    },
                    "value": "collapse_new_deals" if is_expanded else "expand_new_deals",
                    "action_id": "collapse_new_deals" if is_expanded else "expand_new_deals"
                }
            ]
        })
    
    if is_expanded and new_count > 0:
        blocks.extend(create_expanded_section("new_deals", diff.get("new_deals", [])))
    
    # Increased deals section (mobile-friendly: button below text)
    increased_count = len(diff.get("increased", []))
    is_expanded = "increased" in expanded_sections
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*📈 Value Increased ({increased_count})*" if is_expanded else f"*📈 Value Increased: {increased_count} deal{'s' if increased_count != 1 else ''}*"
        }
    })
    
    # Only show button if there are deals to view
    if increased_count > 0 or is_expanded:
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "Hide Details" if is_expanded else "View Details",
                        "emoji": True
                    },
                    "value": "collapse_increased" if is_expanded else "expand_increased",
                    "action_id": "collapse_increased" if is_expanded else "expand_increased"
                }
            ]
        })
    
    if is_expanded and increased_count > 0:
        blocks.extend(create_expanded_section("increased", diff.get("increased", [])))
    
    # Decreased deals section (mobile-friendly: button below text)
    decreased_count = len(diff.get("decreased", []))
    is_expanded = "decreased" in expanded_sections
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*📉 Value Decreased ({decreased_count})*" if is_expanded else f"*📉 Value Decreased: {decreased_count} deal{'s' if decreased_count != 1 else ''}*"
        }
    })
    
    # Only show button if there are deals to view
    if decreased_count > 0 or is_expanded:
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "Hide Details" if is_expanded else "View Details",
                        "emoji": True
                    },
                    "value": "collapse_decreased" if is_expanded else "expand_decreased",
                    "action_id": "collapse_decreased" if is_expanded else "expand_decreased"
                }
            ]
        })
    
    if is_expanded and decreased_count > 0:
        blocks.extend(create_expanded_section("decreased", diff.get("decreased", [])))
    
    # Summary section
    blocks.append({"type": "divider"})
    
    summary_lines = []
    if new_count > 0:
        summary_lines.append(f"• {new_count} new deal{'s' if new_count != 1 else ''} added")
    if increased_count > 0:
        summary_lines.append(f"• {increased_count} deal{'s' if increased_count != 1 else ''} increased in value")
    if decreased_count > 0:
        summary_lines.append(f"• {decreased_count} deal{'s' if decreased_count != 1 else ''} decreased in value")
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*Summary*\n" + "\n".join(summary_lines) if summary_lines else "*No changes this week*"
        }
    })
    
    return {"text": "Weekly Pipedrive Deal Updates", "blocks": blocks}


def create_webhook_compatible_message(diff: Dict, week_date: str) -> Dict:
    """
    Create a webhook-compatible message (no interactive buttons).
    Webhooks don't support buttons, so we create a simple message.
    """
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "📊 Weekly Pipedrive Deal Updates"
            }
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"Week of {week_date}"}]
        },
        {"type": "divider"}
    ]
    
    # Pipeline metrics
    pipeline_metrics = diff.get("pipeline_metrics")
    if pipeline_metrics:
        unweighted = pipeline_metrics.get("unweighted", {})
        weighted = pipeline_metrics.get("weighted", {})
        
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*📊 Pipeline Overview*"}
        })
        
        # Fields - enforce 2000 character limit per field
        # Show previous value for context if available
        unweighted_prev = unweighted.get('previous', 0)
        weighted_prev = weighted.get('previous', 0)
        
        if unweighted_prev > 0:
            unweighted_text = f"*Unweighted*\n{format_currency(unweighted.get('current', 0))}\n*Previous:* {format_currency(unweighted_prev)}\n{format_percent(unweighted.get('percent_change', 0))}"
        else:
            unweighted_text = f"*Unweighted*\n{format_currency(unweighted.get('current', 0))}\n{format_percent(unweighted.get('percent_change', 0))}"
        
        if weighted_prev > 0:
            weighted_text = f"*Weighted*\n{format_currency(weighted.get('current', 0))}\n*Previous:* {format_currency(weighted_prev)}\n{format_percent(weighted.get('percent_change', 0))}"
        else:
            weighted_text = f"*Weighted*\n{format_currency(weighted.get('current', 0))}\n{format_percent(weighted.get('percent_change', 0))}"
        
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": unweighted_text[:2000]  # Enforce Slack limit
                },
                {
                    "type": "mrkdwn",
                    "text": weighted_text[:2000]  # Enforce Slack limit
                }
            ]
        })
        blocks.append({"type": "divider"})
    
    # Deal sections (no buttons for webhook)
    new_count = len(diff.get("new_deals", []))
    increased_count = len(diff.get("increased", []))
    decreased_count = len(diff.get("decreased", []))
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*🆕 New Deals: {new_count}*"
        }
    })
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*📈 Value Increased: {increased_count} deal{'s' if increased_count != 1 else ''}*"
        }
    })
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": f"*📉 Value Decreased: {decreased_count} deal{'s' if decreased_count != 1 else ''}*"
        }
    })
    
    # Summary
    blocks.append({"type": "divider"})
    summary_lines = []
    if new_count > 0:
        summary_lines.append(f"• {new_count} new deal{'s' if new_count != 1 else ''} added")
    if increased_count > 0:
        summary_lines.append(f"• {increased_count} deal{'s' if increased_count != 1 else ''} increased in value")
    if decreased_count > 0:
        summary_lines.append(f"• {decreased_count} deal{'s' if decreased_count != 1 else ''} decreased in value")
    
    # Summary text - enforce 3000 character limit
    summary_text = f"*Summary*\n" + "\n".join(summary_lines) if summary_lines else "*No changes this week*"
    
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": summary_text[:3000]  # Enforce Slack limit
        }
    })
    
    # Validate block count (Slack limit: 50 blocks)
    MAX_BLOCKS = 50
    if len(blocks) > MAX_BLOCKS:
        logger.warning(f"⚠️ Message has {len(blocks)} blocks, truncating to {MAX_BLOCKS} (Slack limit)")
        blocks = blocks[:MAX_BLOCKS]
        # Add a note that message was truncated
        blocks.append({
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": "*⚠️ Message truncated due to Slack block limit*"}]
        })
    
    return {"text": "Weekly Pipedrive Deal Updates", "blocks": blocks}
