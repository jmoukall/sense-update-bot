"""Pipeline calculation functions for weighted values and snapshot diffs."""

import json
import logging
from datetime import datetime, date, timedelta

logger = logging.getLogger(__name__)


def calculate_weighted_value(deal: dict) -> float:
    """Calculate weighted pipeline value: deal value * (probability / 100)."""
    value = float(deal.get("value") or 0)
    probability = deal.get("probability")
    
    if probability is not None:
        prob_decimal = float(probability) / 100.0
        return value * prob_decimal
    
    logger.warning("No probability found for deal %s, assuming 100%%", deal.get("id"))
    return value


def parse_pipedrive_date(date_str):
    """Parse Pipedrive date string (ISO format or timestamp) to date object."""
    if not date_str:
        return None
    
    try:
        # Try ISO format first (e.g., "2026-02-09T10:00:00" or "2026-02-09T10:00:00.000Z")
        if isinstance(date_str, str) and 'T' in date_str:
            # Extract just the date part before 'T'
            date_part = date_str.split('T')[0]
            return datetime.fromisoformat(date_part).date()
        # Try timestamp (Unix timestamp as string or number)
        # Pipedrive often returns timestamps in seconds
        elif isinstance(date_str, (int, float)):
            timestamp = float(date_str)
            # Check if it's in seconds (10 digits) or milliseconds (13 digits)
            if timestamp > 1e12:  # Likely milliseconds
                timestamp = timestamp / 1000.0
            return datetime.fromtimestamp(timestamp).date()
        elif isinstance(date_str, str) and date_str.isdigit():
            timestamp = float(date_str)
            # Check if it's in seconds (10 digits) or milliseconds (13 digits)
            if timestamp > 1e12:  # Likely milliseconds
                timestamp = timestamp / 1000.0
            return datetime.fromtimestamp(timestamp).date()
        # Try direct date parsing (YYYY-MM-DD format)
        elif isinstance(date_str, str) and len(date_str) >= 10:
            try:
                return datetime.strptime(date_str[:10], "%Y-%m-%d").date()
            except ValueError:
                pass
        # Try direct date parsing
        return datetime.fromisoformat(str(date_str)).date()
    except (ValueError, TypeError, AttributeError):
        return None


def is_deal_in_week(deal: dict, week_start: date, week_end: date) -> bool:
    """Check if deal was created or updated during the week."""
    add_time_raw = deal.get("add_time")
    update_time_raw = deal.get("update_time")
    add_time = parse_pipedrive_date(add_time_raw)
    update_time = parse_pipedrive_date(update_time_raw)
    
    
    # Deal is in week if:
    # 1. Created during the week, OR
    # 2. Updated during the week
    if add_time and week_start <= add_time <= week_end:
        return True
    if update_time and week_start <= update_time <= week_end:
        return True
    
    return False


