"""Map organizer inventory CSV to Supply Chain Orchestrator JSON Lines."""

import argparse
import base64
import csv
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def to_sco_inventory(row):
    """Make a ProductInventory body from one CrunchCo inventory row."""
    expiry = datetime.fromisoformat(row["ExpirationDate"])
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    quantity = Decimal(row["Quantity"])
    if not quantity.is_finite():
        raise ValueError(f"Invalid quantity for lot {row['id']}")
    number = int(quantity) if quantity == quantity.to_integral_value() else float(quantity)
    if Decimal(str(number)) != quantity:
        raise ValueError(f"Quantity cannot be represented without rounding for lot {row['id']}")
    return {
        "uid": row["id"],
        "siteLocationId": row["LocationId"],
        "productId": row["ProductId"],
        "quantity": number,
        "quantityUom": row["UoM"],
        "expirationDate": expiry.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def load_inventory(records, api, user, password):
    """Create missing lots and verify matching lots already in the instance."""
    endpoint = api.rstrip("/") + "/productinventories"
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Accept": "application/json", "Content-Type": "application/json"}
    created = 0
    for record in records:
        uid = quote(record["uid"], safe="")
        try:
            with urlopen(Request(f"{endpoint}/{uid}", headers=headers), timeout=8) as response:
                existing = json.load(response)
        except HTTPError as error:
            if error.code != 404:
                raise
            request = Request(endpoint, data=json.dumps(record).encode("utf-8"), headers=headers, method="POST")
            with urlopen(request, timeout=8) as response:
                existing = json.load(response)
                if response.status != 201:
                    raise ValueError(f"Unexpected create status for lot {uid}")
            created += 1
        if any(existing.get(key) != value for key, value in record.items()):
            raise ValueError(f"SCO data differs from source for lot {uid}")
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, help="Path to CrunchCo productInventory.csv")
    parser.add_argument("--sco-api", help="Import into the specified test instance instead of printing JSON Lines")
    args = parser.parse_args()
    with args.inventory.open(encoding="utf-8-sig", newline="") as source:
        records = [to_sco_inventory(row) for row in csv.DictReader(source)]
    if len({record["uid"] for record in records}) != len(records):
        parser.error("Inventory CSV contains duplicate lot IDs")
    if args.sco_api:
        user, password = os.environ.get("SCO_USER"), os.environ.get("SCO_PASSWORD")
        if not user or not password:
            parser.error("Set SCO_USER and SCO_PASSWORD before importing into SCO")
        created = load_inventory(records, args.sco_api, user, password)
        print(f"Created {created} lots and verified {len(records) - created} existing lots.")
    else:
        for record in records:
            print(json.dumps(record))


if __name__ == "__main__":
    main()
