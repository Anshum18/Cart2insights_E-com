"""Build business-level order, customer, seller and category features."""
import pandas as pd
from src.config import CLEAN_DIR, FEATURE_DIR


def read_clean(table, dates=None):
    path = CLEAN_DIR / f"{table}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Clean the data first.")
    return pd.read_csv(path, low_memory=False, parse_dates=dates or [])


def build_features(): 
    orders = read_clean("orders", ["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"])
    customers = read_clean("customers")
    items = read_clean("order_items", ["shipping_limit_date"])
    products = read_clean("products")
    sellers = read_clean("sellers")
    translation = read_clean("category_translation")

    for c in ["price", "freight_value"]:
        items[c] = pd.to_numeric(items[c], errors="coerce").fillna(0)
    items["item_order_value"] = items["price"] + items["freight_value"]

    item_totals = items.groupby("order_id", as_index=False).agg(
        item_revenue=("price", "sum"),
        freight_total=("freight_value", "sum"),
        total_order_value=("item_order_value", "sum"),
        item_count=("order_item_id", "count"),
        product_count=("product_id", "nunique"),
        seller_count=("seller_id", "nunique"),
    )
    order_features = orders.merge(item_totals, on="order_id", how="left")
    order_features["item_revenue"] = order_features["item_revenue"].fillna(0)
    order_features["freight_total"] = order_features["freight_total"].fillna(0)
    order_features["total_order_value"] = order_features["total_order_value"].fillna(0)
    order_features["item_count"] = order_features["item_count"].fillna(0).astype(int)
    order_features["delivery_days"] = (
        order_features["order_delivered_customer_date"] - order_features["order_purchase_timestamp"]
    ).dt.total_seconds() / 86400
    order_features["delivery_delay_days"] = (
        order_features["order_delivered_customer_date"] - order_features["order_estimated_delivery_date"]
    ).dt.total_seconds() / 86400
    order_features["delivery_status"] = "unknown"
    valid_delivery = order_features["delivery_delay_days"].notna()
    order_features.loc[valid_delivery & (order_features["delivery_delay_days"] <= 0), "delivery_status"] = "on_time"
    order_features.loc[valid_delivery & (order_features["delivery_delay_days"] > 0), "delivery_status"] = "delayed"

    customer_map = customers[["customer_id", "customer_unique_id", "customer_state", "customer_city"]]
    order_customer = order_features.merge(customer_map, on="customer_id", how="left")
    customer_features = order_customer.groupby("customer_unique_id", dropna=False, as_index=False).agg(
        customer_order_count=("order_id", "nunique"),
        customer_total_spending=("total_order_value", "sum"),
        customer_average_order_value=("total_order_value", "mean"),
        first_order_date=("order_purchase_timestamp", "min"),
        last_order_date=("order_purchase_timestamp", "max"),
    )
    customer_features["repeat_customer"] = customer_features["customer_order_count"] > 1

    seller_features = items.groupby("seller_id", as_index=False).agg(
        seller_revenue=("price", "sum"),
        seller_freight_value=("freight_value", "sum"),
        seller_order_count=("order_id", "nunique"),
        seller_item_count=("order_item_id", "count"),
    ).merge(sellers, on="seller_id", how="left")

    product_categories = products.merge(translation, on="product_category_name", how="left")
    english_col = "product_category_name_english" if "product_category_name_english" in product_categories.columns else None
    product_categories["category_name"] = product_categories[english_col].fillna(product_categories["product_category_name"]) if english_col else product_categories["product_category_name"]
    item_categories = items.merge(product_categories[["product_id", "category_name"]], on="product_id", how="left")
    item_categories["category_name"] = item_categories["category_name"].fillna("unknown")
    order_category = item_categories.groupby(["order_id", "category_name"], as_index=False).agg(
        category_order_value=("item_order_value", "sum"),
        category_item_revenue=("price", "sum"),
        category_item_count=("order_item_id", "count"),
    )

    outputs = {
        "order_features": order_features,
        "customer_features": customer_features,
        "seller_features": seller_features,
        "order_category_features": order_category,
    }
    for name, df in outputs.items():
        path = FEATURE_DIR / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"Saved {name}: {len(df):,} rows -> {path}")
    return outputs


if __name__ == "__main__":
    build_features()
