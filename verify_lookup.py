"""Compare the running lot lookup against the original contest inventory."""

import argparse
import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from select_lot import next_lot


SNAPSHOT_DATE = date(2026, 12, 11)


def request_lot(endpoint, product, location, day):
    query = urlencode({"product": product, "location": location, "as_of": day})
    with urlopen(f"{endpoint}?{query}", timeout=10) as response:
        return json.load(response)["lot"]


def lot_identity(uid, expiration):
    timestamp = datetime.fromisoformat(expiration.replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return uid, timestamp.astimezone(timezone.utc)


def verify(inventory, endpoint):
    with inventory.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    pairs = sorted({(row["ProductId"], row["LocationId"]) for row in rows})
    if not pairs:
        raise ValueError("The inventory CSV contains no product and location pairs")

    for product, location in pairs:
        expected_row = next_lot(rows, product, location, SNAPSHOT_DATE)
        actual_row = request_lot(endpoint, product, location, SNAPSHOT_DATE)
        expected = lot_identity(expected_row["id"], expected_row["ExpirationDate"]) if expected_row else None
        actual = lot_identity(actual_row["uid"], actual_row["expirationDate"]) if actual_row else None
        if actual != expected:
            raise ValueError(f"{product} at {location}: got {actual!r}, expected {expected!r}")

    location = pairs[0][1]
    missing = "MISSING-LOOKUP-CONTROL"
    if (missing, location) in pairs:
        raise ValueError(f"The CSV unexpectedly contains the missing control at {location}")
    if request_lot(endpoint, missing, location, SNAPSHOT_DATE) is not None:
        raise ValueError("The missing product should return a null lot")

    try:
        request_lot(endpoint, pairs[0][0], location, "9999-12-31")
    except HTTPError as error:
        with error:
            if error.code != 400:
                raise
    else:
        raise ValueError("The out-of-range date should return HTTP 400")
    return len(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8768/next-lot")
    args = parser.parse_args()
    try:
        count = verify(args.inventory, args.endpoint)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Lookup verification failed: {error}\n")
    print(f"Verified {count} product and location pairs, the missing product, and the date limit.")


if __name__ == "__main__":
    main()
