# Cart2Insights – Decoding E-Commerce Performance

End-to-end e-commerce analytics using Python, Pandas, MySQL, SQL, statistical tests, and Streamlit.

## Dataset

This code expects the nine CSV files from the Brazilian E-Commerce Public Dataset by Olist:

- `olist_orders_dataset.csv`
- `olist_customers_dataset.csv`
- `olist_order_items_dataset.csv`
- `olist_order_payments_dataset.csv`
- `olist_order_reviews_dataset.csv`
- `olist_products_dataset.csv`
- `olist_sellers_dataset.csv`
- `olist_geolocation_dataset.csv`
- `product_category_name_translation.csv`

Place all nine files in `data/raw/`. Do not rename the files unless you also update `TABLE_FILES` in `src/data_pipeline.py`.

## 1. Windows setup

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, use Command Prompt:

```cmd
.venv\Scripts\activate.bat
```

## 2. Configure MySQL

1. Start MySQL Server.
2. Copy `.env.example` to `.env`.
3. Add your local MySQL username and password in `.env`.
4. Do not upload `.env` to GitHub.

## 3. Run the workflow in order

```bash
# Stage 1: inspect the nine raw CSV files
python -m src.data_pipeline inspect

# Stage 2: data quality report
python -m src.data_pipeline quality

# Stage 3: clean files (raw data is not modified)
python -m src.data_pipeline clean

# Stage 4: create MySQL database, load cleaned tables, apply keys
python -m src.database load

# Stage 5: build order, customer, seller, and category features
python -m src.feature_engineering

# Stage 6: execute SQL examples and save query outputs
python -m src.sql_analysis

# Stage 7: create EDA charts
python -m src.analysis eda

# Stage 8: run the three statistical tests
python -m src.analysis stats

# Stage 9: launch the dashboard
python -m streamlit run streamlit/app.py
```

Open the local URL shown by Streamlit (usually `http://localhost:8501`).

## 4. Jupyter notebooks

Run `jupyter notebook` from the project root and execute notebooks 01 through 07 in order. Notebook 04 requires the MySQL tables to have been loaded. Notebook 05 requires cleaned CSVs. The final dashboard also requires MySQL to be running.

## Important analytical choices

- Raw files are preserved; cleaning writes separate files to `data/cleaned/`.
- Exact duplicate rows are removed. Missing lifecycle dates are not fabricated or filled.
- `order_reviews` uses the composite key `(review_id, order_id)`; `review_id` alone may repeat.
- `geolocation` has no single-column primary key because ZIP prefixes can repeat. Exact duplicate records are removed during cleaning.
- One-to-many child tables (items, payments, reviews) are aggregated before joining to order-level metrics to avoid inflated totals.
- Item revenue is `SUM(price)`; order value including freight is `SUM(price + freight_value)`.
- Delivery delay is actual delivery timestamp minus estimated delivery timestamp. Positive means late; zero or negative means on time.
- Customer identity for repeat purchase analysis is `customer_unique_id`, not the order-specific `customer_id`.
- For chi-square, the dominant payment method is defined as the payment type with the largest total `payment_value` for each order. Orders without payment rows are labelled `no_payment_record`.
- The ANOVA compares order-category values for the 10 most frequently observed categories with at least 30 observations. Check the variance diagnostic and explain limitations.

## Outputs

- `reports/data_inventory.json`
- `reports/data_quality_report.csv`
- `data/cleaned/*.csv`
- `data/features/*.csv`
- `reports/sql_results/*.csv`
- `reports/figures/*.png`
- `reports/statistical_results.json`

## Troubleshooting

- Missing CSV error: check all nine filenames and the `data/raw/` location.
- MySQL connection error: confirm the service is running and `.env` values are correct.
- Access denied: check username/password and database privileges.
- Duplicate/foreign-key error: inspect `reports/data_quality_report.csv`; do not silently drop non-exact records.
- Streamlit import error: run from the project root with the virtual environment activated.
