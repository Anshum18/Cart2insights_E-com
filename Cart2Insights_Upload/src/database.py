"""Create MySQL database, load cleaned CSVs, and apply relational constraints."""
import os
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects import mysql
from src.config import CLEAN_DIR, get_engine, get_database_name
from src.data_pipeline import TABLE_FILES, PRIMARY_KEYS, DATE_COLUMNS

LOAD_ORDER = ["customers", "category_translation", "products", "sellers", "orders", "order_items", "order_payments", "order_reviews", "geolocation"]
 
FOREIGN_KEYS = [
    ("orders", "customer_id", "customers", "customer_id", "fk_orders_customers"),
    ("order_items", "order_id", "orders", "order_id", "fk_items_orders"),
    ("order_items", "product_id", "products", "product_id", "fk_items_products"),
    ("order_items", "seller_id", "sellers", "seller_id", "fk_items_sellers"),
    ("order_payments", "order_id", "orders", "order_id", "fk_payments_orders"),
    ("order_reviews", "order_id", "orders", "order_id", "fk_reviews_orders"),
]


def create_database():
    engine = get_engine(with_database=False)
    db_name = get_database_name()
    with engine.begin() as conn:
        conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    engine.dispose()
    # Confirm target database connection.
    db_engine = get_engine(with_database=True)
    with db_engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    db_engine.dispose()
    print(f"Database `{db_name}` is ready.")


def _dtype_map(df: pd.DataFrame) -> dict:
    mapping = {}
    id_columns = {
        "order_id", "customer_id", "customer_unique_id", "product_id", "seller_id",
        "review_id", "product_category_name", "customer_city", "seller_city",
        "customer_state", "seller_state", "payment_type", "order_status",
    }
    for col in df.columns:
        series = df[col]
        if col in id_columns:
            mapping[col] = mysql.VARCHAR(100)
        elif pd.api.types.is_datetime64_any_dtype(series):
            mapping[col] = mysql.DATETIME()
        elif pd.api.types.is_integer_dtype(series):
            mapping[col] = mysql.BIGINT()
        elif pd.api.types.is_float_dtype(series):
            mapping[col] = mysql.DOUBLE()
        else:
            max_len = int(series.dropna().astype(str).str.len().max() or 64) if series.notna().any() else 64
            mapping[col] = mysql.VARCHAR(min(max(max_len, 1), 255)) if max_len <= 255 else mysql.TEXT()
    return mapping


def _read_cleaned(table: str) -> pd.DataFrame:
    path = CLEAN_DIR / f"{table}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run: python -m src.data_pipeline clean")
    parse_dates = [c for c in DATE_COLUMNS.get(table, [])]
    return pd.read_csv(path, low_memory=False, parse_dates=parse_dates)


def _validate_keys(tables: dict[str, pd.DataFrame]):
    for table, keys in PRIMARY_KEYS.items():
        df = tables[table]
        missing = [c for c in keys if c not in df.columns]
        if missing:
            raise ValueError(f"{table} is missing key columns: {missing}")
        bad = int(df[keys].isna().any(axis=1).sum() + df.duplicated(keys).sum())
        if bad:
            raise ValueError(f"Cannot create primary key for {table}{keys}: {bad} rows have null/duplicate key values. Review the quality report.")


def _validate_foreign_keys(tables: dict[str, pd.DataFrame]):
    for child, child_col, parent, parent_col, _ in FOREIGN_KEYS:
        child_values = set(tables[child][child_col].dropna().astype(str))
        parent_values = set(tables[parent][parent_col].dropna().astype(str))
        orphans = child_values - parent_values
        if orphans:
            raise ValueError(f"Foreign key check failed: {child}.{child_col} has {len(orphans)} unmatched values in {parent}.{parent_col}. Inspect data before loading.")


def load_cleaned_tables():
    create_database()
    tables = {name: _read_cleaned(name) for name in LOAD_ORDER}
    _validate_keys(tables)
    _validate_foreign_keys(tables)
    engine = get_engine()
    try:
        for name in LOAD_ORDER:
            df = tables[name]
            print(f"Loading {name}: {len(df):,} rows...")
            df.to_sql(name, con=engine, if_exists="replace", index=False, chunksize=1000, dtype=_dtype_map(df), method="multi")
        with engine.begin() as conn:
            for table, keys in PRIMARY_KEYS.items():
                cols = ", ".join(f"`{c}`" for c in keys)
                conn.execute(text(f"ALTER TABLE `{table}` ADD PRIMARY KEY ({cols})"))
            for child, child_col, parent, parent_col, constraint in FOREIGN_KEYS:
                conn.execute(text(
                    f"ALTER TABLE `{child}` ADD CONSTRAINT `{constraint}` "
                    f"FOREIGN KEY (`{child_col}`) REFERENCES `{parent}` (`{parent_col}`)"
                ))
        print("All cleaned tables loaded and primary/foreign keys applied.")
        verify_database(engine)
    finally:
        engine.dispose()


def verify_database(engine=None):
    own_engine = engine is None
    engine = engine or get_engine()
    try:
        with engine.connect() as conn:
            names = list(LOAD_ORDER)
            for name in names:
                count = conn.execute(text(f"SELECT COUNT(*) FROM `{name}`")).scalar_one()
                print(f"{name}: {count:,} rows in MySQL")
    finally:
        if own_engine:
            engine.dispose()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["create", "load", "verify"])
    action = parser.parse_args().action
    if action == "create":
        create_database()
    elif action == "load":
        load_cleaned_tables()
    else:
        verify_database()
