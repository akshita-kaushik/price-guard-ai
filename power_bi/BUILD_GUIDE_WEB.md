# Power BI on a Mac (browser)

**Power BI Desktop runs only on Windows.** On a Mac, use the Power BI service in the browser: **https://app.powerbi.com**
(sign in with your FAU / work account).

## Option A: browser only (about 30–45 min)
1. Run `python run_all.py`, then open `output/power_bi/`.
2. Combine the CSVs into one Excel file with one sheet each (`fact_exceptions`, `fact_deals`, `dim_market`, `dim_product`,
   `dim_campaign`, `detection_quality`). Or simply upload `fact_exceptions.csv` on its own for a quick demo.
3. In app.powerbi.com: **My workspace → New → Upload a file** (or **New item → Semantic model → Excel/CSV**).
4. Click **Create report** on the semantic model, and build these visuals in the browser editor:
   - **Cards:** Count of `exception_id`; `status` = open; `status` = auto_closed
   - **Clustered bar:** count by `verdict`
   - **Stacked column:** count by `month`, legend `category`
   - **Table:** market, rule_name, severity, verdict, reason, with **slicers** for region, severity, status
   - **Map or bar chart:** open exceptions by `market`
5. Save. This report can then be refreshed from Power Automate with **Refresh a dataset**.

## Option B: Windows (full Power BI Desktop)
A university PC, or Windows in Parallels. Load the CSVs through Power Query (the scripts in `/power_query`),
build a star schema (fact_exceptions and fact_deals → dim_market, dim_product, dim_campaign), and add the measures in `measures.dax`.

If neither works before the interview, show `output/dashboard.html`. It contains the same story.
