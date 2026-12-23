"""Run business SQL examples against the MySQL database."""
import pandas as pd
from sqlalchemy import text
from src.config import get_engine, SQL_RESULT_DIR

QUERIES = {
    "monthly_revenue": """ 
        WITH order_value AS (
            SELECT order_id, SUM(price) AS item_revenue, SUM(price + freight_value) AS order_value
            FROM order_items GROUP BY order_id
        )
        SELECT DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m') AS month,
               COUNT(DISTINCT o.order_id) AS total_orders,
               ROUND(SUM(ov.item_revenue), 2) AS item_revenue,
               ROUND(SUM(ov.order_value), 2) AS order_value_including_freight
        FROM orders o JOIN order_value ov ON o.order_id = ov.order_id
        GROUP BY month ORDER BY month
    """,
    "category_revenue": """
        SELECT COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
               ROUND(SUM(oi.price + oi.freight_value), 2) AS revenue,
               COUNT(DISTINCT oi.order_id) AS orders
        FROM order_items oi JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
        GROUP BY category ORDER BY revenue DESC
    """,
    "top_products": """
        SELECT oi.product_id, COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
               COUNT(*) AS items_sold, ROUND(SUM(oi.price), 2) AS item_revenue
        FROM order_items oi JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
        GROUP BY oi.product_id, category ORDER BY item_revenue DESC LIMIT 20
    """,
    "sales_by_state": """
        SELECT c.customer_state AS state, COUNT(DISTINCT o.order_id) AS orders,
            #    ROUND(SUM(oi.price + oi.freight_value), 2) AS order_value
               ROUND(SUM(oi.order_value), 2) AS order_value
        FROM orders o JOIN customers c ON o.customer_id = c.customer_id
        JOIN (SELECT order_id, SUM(price + freight_value) AS order_value, SUM(price) AS item_revenue FROM order_items GROUP BY order_id) oi
          ON o.order_id = oi.order_id
        GROUP BY c.customer_state ORDER BY order_value DESC
    """,
    "top_customers": """
        WITH order_value AS (
            SELECT order_id, SUM(price + freight_value) AS value FROM order_items GROUP BY order_id
        ), customer_spend AS (
            SELECT c.customer_unique_id, COUNT(DISTINCT o.order_id) AS order_count,
                   SUM(ov.value) AS total_spending
            FROM orders o JOIN customers c ON o.customer_id = c.customer_id
            JOIN order_value ov ON o.order_id = ov.order_id
            GROUP BY c.customer_unique_id
        )
        SELECT customer_unique_id, order_count, ROUND(total_spending, 2) AS total_spending,
               DENSE_RANK() OVER (ORDER BY total_spending DESC) AS spend_rank
        FROM customer_spend ORDER BY spend_rank LIMIT 20
    """,
    "seller_performance": """
        WITH seller_sales AS (
            SELECT seller_id, COUNT(DISTINCT order_id) AS order_count,
                   COUNT(*) AS items_sold, SUM(price) AS seller_revenue
            FROM order_items GROUP BY seller_id
        )
        SELECT s.seller_id, s.seller_state, ss.order_count, ss.items_sold,
               ROUND(ss.seller_revenue, 2) AS seller_revenue,
               ROW_NUMBER() OVER (ORDER BY ss.seller_revenue DESC) AS revenue_rank
        FROM seller_sales ss JOIN sellers s ON ss.seller_id = s.seller_id
        ORDER BY revenue_rank LIMIT 20
    """,
    "delivery_performance": """
        SELECT c.customer_state AS state, COUNT(*) AS delivered_orders,
               ROUND(AVG(TIMESTAMPDIFF(HOUR, o.order_purchase_timestamp, o.order_delivered_customer_date))/24, 2) AS avg_delivery_days,
               ROUND(AVG(CASE WHEN o.order_delivered_customer_date <= o.order_estimated_delivery_date THEN 1 ELSE 0 END)*100, 2) AS on_time_percent
        FROM orders o JOIN customers c ON o.customer_id = c.customer_id
        WHERE o.order_delivered_customer_date IS NOT NULL AND o.order_estimated_delivery_date IS NOT NULL
        GROUP BY c.customer_state ORDER BY avg_delivery_days
    """,
    "review_distribution": """
        SELECT review_score, COUNT(*) AS review_count
        FROM order_reviews GROUP BY review_score ORDER BY review_score
    """,
    "orders_above_average_value": """
        WITH order_value AS (
            SELECT order_id, SUM(price + freight_value) AS value FROM order_items GROUP BY order_id
        )
        SELECT order_id, ROUND(value, 2) AS order_value
        FROM order_value
        WHERE value > (SELECT AVG(value) FROM order_value)
        ORDER BY value DESC LIMIT 100
    """,
}


def run_sql_analysis():
    engine = get_engine()
    try:
        for name, query in QUERIES.items():
            df = pd.read_sql(text(query), engine)
            out = SQL_RESULT_DIR / f"{name}.csv"
            df.to_csv(out, index=False)
            print(f"{name}: {len(df):,} rows -> {out}")
            print(df.head(5).to_string(index=False))
    finally:
        engine.dispose()


if __name__ == "__main__":
    run_sql_analysis()
