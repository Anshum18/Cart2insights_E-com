"""Read dashboard datasets from MySQL; child tables are aggregated separately to prevent row multiplication."""
import pandas as pd
from sqlalchemy import text
from src.config import get_engine

ORDERS_SQL = """
WITH item_totals AS (
    SELECT order_id, SUM(price) AS item_revenue,
           SUM(price + freight_value) AS total_order_value,
           SUM(freight_value) AS freight_total,
           COUNT(*) AS item_count
    FROM order_items GROUP BY order_id
), review_totals AS (
    SELECT order_id, AVG(review_score) AS average_review_score
    FROM order_reviews GROUP BY order_id
)
SELECT o.order_id, o.customer_id, c.customer_unique_id, c.customer_state,
       o.order_status, o.order_purchase_timestamp,
       o.order_delivered_customer_date, o.order_estimated_delivery_date,
       COALESCE(i.item_revenue, 0) AS item_revenue,
       COALESCE(i.total_order_value, 0) AS total_order_value,
       COALESCE(i.freight_total, 0) AS freight_total,
       COALESCE(i.item_count, 0) AS item_count,
       r.average_review_score,
       CASE WHEN o.order_delivered_customer_date IS NULL OR o.order_estimated_delivery_date IS NULL THEN NULL
            ELSE TIMESTAMPDIFF(HOUR, o.order_estimated_delivery_date, o.order_delivered_customer_date)/24 END AS delivery_delay_days,
       CASE WHEN o.order_delivered_customer_date IS NULL THEN NULL
            ELSE TIMESTAMPDIFF(HOUR, o.order_purchase_timestamp, o.order_delivered_customer_date)/24 END AS delivery_days
FROM orders o
LEFT JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN item_totals i ON o.order_id = i.order_id
LEFT JOIN review_totals r ON o.order_id = r.order_id
"""

ITEMS_SQL = """
SELECT oi.order_id, oi.order_item_id, oi.product_id, oi.seller_id,
       oi.price, oi.freight_value,
       COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category_name,
       s.seller_state
FROM order_items oi
LEFT JOIN products p ON oi.product_id = p.product_id
LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
LEFT JOIN sellers s ON oi.seller_id = s.seller_id
"""

REVIEWS_SQL = "SELECT order_id, review_score FROM order_reviews"


def load_dashboard_data():
    engine = get_engine()
    try:
        with engine.connect() as conn:
            orders = pd.read_sql(text(ORDERS_SQL), conn, parse_dates=["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"])
            items = pd.read_sql(text(ITEMS_SQL), conn)
            reviews = pd.read_sql(text(REVIEWS_SQL), conn)
        return orders, items, reviews
    finally:
        engine.dispose()
