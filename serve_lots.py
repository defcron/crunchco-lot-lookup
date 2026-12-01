"""Serve next-lot lookups backed by the SCO inventory REST API."""

import argparse
import base64
import json
import os
import re
from datetime import date, datetime, timezone
from decimal import InvalidOperation
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from select_lot import next_lot


class Inventory:
    def __init__(self, api, headers):
        self.url = api.rstrip("/") + "/productinventories"
        self.headers = headers

    def lookup(self, product, location, as_of):
        records = {}
        for page_index in range(100):
            query = urlencode({
                "productId": product, "siteLocationId": location, "sortBy": "uid",
                "pageIndex": page_index, "pageSize": 100,
            })
            request = Request(f"{self.url}?{query}", headers=self.headers)
            with urlopen(request, timeout=5) as response:
                batch = json.load(response)
            if not isinstance(batch, list):
                raise ValueError("Unexpected inventory response")
            for record in batch:
                uid = record["uid"]
                if uid in records:
                    raise ValueError("Repeated lot ID during pagination")
                records[uid] = record
            if len(batch) < 100:
                selected = next_lot(
                    (selection_row(record) for record in records.values()),
                    product, location, as_of,
                )
                return records[selected["id"]] if selected else None
        raise ValueError("Inventory lookup exceeded the page limit")


def selection_row(record):
    expiry = record.get("expirationDate")
    if expiry:
        timestamp = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        if timestamp.tzinfo:
            timestamp = timestamp.astimezone(timezone.utc).replace(tzinfo=None)
        expiry = timestamp.isoformat()
    quantity = record.get("quantity")
    return {
        "id": record["uid"],
        "ProductId": record["productId"],
        "LocationId": record["siteLocationId"],
        "Quantity": str(quantity if quantity is not None else 0),
        "ExpirationDate": expiry,
    }


class LookupHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, inventory, **kwargs):
        self.inventory = inventory
        super().__init__(*args, **kwargs)

    def do_GET(self):
        parts = urlsplit(self.path)
        if parts.path != "/next-lot":
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
            return
        try:
            parameters = parse_qs(parts.query, keep_blank_values=True, max_num_fields=3)
            product, location, day = (parameters[key][0] for key in ("product", "location", "as_of"))
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
                raise ValueError("Invalid date format")
            as_of = date.fromisoformat(day)
            if as_of.toordinal() > date.max.toordinal() - 21:
                raise ValueError("Date is too late for the shipping cutoff")
            if any(len(values) != 1 for values in parameters.values()):
                raise ValueError("Repeated parameter")
            if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value) for value in (product, location)):
                raise ValueError("Invalid identifier")
        except (KeyError, ValueError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Provide product, location and as_of (YYYY-MM-DD)"})
            return
        try:
            result = self.inventory.lookup(product, location, as_of)
        except (OSError, KeyError, TypeError, ValueError, InvalidOperation):
            self.send_json(HTTPStatus.BAD_GATEWAY, {"error": "Inventory service could not be read"})
            return
        self.send_json(HTTPStatus.OK, {"lot": result})

    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sco-api", default="http://127.0.0.1:52773/api/SC/scdata/v1")
    parser.add_argument("--port", default=8768, type=int)
    args = parser.parse_args()
    headers = {"Accept": "application/json"}
    user, password = os.environ.get("SCO_USER"), os.environ.get("SCO_PASSWORD")
    if (user is None) != (password is None):
        parser.error("Set both SCO_USER and SCO_PASSWORD, or neither")
    if user is not None:
        auth = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {auth}"
    handler = partial(LookupHandler, inventory=Inventory(args.sco_api, headers))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
