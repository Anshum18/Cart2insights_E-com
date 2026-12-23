-- MySQL schema notes for Cart2Insights.
-- The loader in src/database.py creates typed tables from the cleaned CSV files,
-- validates keys and then applies the PK/FK constraints listed below.
-- Run from the project root: python -m src.database load

CREATE DATABASE IF NOT EXISTS cart2insights;
USE cart2insights;
SHOW TABLES;
SELECT COUNT(*) AS customers_count FROM customers;
SELECT COUNT(*) AS orders_count FROM orders;
SELECT COUNT(*) AS products_count FROM products;
SELECT COUNT(*) AS order_items_count FROM order_items;
SELECT COUNT(*) AS sellers_count FROM sellers;
SELECT COUNT(*) AS payments_count FROM order_payments;
SELECT COUNT(*) AS reviews_count FROM order_reviews;
SELECT COUNT(*) AS geolocation_count FROM geolocation;
SELECT COUNT(*) AS category_translation_count FROM category_translation;
-- Primary keys applied by src/database.py:
-- customers(customer_id)
-- orders(order_id)
-- order_items(order_id, order_item_id)
-- order_payments(order_id, payment_sequential)
-- order_reviews(review_id, order_id)
-- products(product_id)
-- sellers(seller_id)
-- category_translation(product_category_name)
-- geolocation: no single primary key (repeated ZIP-prefix records)

-- Foreign keys applied by src/database.py:
-- orders.customer_id -> customers.customer_id
-- order_items.order_id -> orders.order_id
-- order_items.product_id -> products.product_id
-- order_items.seller_id -> sellers.seller_id
-- order_payments.order_id -> orders.order_id
-- order_reviews.order_id -> orders.order_id
