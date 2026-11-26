"""Steps 1-5: ingest 6 regional formats, standardise, enrich, data contract (Pandera),
plausibility rules (static + dynamic corridor, trend) and an Isolation Forest second opinion."""
import numpy as np, pandas as pd
import pandera.pandas as pa
from sklearn.ensemble import IsolationForest
from .config import RAW, MASTER

SOURCES = {  # one row per regional export: what Power Query's SourceConfig table holds
 "DACH_Export.csv": dict(kind="csv", sep=";", dec=",", date="%d.%m.%Y",
     map={"Beleg-Nr": "txn_id", "Land": "market", "Material": "sku", "Datum": "date", "Menge": "qty", "Nettopreis": "net_local", "Währung": "ccy"}),
 "WestEU_sales.xlsx": dict(kind="xlsx", date="%Y-%m-%d",
     map={"Invoice": "txn_id", "Country": "market", "SKU": "sku", "Invoice Date": "date", "Qty": "qty", "Net Price": "net_local", "Currency": "ccy"}),
 "NordicCEE_extract.csv": dict(kind="csv", sep=",", dec=".", date="%Y%m%d",
     map={"DOC_ID": "txn_id", "COUNTRY": "market", "ITEM": "sku", "DATE": "date", "QTY": "qty", "NET_PRICE": "net_local", "CURR": "ccy"}),
 "Americas_orders.xlsx": dict(kind="xlsx", date="%m/%d/%Y",
     map={"Order ID": "txn_id", "Market": "market", "Product Code": "sku", "Order Date": "date", "Units": "qty", "Unit Net Price": "net_local", "Currency": "ccy"}),
 "APAC_transactions.xlsx": dict(kind="xlsx", date=None,
     map={"id": "txn_id", "market": "market", "sku": "sku", "date": "date", "qty": "qty", "price_local": "net_local", "ccy": "ccy"}),
 "MEA_report.csv": dict(kind="csv", sep=",", dec=".", date="%d/%m/%Y",
     map={"Ref": "txn_id", "Country ": "market", "Item": "sku", "Date": "date", "Quantity": "qty", "Price": "net_local", "CCY": "ccy"}),
}
ALIASES = {"United States": "USA", "Usa": "USA", "Uk": "UK", "Uae": "UAE"}

RULES = {  # rule: (name, category, severity)
 "DQ-01": ("Missing price", "Data quality", "serious"),
 "DQ-02": ("Negative or zero quantity", "Data quality", "serious"),
 "DQ-03": ("Duplicate transaction", "Data quality", "warning"),
 "DQ-04": ("Unknown market or product", "Data quality", "serious"),
 "DQ-05": ("Currency does not match market", "Data quality", "critical"),
 "PL-01": ("Discount above policy", "Pricing policy", "serious"),
 "PL-02": ("Price far outside corridor (likely typo)", "Input error", "critical"),
 "PL-03": ("Price outside dynamic corridor", "Pricing", "warning"),
 "PL-04": ("Discount creep (trend)", "Pricing trend", "serious"),
 "ML-01": ("Unusual pattern (Isolation Forest)", "Review", "warning"),
}

def ingest():
    frames = []
    for fn, c in SOURCES.items():
        p = RAW / fn
        d = pd.read_csv(p, sep=c["sep"], dtype=str) if c["kind"] == "csv" else pd.read_excel(p, dtype=str)
        d = d.rename(columns=c["map"])[list(c["map"].values())]
        if c.get("dec") == ",":
            d["net_local"] = d["net_local"].str.replace(",", ".", regex=False)
        d["date"] = pd.to_datetime(d["date"], format=c["date"], errors="coerce") if c["date"] else pd.to_datetime(d["date"], errors="coerce")
        d["source"] = fn
        frames.append(d)
    return pd.concat(frames, ignore_index=True)

