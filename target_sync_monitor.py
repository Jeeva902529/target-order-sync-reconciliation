"""
LIVE Target Plus Order Sync Reconciliation Monitor.

Compares order status counts across multi-tenant MySQL storefront schemas
against Target Seller Orders API status endpoints and renders a live
auto-refreshing HTML reconciliation dashboard.
"""

from datetime import datetime
import html
import json
import os
from pathlib import Path
import re
import time

import mysql.connector
from mysql.connector import Error
import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


# ==============================
# CONFIGURATION
# ==============================
BASE_DIR = Path(__file__).resolve().parent
REFRESH_INTERVAL_SECONDS = int(os.getenv("REFRESH_INTERVAL_SECONDS", "60"))
OUTPUT_HTML_PATH = BASE_DIR / os.getenv("OUTPUT_HTML_PATH", "target_sync_reconciliation.html")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "port": int(os.getenv("DB_PORT", "3306")),
    "charset": "utf8mb4",
}

API_HEADERS = {
    "Authorization": f"Bearer {os.getenv('TARGET_BEARER_TOKEN', 'your_bearer_token_here')}",
    "x-api-key": os.getenv("TARGET_API_KEY", "your_api_key_here"),
    "Accept": "application/json",
    "User-Agent": "Target-Sync-Monitor/1.0",
}

TARGET_API_BASE_URL = "https://api.target.com/seller_orders/v1/sellers/{seller_id}/order_status_counts"
TARGET_API_QUERY = (
    "?page=1&per_page=5&sort=order_date%20(desc)"
    "&requested_shipment_date=/2025-12-06T18:30:00.000Z"
    "&order_status=,RELEASED_FOR_SHIPMENT"
)

DEFAULT_STORES = [
    {"client": "store_alpha_home", "seller_id": "000000000000000000000001"},
    {"client": "store_aurora_living", "seller_id": "000000000000000000000002"},
    {"client": "store_beacon_goods", "seller_id": "000000000000000000000003"},
    {"client": "store_crest_brands", "seller_id": "000000000000000000000004"},
    {"client": "store_northstar_co", "seller_id": "000000000000000000000005"},
    {"client": "store_summit_retail", "seller_id": "000000000000000000000006"},
    {"client": "store_oakwood_supply", "seller_id": "000000000000000000000007"},
    {"client": "store_meridian_crafts", "seller_id": "000000000000000000000008"},
    {"client": "store_horizon_decor", "seller_id": "000000000000000000000009"},
    {"client": "store_timberline_llc", "seller_id": "000000000000000000000010"},
    {"client": "store_cobalt_pets", "seller_id": "000000000000000000000011"},
    {"client": "store_harbor_toys", "seller_id": "000000000000000000000012"},
    {"client": "store_evergreen_gear", "seller_id": "000000000000000000000013"},
    {"client": "store_atlas_commerce", "seller_id": "000000000000000000000014"},
    {"client": "store_zenith_collection", "seller_id": "000000000000000000000015"},
]


def load_stores():
    """Load store-to-seller mappings from STORES_CONFIG_PATH or fall back to demo stores."""
    config_file = BASE_DIR / os.getenv("STORES_CONFIG_PATH", "stores.json")
    if not config_file.is_file():
        config_file = BASE_DIR / "stores.example.json"

    if config_file.is_file():
        with config_file.open("r", encoding="utf-8") as fh:
            stores = json.load(fh)
    else:
        stores = DEFAULT_STORES

    validated = []
    for entry in stores:
        client = str(entry["client"]).strip()
        seller_id = str(entry["seller_id"]).strip()
        if not re.fullmatch(r"[A-Za-z0-9_]+", client):
            raise ValueError(f"Invalid SQL schema identifier for client: {client}")
        validated.append({"client": client, "seller_id": seller_id})
    return validated


# ==============================
# FETCH FUNCTIONS
# ==============================
def fetch_db_counts(stores):
    """Fetch Acked and ReadyToShip Target order counts across all configured client schemas."""
    db_counts = {}
    conn = None
    cursor = None

    if not stores:
        return db_counts

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        queries = []
        for entry in stores:
            db_name = entry["client"]
            queries.append(
                f"""
                SELECT '{db_name}' AS db_name,
                    COUNT(DISTINCT CASE WHEN MarketPlace = 'Target' AND PaymentStatus = 'Acked' THEN orderid END) AS AckedCount,
                    COUNT(DISTINCT CASE WHEN MarketPlace = 'Target' AND PaymentStatus = 'ReadyToShip' THEN orderid END) AS ReadyToShipCount
                FROM `{db_name}`.`vend_orders`
                """
            )
        full_query = " UNION ALL ".join(queries)
        cursor.execute(full_query)
        for row in cursor.fetchall():
            db_counts[row["db_name"]] = {
                "db_acked": int(row["AckedCount"] or 0),
                "db_ready_to_ship": int(row["ReadyToShipCount"] or 0),
            }
    except Error as exc:
        print(f"MySQL Error: {exc}")
        for entry in stores:
            db_counts[entry["client"]] = {"db_acked": "DB_ERR", "db_ready_to_ship": "DB_ERR"}
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()

    return db_counts


