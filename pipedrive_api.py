"""Pipedrive API functions for fetching deals and stages."""

import json
import logging
import os
import random

import requests

logger = logging.getLogger(__name__)

# Environment variables
PIPEDRIVE_API_TOKEN = os.environ.get("PIPEDRIVE_API_TOKEN", "")
PIPEDRIVE_BASE_URL = os.environ.get("PIPEDRIVE_BASE_URL", "https://api.pipedrive.com")
user_map = json.loads(os.environ['USER_MAP'])


def fetch_pipedrive_stages(api_token: str, pipeline_id: int, base_url: str = PIPEDRIVE_BASE_URL) -> dict:
    """Fetch pipeline stages from Pipedrive to get their probabilities for a specific pipeline."""
    stages_map = {}
    
    try:
        stages_url = f"{base_url}/v2/stages"
        stages_response = requests.get(
            stages_url,
            params={"api_token": api_token, "pipeline_id": pipeline_id}
        )
        stages_response.raise_for_status()
        stages_data = stages_response.json()
        
        for stage in stages_data.get("data", []):
            stage_id = stage.get("id")
            probability = float(stage.get("deal_probability"))
            stages_map[stage_id] = probability
        
        return stages_map
    
    except Exception as e:
        logger.error("Error fetching Pipedrive stages for pipeline %d: %s", pipeline_id, e)
        return {}


def fetch_current_deals() -> dict:
    """Fetch current deals from Pipedrive API, filtered by SENSE pipeline."""
    if not PIPEDRIVE_API_TOKEN:
        logger.warning("PIPEDRIVE_API_TOKEN not set; returning empty deals.")
        logger.warning("   Set PIPEDRIVE_API_TOKEN environment variable in Lambda configuration.")
        return {}
    
    deals = {}
    
    try:
        # SENSE pipeline ID is 1 (configurable via environment variable)
        pipeline_id = int(os.environ.get("PIPEDRIVE_PIPELINE_ID", "1"))
        logger.info("Fetching deals from SENSE pipeline (ID: %d)", pipeline_id)
        
        # Fetch stages for the SENSE pipeline
        stages_map = fetch_pipedrive_stages(PIPEDRIVE_API_TOKEN, pipeline_id, PIPEDRIVE_BASE_URL)
        
        deals_url = f"{PIPEDRIVE_BASE_URL}/v2/deals"
        
        # Option to fetch all deals or just open deals
        # Set FETCH_ALL_DEALS=true to include won/lost deals
        fetch_all_deals = os.environ.get("FETCH_ALL_DEALS", "false").lower() == "true"
        
        limit = 500
        while True:
            params = {
                "api_token": PIPEDRIVE_API_TOKEN,
                "pipeline_id": pipeline_id,  # Filter by SENSE pipeline
                "limit": limit,
            }
            
            # Only filter by status if not fetching all deals
            if not fetch_all_deals:
                params["status"] = "open"  # Only open deals
            
            response = requests.get(
                deals_url,
                params=params,
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            # Check for API errors
            if not data.get("success", True):
                error = data.get("error", "Unknown error")
                logger.error("Pipedrive API returned error: %s", error)
                break
            
            deals_data = data.get("data", [])
            if not deals_data:
                break
            
            # Check if we should convert from cents to dollars
            # Pipedrive typically returns values in cents, but let's make it configurable
            # Set CONVERT_CENTS_TO_DOLLARS=false if your API returns dollars directly
            convert_cents = os.environ.get("CONVERT_CENTS_TO_DOLLARS", "true").lower() == "true"
            
            # Log sample deals' raw values for diagnostic (only on first page)
            if deals_data and len(deals_data) > 0:
                # Find first deal with non-zero value
                for deal in deals_data[:10]:
                    raw_val = float(deal.get("value", 0) or 0)
                    if raw_val > 0:
                        logger.info("Sample deal raw value: %s (ID: %s, converting: %s)", 
                                   raw_val, deal.get("id"), convert_cents)
                        break
            
            for deal in deals_data:
                deal_id = str(deal.get("id"))
                stage_id = deal.get("stage_id")
                probability = stages_map.get(stage_id, 0.0)
                
                # Get raw value from API
                raw_value = float(deal.get("value", 0) or 0)
                
                # Pipedrive API typically returns values in cents (smallest currency unit)
                # For USD: 10000 cents = $100.00
                # Convert based on environment variable setting
                if convert_cents:
                    value_in_dollars = raw_value / 100.0
                else:
                    value_in_dollars = raw_value
                
                deals[deal_id] = {
                    "id": deal_id,
                    "title": deal.get("title", "Untitled Deal"),
                    "value": value_in_dollars,
                    "stage_id": stage_id,
                    "probability": probability,
                    "owner_name": user_map.get(deal.get("owner_id"), "Unassigned"),
                    "currency": deal.get("currency", "USD"),
                    "status": deal.get("status", "open"),
                    "add_time": deal.get("add_time"),
                    "update_time": deal.get("update_time"),
                }
            
            pagination = data.get("additional_data", {}).get("pagination", {})
            logger.info("Pagination: page_deals=%d, total_so_far=%d, more_items=%s, next_start=%s", 
                       len(deals_data), len(deals), 
                       pagination.get("more_items_in_collection", False),
                       pagination.get("next_start"))
            
            if not pagination.get("more_items_in_collection", False):
                break
            
            # Update start for next page (critical for pagination to work)
            next_start = pagination.get("next_start", 0)
            if next_start == 0:
                logger.warning("Pagination says more items but next_start is 0, stopping")
                break
            start = next_start  # Update start variable for next iteration
            
        
        # Calculate total raw value sum for diagnostic
        total_raw_sum = sum(float(d.get("value", 0) or 0) for d in deals.values())
        logger.info("Fetched %d deals, total value sum: $%.2f", len(deals), total_raw_sum)
        
        if len(deals) == 0:
            logger.warning("⚠️ No deals found! Possible reasons:")
            if not fetch_all_deals:
                logger.warning("   1. No open deals in Pipedrive (status='open')")
                logger.warning("   2. Set FETCH_ALL_DEALS=true to include won/lost deals")
            else:
                logger.warning("   1. No deals at all in Pipedrive")
            logger.warning("   3. Check PIPEDRIVE_API_TOKEN is correct")
            logger.warning("   4. Check Pipedrive API response above for errors")
        
        return deals
    
    except requests.exceptions.HTTPError as e:
        logger.error("HTTP error fetching Pipedrive deals: %s", e)
        if hasattr(e.response, 'text'):
            logger.error("Response: %s", e.response.text)
        return {}
    except requests.exceptions.RequestException as e:
        logger.error("Request error fetching Pipedrive deals: %s", e)
        return {}
    except Exception as e:
        logger.error("Unexpected error fetching Pipedrive deals: %s", e, exc_info=True)
        return {}
