"""
Cart2Insights | E-Commerce Analytics (Streamlit + SQL, single file)

Run:  streamlit run app_new.py
Tables: orders, customers, order_items, order_reviews, products, category_translation, sellers
DB config (.env): DATABASE_URL   or   DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
Needs MySQL 8+ (CTEs and window functions) and: streamlit pandas plotly sqlalchemy pymysql python-dotenv
"""
import os
from decimal import Decimal

import pandas as pd
import plotly.express as px  # type: ignore
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(page_title="Cart2Insights | E-Commerce Analytics", page_icon="🛒", layout="wide")

# Base datasets (same logic as your queries.py), built as CTEs so everything stays in SQL
BASE = """
WITH item_totals AS (
    SELECT order_id, SUM(price) AS item_revenue,
           SUM(price + freight_value) AS total_order_value,
           SUM(freight_value) AS freight_total,
           COUNT(*) AS item_count
    FROM order_items GROUP BY order_id
),
review_totals AS (
    SELECT order_id, AVG(review_score) AS average_review_score
    FROM order_reviews GROUP BY order_id
),
base_orders AS (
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
),
base_items AS (
    SELECT oi.order_id, oi.order_item_id, oi.product_id, oi.seller_id, oi.price, oi.freight_value,
           COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category_name,
           s.seller_state
    FROM order_items oi
    LEFT JOIN products p ON oi.product_id = p.product_id
    LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
    LEFT JOIN sellers s ON oi.seller_id = s.seller_id
),
base_reviews AS (
    SELECT order_id, review_score FROM order_reviews
)
"""

# Shared CTEs: apply all sidebar filters once
F = BASE + """
, filtered_orders AS (
    SELECT o.* FROM base_orders o
    WHERE DATE(o.order_purchase_timestamp) BETWEEN :start_date AND :end_date
      AND (:status = 'All' OR o.order_status = :status)
      AND (:state = 'All' OR o.customer_state = :state)
      AND (:category = 'All' OR EXISTS (
            SELECT 1 FROM base_items i WHERE i.order_id = o.order_id AND i.category_name = :category))
),
filtered_items AS (
    SELECT i.* FROM base_items i JOIN filtered_orders fo ON fo.order_id = i.order_id
    WHERE (:category = 'All' OR i.category_name = :category)
),
filtered_reviews AS (
    SELECT r.* FROM base_reviews r JOIN filtered_orders fo ON fo.order_id = r.order_id
)
"""

# ---------- Sidebar options ----------
SQL_DATE_RANGE = "SELECT MIN(DATE(order_purchase_timestamp)) min_date, MAX(DATE(order_purchase_timestamp)) max_date FROM orders"
SQL_STATUSES   = "SELECT DISTINCT order_status FROM orders WHERE order_status IS NOT NULL ORDER BY 1"
SQL_STATES     = "SELECT DISTINCT customer_state FROM customers WHERE customer_state IS NOT NULL ORDER BY 1"
SQL_CATEGORIES = BASE + "SELECT DISTINCT category_name FROM base_items ORDER BY 1"

# ---------- 1. Business Overview ----------
SQL_KPIS = F + """
SELECT COALESCE((SELECT SUM(price) FROM filtered_items), 0)                 AS revenue,
       COALESCE((SELECT SUM(price + freight_value) FROM filtered_items), 0) AS order_value,
       (SELECT COUNT(DISTINCT order_id) FROM filtered_orders)               AS n_orders,
       (SELECT COUNT(DISTINCT customer_unique_id) FROM filtered_orders)     AS n_customers,
       (SELECT COUNT(DISTINCT seller_id) FROM filtered_items)               AS n_sellers,
       (SELECT AVG(review_score) FROM filtered_reviews)                     AS avg_review
"""

SQL_MONTHLY = F + """
, m AS (SELECT DATE_FORMAT(fo.order_purchase_timestamp, '%Y-%m') AS month,
               SUM(fi.price) AS item_revenue, SUM(fi.price + fi.freight_value) AS order_value
        FROM filtered_orders fo JOIN filtered_items fi ON fi.order_id = fo.order_id
        GROUP BY 1)
SELECT month, item_revenue, order_value,
       ROUND(100 * (order_value - LAG(order_value) OVER (ORDER BY month))
             / NULLIF(LAG(order_value) OVER (ORDER BY month), 0), 2) AS mom_growth_pct
FROM m ORDER BY month
"""