def fetch_api_counts(stores):
    """Fetch UNSHIPPED and RELEASED_FOR_SHIPMENT order counts from Target Seller API."""
    api_counts = {}
    for entry in stores:
        client = entry["client"]
        seller_id = entry["seller_id"]
        url = TARGET_API_BASE_URL.format(seller_id=seller_id) + TARGET_API_QUERY

        try:
            response = requests.get(url, headers=API_HEADERS, timeout=15)
            if response.status_code != 200:
                status_label = f"HTTP_{response.status_code}"
                api_counts[client] = {
                    "api_released": status_label,
                    "api_unshipped": status_label,
                }
                continue

            data = response.json()
            released = 0
            unshipped = 0
            for item in data:
                status = item.get("order_status")
                if status == "RELEASED_FOR_SHIPMENT":
                    released = item.get("count", 0)
                elif status == "UNSHIPPED":
                    unshipped = item.get("count", 0)

            api_counts[client] = {"api_released": released, "api_unshipped": unshipped}
        except Exception as exc:
            err_msg = f"ERR_{str(exc)[:30]}"
            api_counts[client] = {"api_released": err_msg, "api_unshipped": err_msg}

    return api_counts


# ==============================
# GENERATE HTML WITH AUTO-REFRESH
# ==============================
def generate_html_report(stores, db_data, api_data):
    """Render the live reconciliation HTML dashboard to disk."""
    report_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html_rows = []

    for entry in stores:
        client = entry["client"]
        db = db_data.get(client, {"db_acked": "MISSING", "db_ready_to_ship": "MISSING"})
        api = api_data.get(client, {"api_unshipped": "MISSING", "api_released": "MISSING"})

        db_acked = db["db_acked"]
        api_unshipped = api["api_unshipped"]
        db_ready = db["db_ready_to_ship"]
        api_released = api["api_released"]

        acked_match = "✅" if db_acked == api_unshipped else "⚠️"
        ready_match = "✅" if db_ready == api_released else "⚠️"

        def cell(val):
            text = html.escape(str(val))
            is_err = isinstance(val, str) and ("ERR" in val or "HTTP" in val)
            style = "color:red;font-weight:bold;" if is_err else ""
            return f"<td style='{style}'>{text}</td>"

        html_rows.append(
            f"""
            <tr>
                <td>{html.escape(client)}</td>
                {cell(db_acked)}
                {cell(api_unshipped)}
                <td>{acked_match}</td>
                {cell(db_ready)}
                {cell(api_released)}
                <td>{ready_match}</td>
            </tr>
            """
        )

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>LIVE Target Order Sync Reconciliation</title>
    <meta http-equiv="refresh" content="{REFRESH_INTERVAL_SECONDS}">
    <style>
        body {{ font-family: Arial, sans-serif; background: #f5f7fa; padding: 20px; }}
        h1 {{ text-align: center; color: #2c3e50; }}
        .info {{ text-align: center; color: #7f8c8d; margin-bottom: 15px; line-height: 1.6; }}
        table {{ width: 100%; border-collapse: collapse; background: white; box-shadow: 0 2px 10px rgba(0,0,0,0.08); }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: center; }}
        th {{ background: #3498db; color: white; }}
        tr:hover {{ background: #f8fbff; }}
    </style>
</head>
<body>
    <h1>🔴 LIVE Target Order Sync Reconciliation</h1>
    <div class="info">
        🔁 Mapping:
        <strong>DB 'Acked'</strong> &harr; <strong>API 'UNSHIPPED'</strong> |
        <strong>DB 'ReadyToShip'</strong> &harr; <strong>Target 'RELEASED_FOR_SHIPMENT'</strong>
        <br>
        📦 <strong>Target Released Orders:</strong> Shows the total released orders reported by Target Plus for each client.
        <br>
        Last updated: <strong>{html.escape(report_time)}</strong> |
        Auto-refresh: every {REFRESH_INTERVAL_SECONDS} seconds
    </div>
    <table>
        <thead>
            <tr>
                <th>Client</th>
                <th>DB Acked</th>
                <th>API Unshipped</th>
                <th>Match</th>
                <th>DB ReadyToShip</th>
                <th>Target Released Orders</th>
                <th>Match</th>
            </tr>
        </thead>
        <tbody>
            {''.join(html_rows)}
        </tbody>
    </table>
    <div style="text-align:center; margin-top:20px; color:#7f8c8d; font-size:0.9em;">
        Running in background... Press Ctrl+C in the Python terminal to stop.
    </div>
</body>
</html>
"""

    OUTPUT_HTML_PATH.write_text(document, encoding="utf-8")
    print(f"Updated report at: {report_time} -> {OUTPUT_HTML_PATH}")


# ==============================
# MAIN LOOP
# ==============================
def main():
    stores = load_stores()
    print("Starting LIVE Target Order Sync Monitor...")
    print(f"Monitoring {len(stores)} configured stores.")
    print(f"HTML file will auto-update every {REFRESH_INTERVAL_SECONDS} seconds.")
    print(f"Open '{OUTPUT_HTML_PATH.name}' in your browser.\n")

    try:
        db_data = fetch_db_counts(stores)
        api_data = fetch_api_counts(stores)
        generate_html_report(stores, db_data, api_data)
    except Exception as exc:
        print(f"Initial run error: {exc}")

    while True:
        try:
            print(f"\nWaiting {REFRESH_INTERVAL_SECONDS} seconds before next update...")
            time.sleep(REFRESH_INTERVAL_SECONDS)

            print("Fetching fresh data from MySQL...")
            db_data = fetch_db_counts(stores)

            print("Fetching fresh data from Target API...")
            api_data = fetch_api_counts(stores)

            generate_html_report(stores, db_data, api_data)
        except KeyboardInterrupt:
            print("\nStopped by user.")
            break
        except Exception as exc:
            print(f"Unexpected error: {exc}")
            time.sleep(10)


if __name__ == "__main__":
    main()
