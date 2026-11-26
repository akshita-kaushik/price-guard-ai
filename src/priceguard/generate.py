"""PriceGuard - synthetic data generator.
Creates 12 months of transaction-level pricing data for 52 markets, exported by
6 regional teams in 6 DIFFERENT formats (as in real life), plus master data.
Known anomalies are injected and recorded in ground_truth.csv so the detection
engine can be evaluated honestly (precision / recall).
All data is synthetic. No real company data."""
import numpy as np, pandas as pd, os, json
rng = np.random.default_rng(7)
import pathlib; os.chdir(pathlib.Path(__file__).resolve().parents[2])  # always write into the repo
OUT = "data/raw"; os.makedirs(OUT, exist_ok=True); os.makedirs("data/master", exist_ok=True)

REGIONS = {
 "DACH": (["Germany", "Austria", "Switzerland"], "EUR"),
 "WestEU": (["France", "Italy", "Spain", "Portugal", "UK", "Ireland", "Netherlands", "Belgium"], "EUR"),
 "NordicCEE": (["Sweden", "Norway", "Denmark", "Finland", "Poland", "Czechia", "Hungary", "Romania", "Greece"], "EUR"),
 "Americas": (["USA", "Canada", "Mexico", "Brazil", "Argentina", "Chile", "Colombia", "Peru"], "USD"),
 "APAC": (["China", "Japan", "India", "South Korea", "Australia", "New Zealand", "Singapore", "Thailand",
           "Vietnam", "Indonesia", "Malaysia", "Philippines", "Taiwan"], "LOCAL"),
 "MEA": (["UAE", "Saudi Arabia", "Turkey", "Israel", "Egypt", "South Africa", "Morocco", "Kenya", "Qatar", "Kuwait", "Nigeria"], "USD"),
}
LOCAL_CCY = {"China": "CNY", "Japan": "JPY", "India": "INR", "South Korea": "KRW", "Australia": "AUD",
             "New Zealand": "NZD", "Singapore": "SGD", "Thailand": "THB", "Vietnam": "VND", "Indonesia": "IDR",
             "Malaysia": "MYR", "Philippines": "PHP", "Taiwan": "TWD", "UK": "GBP", "Sweden": "SEK",
             "Norway": "NOK", "Denmark": "DKK", "Switzerland": "CHF", "Poland": "PLN", "Czechia": "CZK", "Hungary": "HUF", "Romania": "RON"}
FX = {"EUR": 1, "USD": 0.92, "GBP": 1.17, "CHF": 1.05, "SEK": 0.087, "NOK": 0.086, "DKK": 0.134, "PLN": 0.23,
      "CZK": 0.04, "HUF": 0.0025, "RON": 0.2, "CNY": 0.127, "JPY": 0.0061, "INR": 0.011, "KRW": 0.00068,
      "AUD": 0.6, "NZD": 0.55, "SGD": 0.69, "THB": 0.026, "VND": 0.000036, "IDR": 0.000057, "MYR": 0.2,
      "PHP": 0.016, "TWD": 0.029}
PRODUCTS = {  # sku: (name, family, list price EUR)
 "SM-800": ("Surgical Microscope 800", "Surgical Microscopes", 185000),
 "SM-400": ("Surgical Microscope 400", "Surgical Microscopes", 98000),
 "OCT-5": ("OCT Imaging System 5", "Diagnostic Devices", 72000),
 "FUN-3": ("Fundus Camera 3", "Diagnostic Devices", 31000),
 "PER-2": ("Perimeter 2", "Diagnostic Devices", 24000),
 "IOL-A": ("Monofocal IOL", "IOLs", 180),
 "IOL-T": ("Toric IOL", "IOLs", 420),
 "IOL-M": ("Multifocal IOL", "IOLs", 690),
 "LAS-V": ("Refractive Laser V", "Refractive Lasers", 410000),
 "LAS-K": ("Laser Consumables Kit", "Refractive Lasers", 950),
}
TIER = {"A": 0.25, "B": 0.30, "C": 0.35}  # max allowed discount per market tier (policy)
months = pd.period_range("2025-11", "2026-10", freq="M")