SQL_STATUS_MIX = F + """
SELECT order_status, COUNT(DISTINCT order_id) AS orders
FROM filtered_orders GROUP BY order_status ORDER BY orders DESC
"""

# ---------- 2. Sales Analysis ----------
SQL_CATEGORY_SALES = F + """
SELECT category_name, SUM(price + freight_value) AS order_value, SUM(price) AS item_revenue, COUNT(*) AS items_sold
FROM filtered_items GROUP BY category_name ORDER BY order_value DESC LIMIT 15
"""

SQL_STATE_SALES = F + """
SELECT fo.customer_state, SUM(fi.price + fi.freight_value) AS order_value,
       ROUND(100 * SUM(fi.price + fi.freight_value) / (SELECT SUM(price + freight_value) FROM filtered_items), 2) AS pct_of_total
FROM filtered_orders fo JOIN filtered_items fi ON fi.order_id = fo.order_id
GROUP BY fo.customer_state ORDER BY order_value DESC
"""

SQL_TOP_PRODUCTS = F + """
SELECT product_id, COUNT(*) AS items_sold, SUM(price) AS item_revenue,
       RANK() OVER (ORDER BY SUM(price) DESC) AS revenue_rank
FROM filtered_items GROUP BY product_id ORDER BY item_revenue DESC LIMIT 15
"""

# ---------- 3. Customer Analysis ----------
C = ", cs AS (SELECT customer_unique_id, COUNT(DISTINCT order_id) AS order_count, SUM(total_order_value) AS spending FROM filtered_orders GROUP BY 1)"

SQL_CUSTOMER_TYPE = F + C + """
SELECT CASE WHEN order_count > 1 THEN 'Repeat' ELSE 'One-time' END AS customer_type,
       COUNT(*) AS customers, SUM(spending) AS total_spending
FROM cs GROUP BY 1
"""

SQL_SPENDING_DIST = F + C + """
SELECT FLOOR(spending / 50) * 50 AS spending_bucket, COUNT(*) AS customers
FROM cs GROUP BY 1 ORDER BY 1
"""

SQL_TOP_CUSTOMERS = F + C + """
SELECT customer_unique_id, order_count, spending FROM cs ORDER BY spending DESC LIMIT 15
"""

SQL_CUSTOMER_BY_STATE = F + """
SELECT customer_state, COUNT(DISTINCT customer_unique_id) AS customers
FROM filtered_orders GROUP BY customer_state ORDER BY customers DESC
"""

# ---------- 4. Seller & Product Analysis ----------
SQL_TOP_SELLERS = F + """
SELECT seller_id, SUM(price) AS seller_revenue, COUNT(DISTINCT order_id) AS orders, COUNT(order_item_id) AS items,
       RANK() OVER (ORDER BY SUM(price) DESC) AS revenue_rank
FROM filtered_items GROUP BY seller_id ORDER BY seller_revenue DESC LIMIT 15
"""

SQL_SELLER_RATINGS = F + """
SELECT fi.seller_id, ROUND(AVG(r.review_score), 2) AS avg_rating, COUNT(DISTINCT fi.order_id) AS orders
FROM filtered_items fi JOIN filtered_reviews r ON r.order_id = fi.order_id
GROUP BY fi.seller_id HAVING COUNT(DISTINCT fi.order_id) >= :min_orders
ORDER BY avg_rating DESC, orders DESC LIMIT 15
"""

SQL_CATEGORY_PERFORMANCE = F + """
SELECT fi.category_name, COUNT(*) AS items_sold, SUM(fi.price) AS item_revenue,
       ROUND(AVG(fi.price), 2) AS avg_item_price, ROUND(AVG(r.review_score), 2) AS avg_rating
FROM filtered_items fi LEFT JOIN filtered_reviews r ON r.order_id = fi.order_id
GROUP BY fi.category_name ORDER BY item_revenue DESC LIMIT 15
"""

# ---------- 5. Delivery Analysis ----------
SQL_DELIVERY_KPIS = F + """
SELECT COUNT(*) AS delivered_orders, AVG(delivery_days) AS avg_delivery_days,
       AVG(delivery_delay_days) AS avg_delay_days, 100 * AVG(delivery_delay_days > 0) AS pct_delayed
FROM filtered_orders WHERE delivery_delay_days IS NOT NULL
"""