def diff_snapshots(last: dict, current: dict, week_start: date = None, week_end: date = None) -> dict:
    """
    Compute changes between snapshots, including pipeline metrics.
    
    Pipeline metrics are calculated from ALL current deals (total pipeline value).
    The week_start/week_end parameters are kept for compatibility but not used for filtering.
    """
    new_deals = []
    increased = []
    decreased = []

    # Detect if last snapshot has values in cents (old format before conversion fix)
    # If average deal value is > $100,000, it's likely in cents
    if last:
        sample_values = [float(deal.get("value", 0) or 0) for deal in list(last.values())[:10]]
        avg_value = sum(sample_values) / len(sample_values) if sample_values else 0
        if avg_value > 100000:  # If average is > $100k, likely in cents
            logger.warning("⚠️ Detected old snapshot format (values in cents). Converting to dollars...")
            # Convert all values in last snapshot from cents to dollars
            converted_last = {}
            for deal_id, deal in last.items():
                converted_deal = deal.copy()
                old_value = float(deal.get("value", 0) or 0)
                converted_deal["value"] = old_value / 100.0
                converted_last[deal_id] = converted_deal
            last = converted_last
            logger.info("Converted %d deals from cents to dollars", len(converted_last))

    # Filter deals to only those created/updated during the week (if week dates provided)
    filtered_current = current
    if week_start and week_end:
        filtered_current = {}
        deals_in_week_by_add = 0
        deals_in_week_by_update = 0
        deals_excluded = 0
        for deal_id, deal in current.items():
            if is_deal_in_week(deal, week_start, week_end):
                filtered_current[deal_id] = deal
                # Count why it's included
                add_time = parse_pipedrive_date(deal.get("add_time"))
                update_time = parse_pipedrive_date(deal.get("update_time"))
                if add_time and week_start <= add_time <= week_end:
                    deals_in_week_by_add += 1
                elif update_time and week_start <= update_time <= week_end:
                    deals_in_week_by_update += 1
            else:
                deals_excluded += 1
        
        logger.info("Week filter: %d included (%d by add_time, %d by update_time), %d excluded", 
                   len(filtered_current), deals_in_week_by_add, deals_in_week_by_update, deals_excluded)
    
    # Calculate pipeline metrics from filtered deals (only deals in the week)
    current_unweighted = 0.0
    current_weighted = 0.0
    
    # Calculate last week's total pipeline (from deals in last week's date range)
    last_unweighted = 0.0
    last_weighted = 0.0
    
    if week_start and week_end:
        # Filter last week's deals to same week range (7 days earlier)
        last_week_start = week_start - timedelta(days=7)
        last_week_end = week_end - timedelta(days=7)
        filtered_last = {}
        for deal_id, deal in last.items():
            if is_deal_in_week(deal, last_week_start, last_week_end):
                filtered_last[deal_id] = deal
                value = float(deal.get("value", 0) or 0)
                last_unweighted += value
                last_weighted += calculate_weighted_value(deal)
    else:
        # No week filter, use all deals
        for deal_id, deal in last.items():
            value = float(deal.get("value", 0) or 0)
            last_unweighted += value
            last_weighted += calculate_weighted_value(deal)

    # Calculate current week's total pipeline (from filtered deals)
    for deal_id, current_deal in filtered_current.items():
        value = float(current_deal.get("value") or 0)
        current_unweighted += value
        weighted_val = calculate_weighted_value(current_deal)
        current_weighted += weighted_val
    
    # Log deal counts for debugging
    if week_start and week_end:
        logger.info("Deals in week (%s to %s): %d out of %d total deals", 
                    week_start.isoformat(), week_end.isoformat(), 
                    len(filtered_current), len(current))
    
    # For diff tracking, use all deals (not filtered) to track changes
    for deal_id, current_deal in current.items():
        previous_deal = last.get(deal_id)
        if not previous_deal:
            new_deals.append(current_deal)
            continue

        prev_value = float(previous_deal.get("value") or 0)
        curr_value = float(current_deal.get("value") or 0)
        delta = curr_value - prev_value
        if delta > 0:
            increased.append({"deal": current_deal, "delta": delta})
        elif delta < 0:
            decreased.append({"deal": current_deal, "delta": delta})
    
    # Log pipeline metrics summary
    if week_start and week_end:
        logger.info("Pipeline metrics (week %s to %s): Unweighted=$%.2f, Weighted=$%.2f (from %d deals)", 
                    week_start.isoformat(), week_end.isoformat(), current_unweighted, current_weighted, len(filtered_current))
    else:
        logger.info("Pipeline metrics: Unweighted=$%.2f, Weighted=$%.2f (from %d deals)", 
                    current_unweighted, current_weighted, len(current))

    unweighted_delta = current_unweighted - last_unweighted
    weighted_delta = current_weighted - last_weighted
    
    # Calculate percentage change, handling edge cases:
    # - If previous was 0, show "N/A" (represented as None)
    # - Cap extremely high percentages at 999% to avoid misleading values
    # - Only calculate if previous value is meaningful (> $100 to avoid tiny denominators)
    if last_unweighted > 100:
        unweighted_percent = (unweighted_delta / last_unweighted * 100)
        # Cap at 999% to avoid misleading percentages
        if unweighted_percent > 999:
            unweighted_percent = 999.0
        elif unweighted_percent < -999:
            unweighted_percent = -999.0
    elif last_unweighted == 0:
        # Previous was 0, can't calculate meaningful percentage
        unweighted_percent = None  # Will be displayed as "N/A"
    else:
        # Previous was very small (< $100), set to 0 to avoid misleading percentages
        unweighted_percent = 0.0
    
    if last_weighted > 100:
        weighted_percent = (weighted_delta / last_weighted * 100)
        # Cap at 999% to avoid misleading percentages
        if weighted_percent > 999:
            weighted_percent = 999.0
        elif weighted_percent < -999:
            weighted_percent = -999.0
    elif last_weighted == 0:
        # Previous was 0, can't calculate meaningful percentage
        weighted_percent = None  # Will be displayed as "N/A"
    else:
        # Previous was very small (< $100), set to 0 to avoid misleading percentages
        weighted_percent = 0.0

    return {
        "new_deals": new_deals,
        "increased": increased,
        "decreased": decreased,
        "pipeline_metrics": {
            "unweighted": {
                "current": current_unweighted,
                "previous": last_unweighted,
                "delta": unweighted_delta,
                "percent_change": unweighted_percent
            },
            "weighted": {
                "current": current_weighted,
                "previous": last_weighted,
                "delta": weighted_delta,
                "percent_change": weighted_percent
            }
        }
    }
