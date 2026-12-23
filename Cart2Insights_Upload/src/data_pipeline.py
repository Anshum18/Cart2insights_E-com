"""Inspect and clean the nine Olist CSV files used by Cart2Insights."""
from pathlib import Path
import json
import pandas as pd
from src.config import RAW_DIR, CLEAN_DIR, REPORT_DIR

TABLE_FILES = {
    "orders": "olist_orders_dataset.csv",
    "customers": "olist_customers_dataset.csv", 
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

DATE_COLUMNS = {
    "orders": ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"],
    "order_items": ["shipping_limit_date"],
    "order_reviews": ["review_creation_date", "review_answer_timestamp"],
}

ZIP_COLUMNS = {
    "customers": ["customer_zip_code_prefix"],
    "sellers": ["seller_zip_code_prefix"],
    "geolocation": ["geolocation_zip_code_prefix"],
}

PRIMARY_KEYS = {
    "orders": ["order_id"],
    "customers": ["customer_id"],
    "order_items": ["order_id", "order_item_id"],
    "order_payments": ["order_id", "payment_sequential"],
    "order_reviews": ["review_id", "order_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "category_translation": ["product_category_name"],
    # geolocation has repeated ZIP prefixes and no source-aligned primary key.
}


def _read_table(table: str) -> pd.DataFrame:
    filename = TABLE_FILES[table]
    path = RAW_DIR / filename
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Download the nine Olist CSVs and place them in data/raw/."
        )
    dtype = {c: "string" for c in ZIP_COLUMNS.get(table, [])}
    return pd.read_csv(path, low_memory=False, dtype=dtype)


def load_raw_tables() -> dict[str, pd.DataFrame]:
    return {table: _read_table(table) for table in TABLE_FILES}


def inspect_data() -> dict:
    tables = load_raw_tables()
    summary = {}
    for name, df in tables.items():
        keys = PRIMARY_KEYS.get(name, [])
        duplicate_key_rows = int(df.duplicated(keys).sum()) if keys and all(k in df.columns for k in keys) else None
        summary[name] = {
            "rows": int(len(df)),
            "columns": int(len(df.columns)),
            "column_names": list(df.columns),
            "dtypes": {k: str(v) for k, v in df.dtypes.items()},
            "missing_values": {k: int(v) for k, v in df.isna().sum().items()},
            "exact_duplicate_rows": int(df.duplicated().sum()),
            "duplicate_primary_key_rows": duplicate_key_rows,
        }
        print(f"\n--- {name} ---")
        print("Shape:", df.shape)
        print(df.head(3).to_string(index=False))
        print("Missing values:\n", df.isna().sum().to_string())
        print("Exact duplicates:", int(df.duplicated().sum()))
        if keys:
            print("Duplicate key rows:", duplicate_key_rows, "Key:", keys)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / "data_inventory.json"
    out.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved inventory: {out}")
    return summary


def quality_report() -> pd.DataFrame:
    tables = load_raw_tables()
    rows = []
    for name, df in tables.items():
        keys = PRIMARY_KEYS.get(name, [])
        key_dupes = int(df.duplicated(keys).sum()) if keys else 0
        for col in df.columns:
            rows.append({
                "table": name,
                "column": col,
                "dtype": str(df[col].dtype),
                "missing_count": int(df[col].isna().sum()),
                "missing_percent": round(float(df[col].isna().mean() * 100), 2),
                "unique_values": int(df[col].nunique(dropna=True)),
                "exact_duplicate_rows_in_table": int(df.duplicated().sum()),
                "duplicate_primary_key_rows_in_table": key_dupes,
            })
    report = pd.DataFrame(rows)
    path = REPORT_DIR / "data_quality_report.csv"
    report.to_csv(path, index=False)
    print(report.to_string(index=False))
    print(f"\nSaved quality report: {path}")
    return report


def clean_all() -> dict[str, pd.DataFrame]:
    tables = load_raw_tables()
    cleaned = {}
    for name, df in tables.items():
        df = df.copy()
        # Trim string cells without filling unknown or structurally missing values.
        for col in df.select_dtypes(include=["object", "string"]).columns:
            df[col] = df[col].astype("string").str.strip()
        # Normalize selected categorical columns for consistent grouping.
        for col in ("order_status", "payment_type", "product_category_name"):
            if col in df.columns:
                df[col] = df[col].str.lower()
        if "customer_state" in df.columns:
            df["customer_state"] = df["customer_state"].str.upper()
        if "seller_state" in df.columns:
            df["seller_state"] = df["seller_state"].str.upper()
        # Parse dates; genuinely unavailable lifecycle dates remain NaT.
        for col in DATE_COLUMNS.get(name, []):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors="coerce")
        # Keep postal-code prefixes as strings and preserve leading zeroes.
        for col in ZIP_COLUMNS.get(name, []):
            if col in df.columns:
                df[col] = df[col].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(5)
        before = len(df)
        df = df.drop_duplicates().copy()  # removes exact duplicate records only
        exact_removed = before - len(df)
        keys = PRIMARY_KEYS.get(name, [])
        key_dupes = int(df.duplicated(keys).sum()) if keys else 0
        if key_dupes:
            print(f"WARNING: {name} has {key_dupes} duplicate key rows for {keys}; inspect before DB loading.")
        path = CLEAN_DIR / f"{name}.csv"
        df.to_csv(path, index=False)
        cleaned[name] = df
        print(f"{name}: {before:,} -> {len(df):,} rows; exact duplicates removed={exact_removed:,}; key duplicates={key_dupes:,}")
    print(f"\nCleaned files saved to: {CLEAN_DIR}")
    return cleaned


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "quality", "clean"])
    args = parser.parse_args()
    if args.action == "inspect":
        inspect_data()
    elif args.action == "quality":
        quality_report()
    else:
        clean_all()
