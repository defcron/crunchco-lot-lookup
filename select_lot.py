"""Reference lot selection for the CrunchCo contest dataset."""

import argparse
import csv
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path


def next_lot(rows, product_id, location_id, as_of):
    """Return the earliest positive-stock lot after the 21-day cutoff."""
    cutoff = as_of + timedelta(days=21)
    candidates = []
    for row in rows:
        if row["ProductId"] != product_id or row["LocationId"] != location_id:
            continue
        expiry = row["ExpirationDate"]
        if not expiry or Decimal(row["Quantity"]) <= 0:
            continue
        expires_at = datetime.fromisoformat(expiry)
        if expires_at.date() > cutoff:
            candidates.append((expires_at, row["id"], row))
    earliest = min(candidates, key=lambda candidate: candidate[:2], default=None)
    return earliest[2] if earliest else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, help="Path to CrunchCo productInventory.csv")
    parser.add_argument("product", help="Part ID, such as PART001")
    parser.add_argument("--location", default="LOC-WARE-001")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 11))
    args = parser.parse_args()
    with args.inventory.open(encoding="utf-8-sig", newline="") as source:
        result = next_lot(csv.DictReader(source), args.product, args.location, args.as_of)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