def standardise_enrich(raw):
    df = raw.copy()
    df["market"] = df["market"].str.strip().str.title().replace(ALIASES)
    df["sku"] = df["sku"].str.strip().str.upper(); df["ccy"] = df["ccy"].str.strip().str.upper()
    df["qty"] = pd.to_numeric(df["qty"], errors="coerce"); df["net_local"] = pd.to_numeric(df["net_local"], errors="coerce")
    mk = pd.read_csv(MASTER / "markets.csv"); pl = pd.read_csv(MASTER / "price_list.csv"); fx = pd.read_csv(MASTER / "fx_rates.csv")
    df = df.merge(mk, on="market", how="left").merge(pl, on="sku", how="left") \
           .merge(fx.rename(columns={"currency": "ccy"}), on="ccy", how="left")
    df["net_eur"] = df["net_local"] * df["eur_per_unit"]
    df["discount"] = 1 - df["net_eur"] / df["list_price_eur"]
    df["month"] = df["date"].dt.to_period("M").astype(str)
    return df

CONTRACT = pa.DataFrameSchema({   # declarative data contract; lazy validation collects every failure
    "net_local": pa.Column(float, pa.Check.gt(0), nullable=False),
    "qty":       pa.Column(float, pa.Check.gt(0)),
    "txn_id":    pa.Column(str, pa.Check(lambda s: ~s.duplicated(keep="first"), name="unique")),
    "region":    pa.Column(str, nullable=False),
    "ccy":       pa.Column(str),
}, coerce=True)
COL_RULE = {"net_local": "DQ-01", "qty": "DQ-02", "txn_id": "DQ-03", "region": "DQ-04", "ccy": "DQ-05"}

def contract(df):
    hits = {}
    try:
        CONTRACT.validate(df[["net_local", "qty", "txn_id", "region", "ccy"]], lazy=True)
    except pa.errors.SchemaErrors as e:
        for _, f in e.failure_cases.dropna(subset=["index"]).iterrows():
            hits.setdefault(int(f["index"]), COL_RULE.get(str(f["column"]), "DQ-04"))
    mism = df.ccy.notna() & df.currency.notna() & (df.ccy != df.currency)          # cross-column rule
    for i in df.index[mism]: hits.setdefault(i, "DQ-05")
    return hits

def plausibility(df, invalid):
    ok = ~df.index.isin(list(invalid)) & df.net_eur.notna()
    ref = df[ok].groupby(["market", "sku"])["net_eur"].median().rename("ref_price")
    df = df.join(ref, on=["market", "sku"]); df["ratio"] = df.net_eur / df.ref_price
    hits = {}
    pol = ok & (df.discount > df.max_discount + 0.01)
    far = ok & ((df.ratio > 4) | (df.ratio < 0.25))
    dyn = ok & ((df.ratio > 1.35) | (df.ratio < 0.65))
    for i in df.index[far]: hits[i] = "PL-02"
    for i in df.index[pol]: hits.setdefault(i, "PL-01")
    for i in df.index[dyn]: hits.setdefault(i, "PL-03")
    mm = df[ok].groupby(["market", "family", "month"])["discount"].median().reset_index()
    mm["baseline"] = mm.groupby(["market", "family"])["discount"].transform(lambda s: s.shift(1).rolling(6, min_periods=3).median())
    mm["creep"] = (mm.discount - mm.baseline) > 0.06
    keys = set(map(tuple, mm.loc[mm.creep, ["market", "family", "month"]].values))
    cm = ok & pd.Series([k in keys for k in zip(df.market, df.family, df.month)], index=df.index)
    for i in df.index[cm]: hits.setdefault(i, "PL-04")
    return hits, df, mm

def ml_second_opinion(df, already):
    ok = df.ratio.notna() & (df.qty > 0)
    X = pd.DataFrame({"lr": np.log(df.loc[ok, "ratio"]), "disc": df.loc[ok, "discount"], "lq": np.log1p(df.loc[ok, "qty"])})
    iso = IsolationForest(n_estimators=200, contamination=0.004, random_state=0).fit(X)
    out = X.index[iso.predict(X) == -1]
    return {i: "ML-01" for i in out if i not in already}
