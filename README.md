# CrunchCo stock expiry lookup

**TL;DR** Run a local HTTP endpoint that asks InterSystems Supply Chain Orchestrator (SCO) for an item’s inventory and returns the first lot that is safe to ship. An expiry on or before the 21st day after the requested date is too soon. The lot ID breaks ties.

## Start SCO

Install Python 3.9 or later and Docker with Compose. Follow the [organizer’s SCO container quickstart](https://github.com/intersystems-community/sco-community-setup-example). Use SCO Community Edition 1.7.3. For a local run, bind the quickstart’s two port mappings to `127.0.0.1` and mount its configuration from a directory shared with your container runtime.

Use a fresh SCO test instance. Set `SCO_USER` and `SCO_PASSWORD` in your shell for the import. That account needs read and write permissions on the SCO Data API. Use read-only credentials when running the lookup service.

Download the [organizer’s contest kit](https://github.com/isc-chlangle/sc-developer-contest-setup/tree/90f15b90705043aab2cd79092db925acc3604a62) and set `CRUNCHCO_CSV` to its `dataset/productInventory.csv` file.

## Load inventory and run the API

```sh
python3 prepare_inventory.py "$CRUNCHCO_CSV" --sco-api http://127.0.0.1:52773/api/SC/scdata/v1
python3 serve_lots.py --sco-api http://127.0.0.1:52773/api/SC/scdata/v1
```

In a second terminal, request a part and warehouse using the dataset snapshot date.

```sh
curl 'http://127.0.0.1:8768/next-lot?product=PART001&location=LOC-WARE-001&as_of=2026-12-11'
```

The import creates missing records and verifies records already present. If an existing record differs from the CSV, the import stops and leaves it as found. The API listens on localhost and queries SCO’s [`productinventories` endpoint](https://docs.intersystems.com/supplychain20261/csp/docbook/framework-api/scdata.html). It returns `{"lot": null}` if no stock qualifies.

For the pinned dataset, `PART001` returns an expiry of `2028-01-14T14:42:00Z`. A missing part returns `null`.

## Check against the CSV

```sh
python3 select_lot.py "$CRUNCHCO_CSV" PART001 --as-of 2026-12-11
python3 prepare_inventory.py "$CRUNCHCO_CSV" > inventory.jsonl
python3 verify_lookup.py "$CRUNCHCO_CSV"
```

The first command runs the reference calculation without SCO. The second prepares request bodies locally. Each record keeps its original lot identifier and numeric quantity. Timestamps without an offset are treated as UTC.

With the lookup service running, the third command checks the selected lot ID and UTC expiry for every product and location pair in the original CSV. It also checks the missing-product response and the API's upper date limit. Use `--endpoint` if the lookup server is running on a different port.

The organizer’s 120 inventory rows were loaded into SCO Community Edition 1.7.3 on ARM64. The lookup API agreed with the CSV reference for all 16 parts and returned `null` for an absent part. An out-of-range date returned HTTP 400.

## Support maintenance

GitHub Sponsors supports work on compatibility checks, reproducible examples, and release verification for this project. [Sponsor Jeremy Carter](https://github.com/sponsors/defcron)
