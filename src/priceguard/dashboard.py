"""Builds output/dashboard.html (self-contained) from the latest run."""
import json, sqlite3
import pandas as pd
from .config import OUT, PBI_OUT, DB, MASTER, ROOT

def build():
    s = json.load(open(OUT / "run_summary.json"))
    deals = pd.read_csv(PBI_OUT / "fact_deals.csv")
    with sqlite3.connect(DB) as con:
        ex = pd.read_sql("SELECT * FROM exceptions", con); ms = pd.read_sql("SELECT * FROM market_summary", con)
    mk = pd.read_csv(MASTER / "markets.csv").set_index("market")
    story = {}
    for m in ("Brazil", "Mexico"):
        d = deals[(deals.market == m) & (deals.family == "IOLs")].groupby("month").discount.median()
        story[m] = {"policy": float(mk.loc[m, "max_discount"]), "pts": [[k, round(float(v), 4)] for k, v in d.items()]}
    camps = pd.read_csv(MASTER / "approved_campaigns.csv").to_dict("records")
    q = pd.read_csv(PBI_OUT / "detection_quality.csv").to_dict("records")
    ex_open = ex[ex.status == "open"].head(40)[["exception_id", "market", "sku", "month", "rule_name", "severity", "reason"]]
    examples = [ex[ex.verdict == v].iloc[0][["verdict", "market", "rule_name", "month", "reason", "confidence"]].to_dict()
                for v in ("explained_by_campaign", "likely_error", "needs_review") if (ex.verdict == v).any()]
    data = {"s": {k: v for k, v in s.items() if k != "log"}, "log": s["log"], "story": story, "camps": camps, "quality": q,
            "queue": ex_open.to_dict("records"), "examples": examples,
            "briefs": ms.head(6)[["market", "open_exceptions", "critical", "auto_closed_by_agent", "ai_summary"]].to_dict("records")}
    html = (ROOT / "src" / "priceguard" / "dashboard_template.html").read_text()
    (OUT / "dashboard.html").write_text(html.replace("__DATA__", json.dumps(data, default=str).replace("</", "<\\/")))
    return OUT / "dashboard.html"

if __name__ == "__main__":
    print("written", build())
