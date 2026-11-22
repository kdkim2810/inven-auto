"""Reconcile a pending PoE delivery whenever the Windows PC comes online."""
from datetime import datetime, timezone
import json
import os

from poe_filter_sync import (
    CLOUD, PC, Drive, acknowledgement_matches, reclaim_delivery, validate_delivery,
)


def reconcile(drive, delivery_id, now=None):
    now = now or datetime.now(timezone.utc)
    cloud_meta = drive.metadata(CLOUD, "cloud-status.json")
    cloud = drive.read(CLOUD)
    delivery = drive.read(delivery_id)
    validate_delivery(delivery)
    if delivery.get("status") == "consumed":
        # Re-run pruning in case the previous attempt consumed the marker but
        # failed while deleting old revisions.
        drive.clear_old_revisions(delivery_id)
        complete = True
    else:
        pc = drive.read(PC)
        if not acknowledgement_matches(pc, delivery, now):
            print("PoE delivery remains pending: no fresh exact PC acknowledgement.")
            return False
        complete = reclaim_delivery(drive, delivery_id)
    if not complete:
        print("PoE delivery remains pending.")
        return False
    current = drive.read(CLOUD)
    if current.get("bundle_id") != delivery.get("bundle_id"):
        raise ValueError("Cloud status and delivery bundle do not match")
    if drive.metadata(CLOUD, "cloud-status.json")["version"] != cloud_meta["version"]:
        raise ValueError("Cloud status changed during reconciliation")
    current["delivery_cleanup_status"] = "complete"
    current["delivery_cleanup_at"] = now.isoformat()
    drive.write(CLOUD, current)
    print("PoE delivery reconciled: exact PC hashes acknowledged and old delivery revisions removed.")
    return True


def main():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession

    delivery_id = os.environ.get("POE_DELIVERY_FILE_ID") or "1FSz6uQc-L-cg5EbcPCQGHfL_u1oaeCwd"
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["WOW_DRIVE_SERVICE_ACCOUNT"]),
        scopes=["https://www.googleapis.com/auth/drive"],
    )
    drive = Drive(AuthorizedSession(credentials))
    drive.metadata(delivery_id, "filter-update.json")
    reconcile(drive, delivery_id)


if __name__ == "__main__":
    main()