SQL_ON_TIME = F + """
SELECT CASE WHEN delivery_delay_days > 0 THEN 'Delayed' ELSE 'On time' END AS performance, COUNT(*) AS orders
FROM filtered_orders WHERE delivery_delay_days IS NOT NULL GROUP BY 1
"""

SQL_DELIVERY_DURATION = F + """
SELECT FLOOR(delivery_days) AS delivery_days, COUNT(*) AS orders
FROM filtered_orders WHERE delivery_delay_days IS NOT NULL AND delivery_days IS NOT NULL
GROUP BY 1 ORDER BY 1
"""

SQL_DELIVERY_BY_STATE = F + """
SELECT customer_state, COUNT(*) AS orders, ROUND(AVG(delivery_days), 2) AS avg_delivery_days,
       ROUND(100 * AVG(delivery_delay_days > 0), 2) AS pct_delayed
FROM filtered_orders WHERE delivery_delay_days IS NOT NULL
GROUP BY customer_state HAVING COUNT(*) >= 20 ORDER BY avg_delivery_days DESC
"""

# Used by both Delivery and Customer Experience tabs
SQL_DELAY_VS_REVIEW = F + """
, b AS (SELECT average_review_score,
               CASE WHEN delivery_delay_days <= 0 THEN '1. On time'
                    WHEN delivery_delay_days <= 3 THEN '2. 1-3 days late'
                    WHEN delivery_delay_days <= 7 THEN '3. 4-7 days late'
                    ELSE '4. 8+ days late' END AS delay_bucket
        FROM filtered_orders
        WHERE delivery_delay_days IS NOT NULL AND average_review_score IS NOT NULL)
SELECT delay_bucket, COUNT(*) AS orders, ROUND(AVG(average_review_score), 2) AS avg_review_score
FROM b GROUP BY delay_bucket ORDER BY delay_bucket
"""

# ---------- 6. Customer Experience ----------
SQL_REVIEW_DIST = F + """
SELECT review_score, COUNT(*) AS reviews FROM filtered_reviews GROUP BY review_score ORDER BY review_score
"""

SQL_REVIEWS_BY_CATEGORY = F + """
SELECT fi.category_name, COUNT(DISTINCT r.order_id) AS reviews, ROUND(AVG(r.review_score), 2) AS avg_rating
FROM filtered_items fi JOIN filtered_reviews r ON r.order_id = fi.order_id
GROUP BY fi.category_name HAVING COUNT(DISTINCT r.order_id) >= 50 ORDER BY avg_rating DESC LIMIT 15
"""


# =========================================================================== #
# Database connection + query runner
# =========================================================================== #
def _env(*names, default=""):
    for n in names:
        if os.getenv(n):
            return os.getenv(n)
    return default


@st.cache_resource
def get_engine():
    load_dotenv()
    url = os.getenv("DATABASE_URL")
    if not url:
        url = URL.create(
            "mysql+pymysql",
            username=_env("DB_USER", "MYSQL_USER", default="root"),
            password=_env("DB_PASSWORD", "MYSQL_PASSWORD", "DB_PASS"),
            host=_env("DB_HOST", "MYSQL_HOST", default="localhost"),
            port=int(_env("DB_PORT", "MYSQL_PORT", default="3306")),
            database=_env("DB_NAME", "MYSQL_DATABASE", "MYSQL_DB"),
        )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=300, show_spinner="Running SQL on MySQL...")
def run(sql: str, **params) -> pd.DataFrame:
    with get_engine().connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params)
    for c in df.columns:  # MySQL returns Decimal for SUM/AVG; Plotly needs float
        if df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


# =========================================================================== #
# Page header
# =========================================================================== #
st.markdown("""
<style>
.block-container { padding-top: 3.5rem; max-width: 1300px; }
.hero { background: linear-gradient(135deg, #4F46E5, #7C3AED); padding: 1.5rem 2rem; border-radius: 16px; margin-bottom: 1.5rem; }
.hero h1 { color: white; margin: 0; padding: 0; font-size: 2rem; }
.hero p { color: #E0E7FF; margin: 0.4rem 0 0 0; }
[data-testid="stMetric"] { background: white; border: 1px solid #E2E8F0; border-left: 5px solid #4F46E5;
    border-radius: 12px; padding: 1rem; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06); }
[data-testid="stMetricValue"] { font-size: 1.6rem; }
</style>
<div class="hero"><h1>🛒 Cart2Insights</h1>
<p>Decoding E-Commerce Performance | Data-driven business analytics</p></div>
""", unsafe_allow_html=True)