master, rows = [], []
for region, (mkts, ccy_rule) in REGIONS.items():
    for m in mkts:
        tier = rng.choice(["A", "B", "C"], p=[.35, .4, .25])
        ccy = LOCAL_CCY.get(m, "EUR") if ccy_rule in ("LOCAL", "EUR") else "USD"
        if region == "WestEU" and m == "UK": ccy = "GBP"
        master.append({"market": m, "region": region, "tier": tier, "currency": ccy,
                       "max_discount": TIER[tier], "owner": f"owner.{m.lower().replace(' ', '')}@example.com"})
        base_disc = rng.uniform(0.06, TIER[tier] - 0.07)
        size = rng.uniform(0.4, 2.5)
        for p in months:
            for sku, (_, fam, lp) in PRODUCTS.items():
                n = rng.poisson(size * (6 if lp < 2000 else 1.2))
                for _ in range(n):
                    disc = float(np.clip(rng.normal(base_disc, 0.03), 0, TIER[tier] - 0.005))
                    day = int(rng.integers(1, 28))
                    qty = int(rng.integers(20, 300)) if lp < 2000 else 1
                    rows.append([m, region, sku, fam, p.to_timestamp() + pd.Timedelta(days=day - 1),
                                 qty, lp, disc, ccy])

df = pd.DataFrame(rows, columns=["market", "region", "sku", "family", "date", "qty", "list_eur", "disc", "ccy"])
df["net_eur"] = df.list_eur * (1 - df.disc)
df["net_local"] = df.net_eur / df.ccy.map(FX)
df["txn_id"] = [f"T{100000+i}" for i in range(len(df))]
df["anomaly"] = ""


# ---- approved marketing campaigns (LEGIT reasons for unusually high discounts) ----
# These are the marketing side of the Zeiss story: campaigns/tenders approved by marketing & pricing.
# Rules will flag these deals (discount above policy, creep). A good system must recognise them as
# explained, not as errors. They are NOT in ground_truth.csv.
CAMPAIGNS = [
 ("CMP-01", "Mexico", "IOLs", "2026-08", "2026-10", 0.12, "Back-to-clinic IOL campaign (rising discount)", "Online + distributor"),
 ("CMP-02", "Germany", "Diagnostic Devices", "2026-03", "2026-04", 0.08, "Trade-fair launch offer", "Congress"),
 ("CMP-03", "Japan", "Surgical Microscopes", "2026-06", "2026-06", 0.07, "University hospital tender", "Tender"),
 ("CMP-04", "India", "IOLs", "2025-12", "2026-01", 0.08, "Year-end volume programme", "Distributor"),
 ("CMP-05", "Australia", "Refractive Lasers", "2026-09", "2026-09", 0.06, "Clinic-chain bundle deal", "Key account"),
]
pol = {r["market"]: r["max_discount"] for r in master}
df["campaign"] = ""
camp_rows = []
for cid, mkt, fam, m0, m1, extra, name, ch in CAMPAIGNS:
    approved = round(pol[mkt] + extra, 3)
    camp_rows.append({"campaign_id": cid, "market": mkt, "family": fam, "start_month": m0, "end_month": m1,
                      "approved_max_discount": approved, "campaign_name": name, "channel": ch, "status": "approved"})
    mper = df.date.dt.to_period("M").astype(str)
    cell = (df.market == mkt) & (df.family == fam) & (mper >= m0) & (mper <= m1)
    take = cell & (rng.random(len(df)) < 0.75)
    if cid == "CMP-01":   # discount rises month by month, but stays inside the approved maximum
        step = (pd.PeriodIndex(mper[take], freq="M") - pd.Period(m0, "M")).map(lambda x: x.n).values
        newd = pol[mkt] - 0.04 + 0.055 * (step + 1)
    else:
        newd = pol[mkt] + rng.uniform(0.015, extra - 0.01, take.sum())
    newd = np.minimum(newd, approved - 0.005)
    df.loc[take, "net_local"] = df.loc[take, "list_eur"] * (1 - newd) / df.loc[take, "ccy"].map(FX)
    df.loc[take, "campaign"] = cid

# ---- inject known anomalies (ground truth) ----
def pick(n, mask=None):
    base_ok = df.campaign == ""                      # never plant errors inside campaign deals
    pool = df.index[base_ok] if mask is None else df.index[mask & base_ok]
    return rng.choice(pool, n, replace=False)
