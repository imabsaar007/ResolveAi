# Phase 9 — historical data workflow (v1.1)

ResolveAI can import authorized historical e-commerce data into a new, empty workspace. Existing Aurora/Northstar demo tenants remain separate and keep their synthetic data. Historical records are persisted in the same real PostgreSQL-backed order, item, payment, shipment and customer tables. The existing LangGraph/MCP agent queries them; no external model/API or paid service is needed. A historical import is a snapshot, not a live merchant storefront or payment account.

## 1. Upgrade your existing Windows project

Stop the old container stack with `docker compose down` **without** `-v`. Back up your PostgreSQL/Qdrant state and keep your original `.env` outside the folder. Extract the v1.1 source ZIP and replace source files in the existing directory (or use the same project name from your old project) so Compose keeps the same named volumes. Restore the existing `.env` if needed; never overwrite it on upgrade. Phase 9 migration 0009 adds workspace fields and the import ledger. Existing data is marked demo. There are no new required env variables.

```powershell
docker compose up -d --build
docker compose ps
```

## 2. Create a new historical workspace

Run in the updated project terminal. Use a chosen administrator email and unique password (the password is requested interactively; do not put it in your command history). For Olist use BRL; other supported two-decimal currencies are INR, USD, EUR and GBP.

```powershell
docker compose exec api python -m app.imports.provision --slug olist --name "Olist Historical Commerce" --email admin@olist.test --currency BRL
```

Go to http://localhost:3000, sign out of the demo, enter organization `olist`, email `admin@olist.test`, and the password you selected. The login field accepts a custom slug. No demo credential can access this workspace. Data Imports is visible to admins/managers/auditors. Only admins/managers can preview and submit imports. Provisioning is a trusted local operator CLI, not a public tenant creation API.

## 3. Get the actual dataset

From the original publisher: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). Olist describes the records as anonymized commercial orders from 2016–2018 covering items, freight, payments and customer information. Review the dataset's license/terms before downloading and using it, particularly commercial restrictions. Do not redistribute the source dataset or derived CSVs in this project's source repository.

Download and unzip the original CSV files into `olist-raw`. Required files:
- olist_customers_dataset.csv
- olist_orders_dataset.csv
- olist_order_items_dataset.csv
- olist_order_payments_dataset.csv

Optional: olist_products_dataset.csv for product categories. The converter excludes review text, zip codes, city/state, sellers, geolocation and contact information. The raw dataset has not been bundled or downloaded by the authoring environment.

## 4. Convert for import (free, standard Python)

```powershell
python scripts/convert_olist.py .\olist-raw --out .\olist-batches --limit 2000
```

On Windows, if Python lacks IANA time-zone data, install the free `tzdata` package with `python -m pip install tzdata` and retry. The script assumes local source timestamps in America/Sao_Paulo and converts them to UTC; this is a documented assumption, not per-order timezone metadata. Override `--source-timezone` if you have authoritative information. The output directory must be empty. `--limit 0` converts all eligible rows; default 2,000 orders, split into 500-order files. Smaller batches: `--batch-orders 100`. Inspect conversion-summary.json for skipped incomplete/invalid records. No new rows are invented.

Transformation:
- Stable pseudonymous customer aliases are tenant-specific. No real names, email addresses, geolocation or postal codes imported. IDs are hashed; pseudonymization is **not** a guarantee of anonymization.
- One source order becomes one order. A stable `HIST-############` reference is derived from a tenant/source-scoped digest; the agent accepts the normal reference syntax. Each source item maps to a line. Product category and truncated product identifier represent products when actual human-readable titles are not supplied.
- BRL amounts are exact integer centavos. The order total is item prices + freight. When an order lacks items but has payment records, use the recorded payment total and count these in the conversion summary. Orders with neither amount source are skipped. Item unit price excludes freight. Multiple payments aggregate to one recorded amount; method becomes mixed if needed. Olist lacks a verified capture state, so payment status is **recorded**, never inferred captured.
- Delivery SLA: record delivered/late when both source delivered and expected timestamps are available. A shipped record uses source carrier event and expected timestamp. Unknown shipment/tracking is not invented; missing tracking is explicitly "Not provided". No live shipment status.
- Mapped source statuses are processing/shipped/delivered/cancelled/unavailable. Reviews are not support tickets: ticket list is initially empty. The operator can create local workflow tickets, not historical ticket claims.
- Date range on historical chart ends at the last observed order, not today. Summed order value/payment amounts are not recognized revenue or live funds. Late shipment count reflects recorded statuses.

## 5. Import through the UI or batch CLI

In **Data imports**, choose **Converted Olist dataset**, upload `olist-0001.csv`, Validate CSV, inspect new/duplicate/error counts, confirm authorized data and Commit import. Repeat for other batches.

Or import all output CSVs from PowerShell, without third-party HTTP libraries:

```powershell
python scripts/import_csv_batches.py .\olist-batches --slug olist --email admin@olist.test --source olist --confirm-historical
```

The client prompts for password; only loopback HTTP is supported. It stops on rejected batch. If token expires for a long run, re-run the same command; existing exact batches return their recorded receipt and are not inserted twice. Each batch is atomic independently (not one all-dataset transaction). The UI uses a bounded synchronous request with validating/importing status, not a background queue or percent-complete progress. Retrying a committed batch is safe even after a network interruption.

## 6. Test real data

1. Open Data imports; use its observed date range, order/payment totals, example reference and batch history.
2. Open Orders and inspect one `HIST-...` reference. Compare fields and amounts to original source file locally.
3. Agent Playground: `Investigate order HIST-...` using the exact reference shown in your imported order list. Ask payment/shipment/items follow-ups. Do not expect AUR references in this workspace.
4. Send `Request refund HIST-...`: historical refund execution must be refused, even if a record satisfies the demo eligibility checks. No real-money movement.
5. Log into Aurora: historical reference must not be visible. Import API refuses writes in the demo tenant.

## Custom normalized CSV

Use datasets/import_templates/normalized_orders.csv. UTF-8, one row per order/item; repeat the exact order fields on multiple lines. Required columns order_id, customer_id, created_at (ISO time with UTC offset), order_status, total_minor (integer minor unit), currency. Optional groups:
- line_id, product, quantity, unit_minor
- payment_method, payment_status (recorded/captured/failed/pending/reversed), payment_minor
- shipment_status, expected_at, shipment_updated_at

Complete a group or leave all its fields blank. Use order status processing/shipped/delayed/delivered/cancelled/unavailable; shipment status shipped/delayed/delivered/delivered_late/cancelled. No extra columns (raw PII or credentials forbidden). Do not embed personal details in labels or source identifiers. Each source should have its own workspace if independent systems may reuse IDs. Batch source label is supplied by operator, not independently authenticated. Olist source requires BRL. Historical imports are immutable snapshots: an existing order with changed fields is rejected, not updated. Identical records across files skip, conflicting duplicate line IDs fail. All validated rows are committed or none on rejection.

Limits: 5 MiB CSV, 5,000 rows, 2,000 orders per file. Up to 25 safe validation messages with row number are shown. No raw CSV, external identifiers or filenames persisted in import history; SQL stores pseudonyms, permitted product labels, hashes, dates, amounts and the audit batch. No production PII, paid service, live Shopify connection, payment provider or live dataset sync is included.

## Safety and backups

Migration 0009 is forward-only because downgrading would erase historical classification and provenance. Restore a tested pre-upgrade backup if rollback is required. Do not run database resets on real data. Local credentials, backups, and data must remain private. No automatic data deletion policy, enterprise PII DLP, real-time API sync, or production security certification.
