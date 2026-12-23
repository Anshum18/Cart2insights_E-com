"""Create EDA charts and perform the three required statistical tests."""
import json
import numpy as np 
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
from src.config import CLEAN_DIR, FEATURE_DIR, FIGURE_DIR, REPORT_DIR
from src.feature_engineering import build_features, read_clean


def _load_feature(name):
    path = FEATURE_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing. Run python -m src.feature_engineering first.")
    return pd.read_csv(path, low_memory=False, parse_dates=["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"] if name == "order_features" else [])


def run_eda():
    order = _load_feature("order_features")
    cust = _load_feature("customer_features")
    cat = _load_feature("order_category_features")
    reviews = read_clean("order_reviews")
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    monthly = order.dropna(subset=["order_purchase_timestamp"]).copy()
    monthly["month"] = monthly["order_purchase_timestamp"].dt.to_period("M").astype(str)
    monthly = monthly.groupby("month", as_index=False)["total_order_value"].sum()
    plt.figure(figsize=(12, 5)); plt.plot(monthly["month"], monthly["total_order_value"], marker="o")
    plt.grid(True, alpha=0.3); plt.xticks(rotation=45, ha="right"); plt.title("Monthly Order Value (Item Price + Freight)"); plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_revenue.png", dpi=160); plt.close()

    top_categories = cat.groupby("category_name", as_index=False)["category_order_value"].sum().nlargest(12, "category_order_value")
    plt.figure(figsize=(12, 6)); plt.barh(top_categories["category_name"], top_categories["category_order_value"])
    plt.gca().invert_yaxis(); plt.title("Top Product Categories by Order Value"); plt.xlabel("Order value"); plt.tight_layout()
    plt.savefig(FIGURE_DIR / "category_revenue.png", dpi=160); plt.close()

    plt.figure(figsize=(8, 5)); plt.hist(reviews["review_score"].dropna(), bins=np.arange(0.5, 6.5, 1), rwidth=0.85)
    plt.title("Review Score Distribution"); plt.xlabel("Review Score"); plt.ylabel("Review Count"); plt.tight_layout()
    plt.savefig(FIGURE_DIR / "review_distribution.png", dpi=160); plt.close()

    plt.figure(figsize=(8, 5)); plt.hist(order["total_order_value"].clip(upper=order["total_order_value"].quantile(0.99)).dropna(), bins=40)
    plt.title("Order Value Distribution (capped at 99th percentile for display)"); plt.xlabel("Order value"); plt.ylabel("Orders"); plt.tight_layout()
    plt.savefig(FIGURE_DIR / "order_value_distribution.png", dpi=160); plt.close()

    numeric = order[["total_order_value", "item_revenue", "freight_total", "delivery_days", "delivery_delay_days", "item_count"]].apply(pd.to_numeric, errors="coerce")
    corr = numeric.corr()
    plt.figure(figsize=(9, 7)); image = plt.imshow(corr, cmap="coolwarm", vmin=-1, vmax=1)
    plt.colorbar(image, fraction=0.046, pad=0.04)
    plt.xticks(range(len(corr.columns)), corr.columns, rotation=45, ha="right")
    plt.yticks(range(len(corr.index)), corr.index)
    for row in range(len(corr.index)):
        for col in range(len(corr.columns)):
            if pd.notna(corr.iloc[row, col]):
                plt.text(col, row, f"{corr.iloc[row, col]:.2f}", ha="center", va="center", fontsize=8)
    plt.title("Order Feature Correlation"); plt.tight_layout()
    plt.savefig(FIGURE_DIR / "correlation_heatmap.png", dpi=160); plt.close()

    print("EDA complete. Charts saved in reports/figures:")
    for p in sorted(FIGURE_DIR.glob("*.png")):
        print(" -", p.name)
    print("Customer feature rows:", len(cust), "Category-order rows:", len(cat))


