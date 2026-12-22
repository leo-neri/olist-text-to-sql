"""Downloads the public Olist dataset and loads it into a local DuckDB file.

The data is the Brazilian E-Commerce Public Dataset by Olist (about 100k orders
from 2016 to 2018), published by Olist under CC BY-NC-SA 4.0. It is not stored
in this repository; this script fetches it from Olist's own GitHub repository.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

import duckdb

BASE_URL = "https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets/"

# table name -> CSV file
TABLES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


def download(raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for filename in TABLES.values():
        target = raw_dir / filename
        if target.exists():
            continue
        print(f"downloading {filename}")
        urllib.request.urlretrieve(BASE_URL + filename, target)


def build(db_path: Path, raw_dir: Path) -> None:
    """Create the DuckDB file from the CSVs, with proper types."""
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    for table, filename in TABLES.items():
        con.execute(
            f"CREATE TABLE {table} AS SELECT * FROM read_csv_auto(?, header = true)",
            [str(raw_dir / filename)],
        )
    # One convenience view so the model does not have to repeat the join.
    con.execute("""
        CREATE VIEW products_en AS
        SELECT p.*, COALESCE(t.product_category_name_english, p.product_category_name)
                    AS category
        FROM products p
        LEFT JOIN category_translation t USING (product_category_name)
    """)
    con.close()


def main() -> None:
    raw = Path("data/raw")
    download(raw)
    build(Path("data/olist.duckdb"), raw)
    print("built data/olist.duckdb")


if __name__ == "__main__":
    main()
