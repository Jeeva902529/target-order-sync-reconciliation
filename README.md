# LIVE Target Plus Order Sync Reconciliation Monitor

A Python & MySQL real-time reconciliation monitor that compares multi-tenant **MySQL order databases** against the **Target Plus Seller Orders REST API**, highlighting acknowledgement and shipment-release mismatches on an auto-refreshing HTML dashboard.

> **Portfolio Note:** All client database names, Target Seller IDs, API keys, and bearer tokens have been replaced with generic placeholder data (`stores.example.json`, `.env.example`, `database/schema.sql`).

---

## Dashboard Preview

![LIVE Target Order Sync Reconciliation](docs/screenshots/target-sync-dashboard.png)

---

## How It Works

1. **Multi-Tenant SQL Aggregation (`fetch_db_counts`)**
   - Dynamically validates configured storefront schema identifiers (`^[A-Za-z0-9_]+$`) and runs a single `UNION ALL` query across all client databases to count distinct Target orders in **`Acked`** and **`ReadyToShip`** states.
2. **Target Plus API Polling (`fetch_api_counts`)**
   - Queries `/seller_orders/v1/sellers/{seller_id}/order_status_counts` per seller to retrieve live **`UNSHIPPED`** and **`RELEASED_FOR_SHIPMENT`** counts with HTTP/timeout error handling.
3. **Status Mapping & Auto-Refresh HTML (`generate_html_report`)**
   - Maps **`DB 'Acked'` ↔ `API 'UNSHIPPED'`** and **`DB 'ReadyToShip'` ↔ `Target 'RELEASED_FOR_SHIPMENT'`**.
   - Flags exact matches (`✅`) vs. discrepancies (`⚠️`) and highlights API/DB errors directly in the generated `target_sync_reconciliation.html` page using `<meta http-equiv="refresh">`.

---

## Project Structure

```text
target-order-sync-reconciliation/
├── database/
│   └── schema.sql                # Sample storefront `vend_orders` DDL (no client data)
├── docs/
│   └── screenshots/
│       └── target-sync-dashboard.png
├── target_sync_monitor.py        # Main Python monitor & HTML report generator
├── stores.example.json           # Placeholder store-to-seller configuration template
├── requirements.txt              # Python dependencies
├── .env.example                  # DB and Target API environment variables
└── .gitignore
```

---

## Local Setup

1. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Initialize Sample Store Schema:**
   ```bash
   mysql -u root -p < database/schema.sql
   ```
3. **Configure Credentials & Stores:**
   ```bash
   cp .env.example .env
   cp stores.example.json stores.json
   ```
   Fill in your MySQL connection values, Target Plus API key/token in `.env`, and store mappings in `stores.json`.
4. **Run the Monitor:**
   ```bash
   python target_sync_monitor.py
   ```
   Open `target_sync_reconciliation.html` in your browser to view live updates.