def run_statistics():
    order = _load_feature("order_features")
    category = _load_feature("order_category_features")
    reviews = read_clean("order_reviews")
    payments = read_clean("order_payments")
    orders = read_clean("orders")
    results = {}

    # 1) Welch independent two-sample t-test: order-level mean review score by delay group.
    review_by_order = reviews.groupby("order_id", as_index=False)["review_score"].mean()
    delivery = order[["order_id", "delivery_delay_days"]].merge(review_by_order, on="order_id", how="inner")
    delivery = delivery.dropna(subset=["delivery_delay_days", "review_score"])
    on_time = delivery.loc[delivery["delivery_delay_days"] <= 0, "review_score"].astype(float)
    delayed = delivery.loc[delivery["delivery_delay_days"] > 0, "review_score"].astype(float)
    if len(on_time) >= 2 and len(delayed) >= 2:
        t_stat, p_val = stats.ttest_ind(delayed, on_time, equal_var=False, nan_policy="omit")
        lev_stat, lev_p = stats.levene(delayed, on_time, center="median")
        results["t_test_delivery_vs_review"] = {
            "method": "Welch independent two-sample t-test",
            "n_delayed": int(len(delayed)), "n_on_time": int(len(on_time)),
            "mean_review_delayed": float(delayed.mean()), "mean_review_on_time": float(on_time.mean()),
            "t_statistic": float(t_stat), "p_value": float(p_val),
            "levene_p_value": float(lev_p),
            "decision_at_0_05": "Evidence of a difference" if p_val < 0.05 else "Insufficient evidence of a difference",
            "note": "Welch's test does not assume equal variances. Orders without delivery dates or review scores are excluded. Association is not proof of causation."
        }
    else:
        results["t_test_delivery_vs_review"] = {"error": "Not enough observations in both delayed and on-time groups."}

    # 2) One-way ANOVA: order-category value; keep top 10 categories with >=30 observations.
    counts = category.groupby("category_name")["category_order_value"].count().sort_values(ascending=False)
    eligible = counts[counts >= 30].head(10).index.tolist()
    groups = [category.loc[category["category_name"] == name, "category_order_value"].dropna().astype(float).values for name in eligible]
    if len(groups) >= 2 and all(len(g) >= 2 for g in groups):
        f_stat, p_val = stats.f_oneway(*groups)
        lev_stat, lev_p = stats.levene(*groups, center="median")
        results["anova_category_order_value"] = {
            "method": "One-way ANOVA",
            "categories_tested": eligible,
            "sample_sizes": {name: int(len(g)) for name, g in zip(eligible, groups)},
            "mean_order_category_value": {name: float(np.mean(g)) for name, g in zip(eligible, groups)},
            "f_statistic": float(f_stat), "p_value": float(p_val), "levene_p_value": float(lev_p),
            "decision_at_0_05": "At least one category mean differs" if p_val < 0.05 else "Insufficient evidence of a category mean difference",
            "note": "Analysis is limited to the 10 most frequently observed categories with at least 30 order-category observations. Check the variance diagnostic; skewed monetary values can affect ANOVA assumptions."
        }
    else:
        results["anova_category_order_value"] = {"error": "Not enough eligible categories for ANOVA."}

    # 3) Chi-square: one dominant payment type per order vs order status.
    pay = payments.copy()
    pay["payment_value"] = pd.to_numeric(pay["payment_value"], errors="coerce").fillna(0)
    by_method = pay.groupby(["order_id", "payment_type"], as_index=False)["payment_value"].sum()
    dominant = by_method.sort_values(["order_id", "payment_value"], ascending=[True, False]).drop_duplicates("order_id")
    payment_order = orders[["order_id", "order_status"]].merge(dominant[["order_id", "payment_type"]], on="order_id", how="left")
    payment_order["payment_type"] = payment_order["payment_type"].fillna("no_payment_record")
    contingency = pd.crosstab(payment_order["payment_type"], payment_order["order_status"])
    if contingency.shape[0] >= 2 and contingency.shape[1] >= 2:
        chi2, p_val, dof, expected = stats.chi2_contingency(contingency)
        results["chi_square_payment_vs_status"] = {
            "method": "Chi-square test of independence",
            "payment_method_definition": "Payment type with the largest total payment_value for each order; orders with no payment record are labelled no_payment_record.",
            "contingency_table": contingency.to_dict(),
            "chi2_statistic": float(chi2), "degrees_of_freedom": int(dof), "p_value": float(p_val),
            "minimum_expected_cell_count": float(expected.min()),
            "decision_at_0_05": "Evidence of an association" if p_val < 0.05 else "Insufficient evidence of an association",
            "note": "Review expected cell counts; if many are below 5, combine sparse categories or use an appropriate alternative."
        }
    else:
        results["chi_square_payment_vs_status"] = {"error": "Contingency table does not contain enough categories."}

    out = REPORT_DIR / "statistical_results.json"
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(json.dumps(results, indent=2, default=str))
    print(f"\nSaved statistical results: {out}")
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["eda", "stats", "all"])
    action = parser.parse_args().action
    if action in ("eda", "all"):
        run_eda()
    if action in ("stats", "all"):
        run_statistics()
