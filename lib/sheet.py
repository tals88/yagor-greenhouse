"""Google Sheets read/write via gws CLI."""
import json
import os
import re
import subprocess

from lib.config import ENV, PROJECT_DIR

# Priority delivery-note numbers written to col J. Until Dec 2026 every
# document opened as SH...; Priority now opens drafts with a temporary T...
# number (deletable, like temporary invoices). Both mean "already loaded".
_DOCNO_RE = re.compile(r"^(SH|T)\d")


def is_loaded_docno(docno: str) -> bool:
    """True if a col J value is a Priority DOCNO (SH... or temporary T...)."""
    return bool(_DOCNO_RE.match((docno or "").strip()))


def gws_read(sheet_range: str) -> dict:
    """Read a range from the Google Sheet."""
    result = subprocess.run(
        [
            "gws", "sheets", "spreadsheets", "values", "get",
            "--params", json.dumps({
                "spreadsheetId": ENV["SHEET_ID"],
                "range": sheet_range,
            }),
            "--format", "json",
        ],
        capture_output=True, text=True,
        env={**os.environ, "GOOGLE_WORKSPACE_CLI_CONFIG_DIR": ".gws-config"},
        cwd=PROJECT_DIR,
    )
    if result.returncode != 0:
        print(f"  gws error: {result.stderr}")
        return {"values": []}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        print(f"  gws parse error: {result.stdout[:200]}")
        return {"values": []}


def gws_write_batch(updates: list[dict]) -> None:
    """Write multiple cell updates in a single batchUpdate call."""
    if not updates:
        return
    body = json.dumps(
        {"valueInputOption": "RAW", "data": updates},
        ensure_ascii=False,
    )
    subprocess.run(
        [
            "gws", "sheets", "spreadsheets", "values", "batchUpdate",
            "--params", json.dumps({"spreadsheetId": ENV["SHEET_ID"]}),
            "--json", body,
        ],
        capture_output=True, text=True,
        env={**os.environ, "GOOGLE_WORKSPACE_CLI_CONFIG_DIR": ".gws-config"},
        cwd=PROJECT_DIR,
    )


def _parse_date(date_str: str) -> tuple[int, int, int]:
    """Parse date like '26-3-16T6:59:47:0Z' → (year, month, day) for comparison."""
    m = re.match(r"(\d+)-(\d+)-(\d+)", date_str.strip())
    if not m:
        return (0, 0, 0)
    # Format is YY-M-D
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def extract_date_key(timestamp: str) -> str:
    """Extract canonical YY-MM-DD date from col D timestamp.

    '26-4-26T6:17:33:0Z' → '26-04-26'. Empty/unparseable → ''.
    Used as part of the delivery-note grouping key so orders from different
    days never merge into the same draft.
    """
    m = re.match(r"(\d+)-(\d+)-(\d+)", timestamp.strip())
    if not m:
        return ""
    y, mo, d = m.group(1), m.group(2), m.group(3)
    return f"{y.zfill(2)}-{mo.zfill(2)}-{d.zfill(2)}"


def find_active_tab() -> str:
    """Auto-detect the active orders tab.

    Scans all tabs matching 'הזמנות' pattern, checks the last date in column D,
    and returns the tab with the most recent data.

    Returns the tab name (e.g. 'הזמנות' or 'עותק של הזמנות 30').
    """
    # Get all sheet tabs
    result = subprocess.run(
        [
            "gws", "sheets", "spreadsheets", "get",
            "--params", json.dumps({"spreadsheetId": ENV["SHEET_ID"]}),
            "--format", "json",
        ],
        capture_output=True, text=True,
        env={**os.environ, "GOOGLE_WORKSPACE_CLI_CONFIG_DIR": ".gws-config"},
        cwd=PROJECT_DIR,
    )
    if result.returncode != 0:
        print(f"  Could not list tabs, falling back to 'הזמנות'")
        return "הזמנות"

    sheets = json.loads(result.stdout).get("sheets", [])
    order_tabs = []
    for s in sheets:
        title = s["properties"]["title"]
        if "הזמנות" in title and "test" not in title.lower() and "מיפוי" not in title:
            order_tabs.append(title)

    if not order_tabs:
        return "הזמנות"
    if len(order_tabs) == 1:
        return order_tabs[0]

    # Find the tab with the most recent date in column D
    best_tab = "הזמנות"
    best_date = (0, 0, 0)

    for tab in order_tabs:
        data = gws_read(f"{tab}!D:D")
        vals = data.get("values", [])
        # Check last non-empty date
        for row in reversed(vals):
            if row and row[0].strip():
                d = _parse_date(row[0])
                if d > best_date:
                    best_date = d
                    best_tab = tab
                break

    return best_tab


def parse_orders(all_rows: list[list[str]]) -> tuple[list[dict], dict[tuple, str]]:
    """Parse sheet rows into orders and existing DOCNO map.

    Returns:
        (orders, existing_docs)
        orders: list of order dicts ready for processing
        existing_docs: {(order_num, warehouse, customer, date_key) → DOCNO}
    """
    orders = []
    existing_docs = {}

    for i, row in enumerate(all_rows):
        row += [""] * (13 - len(row))
        order_num = row[0].strip()
        warehouse = row[1].strip()
        customer = row[2].strip()
        timestamp = row[3].strip()
        date_key = extract_date_key(timestamp)
        qty_raw = row[4].strip()
        product = row[6].strip()
        pack_type = row[7].strip()
        exclude = row[8].strip().upper()
        docno = row[9].strip()
        use_today = row[12].strip().upper() == "Y"

        if not customer or not product or not order_num:
            continue

        if is_loaded_docno(docno):
            existing_docs[(order_num, warehouse, customer, date_key)] = docno
            continue

        if exclude == "N":
            continue

        try:
            qty = float(qty_raw.replace(",", "")) if qty_raw else 0
        except ValueError:
            qty = 0

        if qty <= 0:
            continue

        orders.append({
            "row": i + 1,
            "order_num": order_num,
            "warehouse": warehouse,
            "customer": customer,
            "timestamp": timestamp,
            "date_key": date_key,
            "qty": qty,
            "product": product,
            "pack_type": pack_type,
            "is_retry": exclude == "R",
            "use_today": use_today,
        })

    return orders, existing_docs