# =========================================================================== #
# Sidebar filters
# =========================================================================== #
try:
    dr = run(SQL_DATE_RANGE)
    status_list = run(SQL_STATUSES)["order_status"].tolist()
    state_list = run(SQL_STATES)["customer_state"].tolist()
    category_list = run(SQL_CATEGORIES)["category_name"].tolist()
except Exception as exc:
    st.error("Could not load data from MySQL. Check that MySQL is running, your .env values are correct, "
             "and the tables `orders`, `items`, `reviews` exist.")
    st.code(str(exc))
    st.stop()

if dr.empty or pd.isna(dr.loc[0, "min_date"]):
    st.warning("No order data found in the database.")
    st.stop()

min_date = pd.to_datetime(dr.loc[0, "min_date"]).date()
max_date = pd.to_datetime(dr.loc[0, "max_date"]).date()

with st.sidebar:
    st.header("Dashboard Filters")
    selected_dates = st.date_input("Order purchase date range", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    selected_status = st.selectbox("Order status", ["All"] + status_list)
    selected_state = st.selectbox("Customer state", ["All"] + state_list)
    selected_category = st.selectbox("Product category", ["All"] + category_list)

if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
    start_date, end_date = selected_dates
elif isinstance(selected_dates, (tuple, list)):
    st.info("Select an end date to apply the date filter.")
    st.stop()
else:
    start_date = end_date = selected_dates

P = dict(start_date=start_date, end_date=end_date, status=selected_status,
         state=selected_state, category=selected_category)


def query(sql, **extra):
    """Run a SQL query with the sidebar filters; show the error on screen if it fails."""
    try:
        return run(sql, **P, **extra)
    except Exception as exc:
        st.error("SQL query failed")
        st.code(str(exc))
        return pd.DataFrame()


# =========================================================================== #
# KPI cards
# =========================================================================== #
kpi = query(SQL_KPIS)
if kpi.empty:
    st.stop()
kpi = kpi.iloc[0]
n_orders = int(kpi["n_orders"])
avg_review = float(kpi["avg_review"]) if pd.notna(kpi["avg_review"]) else 0.0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Item Revenue", f"R$ {float(kpi['revenue']):,.2f}")
k2.metric("Order Value incl. Freight", f"R$ {float(kpi['order_value']):,.2f}")
k3.metric("Orders", f"{n_orders:,}")
k4.metric("Customers", f"{int(kpi['n_customers']):,}")
k5.metric("Sellers", f"{int(kpi['n_sellers']):,}")
k6.metric("Average Review", f"{avg_review:.2f}/5" if avg_review else "N/A")
st.caption("Revenue = item prices excluding freight. Order value = item prices + freight.")

if n_orders == 0:
    st.info("No records match the selected filters.")
    st.stop()

tabs = st.tabs(["Business Overview", "Sales Analysis", "Customer Analysis",
                "Seller & Product", "Delivery Analysis", "Customer Experience"])

# --- 1. Business Overview ---------------------------------------------------
with tabs[0]:
    st.subheader("Business Overview")
    left, right = st.columns(2)
    monthly = query(SQL_MONTHLY)
    left.plotly_chart(px.line(monthly, x="month", y="order_value", markers=True, title="Monthly Order Value"), use_container_width=True)
    right.plotly_chart(px.pie(query(SQL_STATUS_MIX), names="order_status", values="orders", title="Order Status Mix"), use_container_width=True)
    st.markdown("**Monthly revenue and month-over-month growth**")
    st.dataframe(monthly, use_container_width=True)

# --- 2. Sales Analysis ------------------------------------------------------
with tabs[1]:
    st.subheader("Sales Analysis")
    left, right = st.columns(2)
    cat = query(SQL_CATEGORY_SALES)
    left.plotly_chart(px.bar(cat, x="order_value", y="category_name", orientation="h", title="Top Categories by Order Value"), use_container_width=True)
    right.plotly_chart(px.bar(query(SQL_STATE_SALES), x="customer_state", y="order_value", title="Order Value by Customer State"), use_container_width=True)
    st.dataframe(cat, use_container_width=True)
    st.markdown("**Top-selling products**")
    st.dataframe(query(SQL_TOP_PRODUCTS), use_container_width=True)

# --- 3. Customer Analysis ---------------------------------------------------
with tabs[2]:
    st.subheader("Customer Analysis")
    left, right = st.columns(2)
    left.plotly_chart(px.pie(query(SQL_CUSTOMER_TYPE), names="customer_type", values="customers", title="One-time vs Repeat Customers"), use_container_width=True)
    right.plotly_chart(px.bar(query(SQL_SPENDING_DIST), x="spending_bucket", y="customers", title="Customer Spending Distribution (R$50 buckets)"), use_container_width=True)
    st.plotly_chart(px.bar(query(SQL_CUSTOMER_BY_STATE), x="customer_state", y="customers", title="Customer Distribution by State"), use_container_width=True)
    st.markdown("**Top customers by spending**")
    st.dataframe(query(SQL_TOP_CUSTOMERS), use_container_width=True)

# --- 4. Seller & Product ----------------------------------------------------
with tabs[3]:
    st.subheader("Seller & Product Analysis")
    sellers = query(SQL_TOP_SELLERS)
    left, right = st.columns(2)
    left.plotly_chart(px.bar(sellers, x="seller_revenue", y="seller_id", orientation="h", title="Top Sellers by Item Revenue"), use_container_width=True)
    right.plotly_chart(px.bar(query(SQL_TOP_PRODUCTS), x="item_revenue", y="product_id", orientation="h", title="Top Products by Item Revenue"), use_container_width=True)
    st.dataframe(sellers, use_container_width=True)
    st.markdown("**Seller ratings**")
    min_orders = st.slider("Minimum orders per seller", 1, 100, 10)
    st.dataframe(query(SQL_SELLER_RATINGS, min_orders=min_orders), use_container_width=True)
    st.markdown("**Product category performance**")
    st.dataframe(query(SQL_CATEGORY_PERFORMANCE), use_container_width=True)

# --- 5. Delivery Analysis ---------------------------------------------------
with tabs[4]:
    st.subheader("Delivery Analysis")
    dk = query(SQL_DELIVERY_KPIS)
    if not dk.empty and int(dk.loc[0, "delivered_orders"]) > 0:
        dk = dk.iloc[0]
        left, right = st.columns(2)
        left.plotly_chart(px.pie(query(SQL_ON_TIME), names="performance", values="orders", title="On-time vs Delayed Orders"), use_container_width=True)
        right.plotly_chart(px.bar(query(SQL_DELIVERY_DURATION), x="delivery_days", y="orders", title="Delivery Duration (Days)"), use_container_width=True)
        m1, m2, m3 = st.columns(3)
        m1.metric("Average Delivery Days", f"{float(dk['avg_delivery_days']):.2f}")
        m2.metric("Average Delay (Days; positive = late)", f"{float(dk['avg_delay_days']):.2f}")
        m3.metric("Delayed Orders", f"{float(dk['pct_delayed']):.1f}%")
        by_state = query(SQL_DELIVERY_BY_STATE)
        st.plotly_chart(px.bar(by_state, x="customer_state", y="avg_delivery_days", title="Average Delivery Days by State (20+ orders)"), use_container_width=True)
        st.dataframe(by_state, use_container_width=True)
        st.plotly_chart(px.bar(query(SQL_DELAY_VS_REVIEW), x="delay_bucket", y="avg_review_score", title="Delivery Delay vs Review Score"), use_container_width=True)
    else:
        st.info("No delivered orders with delivery dates in this filter.")

# --- 6. Customer Experience -------------------------------------------------
with tabs[5]:
    st.subheader("Customer Experience")
    score = query(SQL_REVIEW_DIST)
    if not score.empty:
        left, right = st.columns(2)
        left.plotly_chart(px.bar(score, x="review_score", y="reviews", title="Review Score Distribution"), use_container_width=True)
        right.plotly_chart(px.bar(query(SQL_DELAY_VS_REVIEW), x="delay_bucket", y="avg_review_score", title="Rating vs Delivery Performance"), use_container_width=True)
        st.markdown("**Reviews by category (50+ reviews)**")
        st.dataframe(query(SQL_REVIEWS_BY_CATEGORY), use_container_width=True)
    else:
        st.info("No reviews available for the selected filters.")

st.divider()
st.caption("Cart2Insights | Always interpret dashboard metrics with their definitions and dataset limitations.")
