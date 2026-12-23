-- Cart2Insights SQL examples (MySQL 8+). Run after loading tables.

-- 1. Monthly revenue and order value (CTE; aggregate items before joining orders).
USE cart2insights;
SHOW TABLES;
WITH item_totals AS (
    SELECT order_id, SUM(price) AS item_revenue,
           SUM(price + freight_value) AS order_value
    FROM order_items GROUP BY order_id
)
SELECT DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m') AS month,
       COUNT(DISTINCT o.order_id) AS orders,
       ROUND(SUM(i.item_revenue), 2) AS item_revenue,
       ROUND(SUM(i.order_value), 2) AS order_value_including_freight
FROM orders o JOIN item_totals i ON o.order_id = i.order_id
GROUP BY month ORDER BY month;

-- 2. Revenue by translated product category.
SELECT COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
        ROUND(SUM(oi.price + oi.freight_value), 2) AS order_value
FROM order_items oi JOIN products p ON oi.product_id = p.product_id
LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
GROUP BY category ORDER BY order_value DESC;

-- 3. Sellers ranked by revenue (window function).
WITH seller_sales AS (
    SELECT seller_id, COUNT(DISTINCT order_id) AS order_count,
           SUM(price) AS seller_revenue
    FROM order_items GROUP BY seller_id
)
SELECT seller_id, order_count, ROUND(seller_revenue, 2) AS seller_revenue,
       DENSE_RANK() OVER (ORDER BY seller_revenue DESC) AS revenue_rank
FROM seller_sales ORDER BY revenue_rank;

-- 4. Customers spending above the average customer spend (subquery + HAVING).
WITH customer_spend AS (
    SELECT c.customer_unique_id, SUM(oi.price + oi.freight_value) AS spending
    FROM orders o JOIN customers c ON o.customer_id = c.customer_id
    JOIN order_items oi ON o.order_id = oi.order_id
    GROUP BY c.customer_unique_id
)
SELECT customer_unique_id, ROUND(spending, 2) AS spending
FROM customer_spend
WHERE spending > (SELECT AVG(spending) FROM customer_spend)
ORDER BY spending DESC;
