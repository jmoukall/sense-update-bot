# ============================================================================
# DynamoDB Functions
# ============================================================================

import json
import logging
import os
import random
from datetime import date, timedelta

import boto3
from botocore.exceptions import ClientError

# Logger
logger = logging.getLogger()

# Load env var
SNAPSHOT_TABLE_NAME = os.environ.get("SNAPSHOT_TABLE_NAME", "")

# DynamoDB client
dynamodb = boto3.resource("dynamodb")

def get_table():
    """Get DynamoDB table reference."""
    if not SNAPSHOT_TABLE_NAME:
        raise ValueError("SNAPSHOT_TABLE_NAME environment variable is not set! Set it in Lambda configuration.")
    return dynamodb.Table(SNAPSHOT_TABLE_NAME)


def load_snapshot(snapshot_date: str) -> dict:
    """
    Load a JSON snapshot from DynamoDB.
    
    Args:
        snapshot_date: Date string in ISO format (e.g., "2026-02-03")
    
    Returns:
        Dictionary with snapshot data, or empty dict if not found
    """
    try:
        table = get_table()
        response = table.get_item(
            Key={"snapshot_date": snapshot_date}
        )
        
        if "Item" in response:
            snapshot_data = response["Item"].get("snapshot_data", "{}")
            return json.loads(snapshot_data) if isinstance(snapshot_data, str) else snapshot_data
        else:
            logger.info("No snapshot found for date: %s", snapshot_date)
            return {}
    except ClientError as e:
        logger.error("Error loading snapshot from DynamoDB: %s", e)
        return {}
    except Exception as e:
        logger.error("Unexpected error loading snapshot: %s", e)
        return {}


def find_most_recent_snapshot() -> tuple:
    """
    Find the most recent snapshot in DynamoDB.
    
    Returns:
        Tuple of (snapshot_date, snapshot_data) or (None, {}) if no snapshots exist
    """
    try:
        table = get_table()
        response = table.scan()
        
        snapshots = []
        for item in response.get("Items", []):
            snapshot_date_str = item.get("snapshot_date", "")
            try:
                # Parse date to ensure it's valid
                snapshot_date = date.fromisoformat(snapshot_date_str)
                snapshots.append((snapshot_date, snapshot_date_str, item))
            except ValueError:
                logger.warning("Invalid date format in snapshot: %s", snapshot_date_str)
                continue
        
        if not snapshots:
            logger.info("No snapshots found in DynamoDB")
            return (None, {})
        
        # Sort by date (most recent first)
        snapshots.sort(key=lambda x: x[0], reverse=True)
        most_recent_date, most_recent_date_str, most_recent_item = snapshots[0]
        
        snapshot_data = most_recent_item.get("snapshot_data", "{}")
        snapshot_dict = json.loads(snapshot_data) if isinstance(snapshot_data, str) else snapshot_data
        
        logger.info("Found most recent snapshot: %s (%d deals)", most_recent_date_str, len(snapshot_dict))
        return (most_recent_date_str, snapshot_dict)
        
    except ClientError as e:
        logger.error("Error scanning DynamoDB for snapshots: %s", e)
        return (None, {})
    except Exception as e:
        logger.error("Unexpected error finding recent snapshot: %s", e)
        return (None, {})


def save_snapshot(snapshot_date: str, data: dict) -> None:
    """
    Save a JSON snapshot to DynamoDB.
    
    Args:
        snapshot_date: Date string in ISO format (e.g., "2026-02-03")
        data: Dictionary with snapshot data
    """
    try:
        # Validate table name
        if not SNAPSHOT_TABLE_NAME:
            error_msg = "SNAPSHOT_TABLE_NAME environment variable is not set!"
            logger.error("❌ %s", error_msg)
            logger.error("   Set SNAPSHOT_TABLE_NAME in Lambda configuration (e.g., 'pipedrive-snapshots')")
            raise ValueError(error_msg)
        
        table = get_table()
        snapshot_json = json.dumps(data, default=str)
        
        deal_count = len(data) if isinstance(data, dict) else 0
        
        if deal_count == 0:
            logger.warning("⚠️ Saving EMPTY snapshot (0 deals) for %s", snapshot_date)
        else:
            logger.info("Saving snapshot for %s: %d deals", snapshot_date, deal_count)
        
        # Save to DynamoDB
        table.put_item(
            Item={
                "snapshot_date": snapshot_date,
                "snapshot_data": snapshot_json,
                "created_at": date.today().isoformat(),
            }
        )
        
        logger.info("✅ Saved snapshot for %s to DynamoDB", snapshot_date)
            
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        logger.error("❌ DynamoDB ClientError saving snapshot:")
        logger.error("   Error Code: %s", error_code)
        logger.error("   Error Message: %s", error_msg)
        logger.error("   Table Name: %s", SNAPSHOT_TABLE_NAME)
        if error_code == "ResourceNotFoundException":
            logger.error("   → Table '%s' does not exist! Create it first.", SNAPSHOT_TABLE_NAME)
        elif error_code == "AccessDeniedException":
            logger.error("   → Lambda doesn't have permission to write to DynamoDB!")
            logger.error("   → Add 'dynamodb:PutItem' permission to Lambda execution role.")
        raise
    except ValueError as e:
        # Re-raise ValueError (table name not set)
        raise
    except Exception as e:
        logger.error("❌ Unexpected error saving snapshot: %s", e)
        logger.error("   Error type: %s", type(e).__name__)
        import traceback
        logger.error("   Traceback: %s", traceback.format_exc())
        raise


def cleanup_old_snapshots(keep_weeks: int = 8) -> None:
    """Delete snapshots older than N weeks to keep storage minimal."""
    try:
        table = get_table()
        cutoff_date = date.today() - timedelta(weeks=keep_weeks)
        response = table.scan()
        
        deleted_count = 0
        for item in response.get("Items", []):
            snapshot_date_str = item.get("snapshot_date", "")
            try:
                snapshot_date = date.fromisoformat(snapshot_date_str)
                if snapshot_date < cutoff_date:
                    table.delete_item(Key={"snapshot_date": snapshot_date_str})
                    deleted_count += 1
            except ValueError:
                logger.warning("Invalid date format in snapshot: %s", snapshot_date_str)
        
        if deleted_count > 0:
            logger.info("Cleaned up %d old snapshots", deleted_count)
    except Exception as e:
        logger.warning("Error during cleanup (non-fatal): %s", e)