ix = pick(35); df.loc[ix, "net_local"] *= rng.choice([10, 0.1], 35); df.loc[ix, "anomaly"] = "fat_finger_price"
ix = pick(60, df.anomaly == ""); mx = df.loc[ix, "market"].map({r["market"]: r["max_discount"] for r in master})
newd = mx + rng.uniform(0.05, 0.2, 60); df.loc[ix, "net_local"] = df.loc[ix, "list_eur"] * (1 - newd) / df.loc[ix, "ccy"].map(FX)
df.loc[ix, "anomaly"] = "discount_above_policy"
nonEUR = (df.ccy.isin(["JPY", "KRW", "INR", "IDR", "VND", "HUF"])) & (df.anomaly == "")
ix = pick(25, nonEUR); df.loc[ix, "ccy"] = "EUR"; df.loc[ix, "anomaly"] = "currency_mislabel"
ix = pick(30, df.anomaly == ""); df.loc[ix, "qty"] = -df.loc[ix, "qty"]; df.loc[ix, "anomaly"] = "negative_quantity"
dups = df.loc[pick(80, df.anomaly == "")].copy(); dups["anomaly"] = "duplicate"
# discount creep: Brazil IOLs drift last 4 months (a TREND, not single outliers)
creep = (df.market == "Brazil") & (df.family == "IOLs") & (df.date >= "2026-07-01") & (df.anomaly == "")
step = ((df.loc[creep, "date"].dt.month - 6) * 0.045).values
df.loc[creep, "net_local"] *= (1 - step); df.loc[creep, "anomaly"] = "discount_creep"
df = pd.concat([df, dups], ignore_index=True)
df.loc[df.index[-80:], "txn_id"] = dups.txn_id.values  # same id twice = duplicate
miss = pick(20, df.anomaly == ""); df.loc[miss, "net_local"] = np.nan; df.loc[miss, "anomaly"] = "missing_price"

df[df.anomaly != ""][["txn_id", "anomaly"]].drop_duplicates().to_csv("data/ground_truth.csv", index=False)

# ---- export in 6 regional formats (the real-world mess) ----
def exp(region, cols, rename, datefmt, fn, kind, extra=None):
    d = df[df.region == region].sample(frac=1, random_state=1).copy()
    d["date"] = d["date"].dt.strftime(datefmt) if datefmt else d["date"]
    d["net_local"] = d["net_local"].round(2)
    d = d[cols].rename(columns=rename)
    if extra: d = extra(d)
    path = f"{OUT}/{fn}"
    d.to_csv(path, index=False, sep=";" if kind == "csv_semicolon" else ",", decimal="," if kind == "csv_semicolon" else ".") \
        if kind.startswith("csv") else d.to_excel(path, index=False)
base = ["txn_id", "market", "sku", "date", "qty", "net_local", "ccy"]
exp("DACH", base, {"txn_id": "Beleg-Nr", "market": "Land", "sku": "Material", "date": "Datum", "qty": "Menge",
                   "net_local": "Nettopreis", "ccy": "Währung"}, "%d.%m.%Y", "DACH_Export.csv", "csv_semicolon")
exp("WestEU", base, {"market": "Country", "date": "Invoice Date", "net_local": "Net Price", "ccy": "Currency",
                     "qty": "Qty", "sku": "SKU", "txn_id": "Invoice"}, "%Y-%m-%d", "WestEU_sales.xlsx", "xlsx")
exp("NordicCEE", base, {"market": "COUNTRY", "date": "DATE", "net_local": "NET_PRICE", "ccy": "CURR", "qty": "QTY",
                        "sku": "ITEM", "txn_id": "DOC_ID"}, "%Y%m%d", "NordicCEE_extract.csv", "csv")
exp("Americas", base, {"market": "Market", "date": "Order Date", "net_local": "Unit Net Price", "ccy": "Currency",
                       "qty": "Units", "sku": "Product Code", "txn_id": "Order ID"}, "%m/%d/%Y", "Americas_orders.xlsx", "xlsx",
    extra=lambda d: d.assign(Market=d["Market"].replace({"USA": "United States"})))
exp("APAC", base, {"market": "market", "date": "date", "net_local": "price_local", "ccy": "ccy", "qty": "qty",
                   "sku": "sku", "txn_id": "id"}, None, "APAC_transactions.xlsx", "xlsx",
    extra=lambda d: d.assign(market=d["market"].str.upper()))
exp("MEA", base, {"market": "Country ", "date": "Date", "net_local": "Price", "ccy": "CCY", "qty": "Quantity",
                  "sku": "Item", "txn_id": "Ref"}, "%d/%m/%Y", "MEA_report.csv", "csv",
    extra=lambda d: d.assign(**{"Country ": " " + d["Country "] + " "}))

pd.DataFrame(master).to_csv("data/master/markets.csv", index=False)
pd.DataFrame(camp_rows).to_csv("data/master/approved_campaigns.csv", index=False)
df[df.campaign != ""][["txn_id", "campaign"]].drop_duplicates().to_csv("data/legit_campaign_deals.csv", index=False)
pd.DataFrame([{"sku": k, "name": v[0], "family": v[1], "list_price_eur": v[2]} for k, v in PRODUCTS.items()]) \
  .to_csv("data/master/price_list.csv", index=False)
pd.DataFrame([{"currency": k, "eur_per_unit": v} for k, v in FX.items()]).to_csv("data/master/fx_rates.csv", index=False)
print(f"{len(df):,} rows across {len(master)} markets in 6 regional formats; "
      f"{(df.anomaly!='').sum()} injected anomalies")
