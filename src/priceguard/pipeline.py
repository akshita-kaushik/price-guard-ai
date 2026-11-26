"""PriceGuard AI: full run.
1 ingest -> 2 standardise & enrich -> 3 data contract -> 4 plausibility rules -> 5 ML
-> 6 AI verification agent -> 7 evaluation vs ground truth -> 8 publish
   (Excel tables for Power Automate, CSVs for Power BI, SQLite for the API, dashboard data)
"""
import json, sqlite3, time
import pandas as pd
from openpyxl import load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo
from .config import DATA, MASTER, OUT, PA_OUT, PBI_OUT, DB
from . import engine
from .agent import PricingAgent
from .llm import mode

SEV = {"critical": 0, "serious": 1, "warning": 2}

def _excel_tables(path, names):
    """Format each sheet as a named Excel table, as required by Power Automate's Excel connector."""
    wb = load_workbook(path)
    for ws, name in zip(wb.worksheets, names):
        if ws.max_row < 2: ws.append(["" for _ in range(ws.max_column)])
        ref = f"A1:{ws.cell(1, ws.max_column).column_letter}{ws.max_row}"
        t = Table(displayName=name, ref=ref); t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
        for col in ws.columns: ws.column_dimensions[col[0].column_letter].width = min(60, max(len(str(c.value or "")) for c in col) + 2)
    wb.save(path)

def market_brief(g):
    """Fact-based summary per market (what the AI prompt in Power Automate rewrites, or used as-is)."""
    crit = (g.severity == "critical").sum(); top = g.rule_name.value_counts()
    s = f"{len(g)} open exception(s) for {g.market.iloc[0]}" + (f", {crit} critical" if crit else "") + \
        f". Main issue: {top.index[0].lower()} ({top.iloc[0]})."
    if (g.rule == "DQ-05").any(): s += " Some deals are booked in the wrong currency."
    if (g.rule == "PL-02").any(): s += " At least one price looks like a typing error (factor 10)."
    if (g.rule == "PL-04").any(): s += f" {g.loc[g.rule == 'PL-04', 'family'].mode()[0]} discounts are rising without an approved campaign."
    return s + " Please confirm or correct before the data is loaded."

def run(verbose=True):
    T0 = time.time(); log = []
    def step(n, m, rows=None):
        log.append({"step": n, "msg": m, "rows": rows, "t_sec": round(time.time() - T0, 2)})
        if verbose: print(f"[{n:<13}] {m}")
    for p in (OUT, PA_OUT, PBI_OUT): p.mkdir(parents=True, exist_ok=True)

    raw = engine.ingest(); step("1 ingest", f"{len(engine.SOURCES)} regional files, {len(raw):,} deals", len(raw))
    df = engine.standardise_enrich(raw); step("2 standardise", "one schema, FX to EUR, discount computed", len(df))
    dq = engine.contract(df); step("3 contract", f"Pandera data contract: {len(dq)} violations", len(dq))
    pl, df, mm = engine.plausibility(df, dq.keys()); step("4 plausibility", f"policy, corridor and trend rules: {len(pl)} flags", len(pl))
    ml = engine.ml_second_opinion(df, set(dq) | set(pl)); step("5 ml", f"Isolation Forest: {len(ml)} extra for review", len(ml))

    flags = {**ml, **pl, **dq}  # data-contract rule wins, then plausibility, then ML
    ex = pd.DataFrame([{"idx": i, "rule": r} for i, r in flags.items()]).join(df, on="idx")
    ex["rule_name"] = ex.rule.map(lambda r: engine.RULES[r][0]); ex["category"] = ex.rule.map(lambda r: engine.RULES[r][1])
    ex["severity"] = ex.rule.map(lambda r: engine.RULES[r][2])

    camps = pd.read_csv(MASTER / "approved_campaigns.csv")
    agent = PricingAgent(df, camps)
    judge = ex.rule.str.startswith(("PL", "ML"))
    res = [agent.verify(r) for r in ex[judge].to_dict("records")]
    ex.loc[judge, "verdict"] = [r["verdict"] for r in res]; ex.loc[judge, "confidence"] = [r["confidence"] for r in res]
    ex.loc[judge, "reason"] = [r["reason"] for r in res]; ex.loc[judge, "verdict_source"] = [r["source"] for r in res]
    ex.loc[judge, "status"] = [r["status"] for r in res]
    ex.loc[~judge, ["verdict", "confidence", "reason", "verdict_source", "status"]] = \
        ["rule_violation", 1.0, "Breaks the data contract; no judgement needed.", "rule", "open"]
    vc = ex.loc[judge, "verdict"].value_counts().to_dict()
    step("6 ai agent", f"{judge.sum()} pricing flags verified ({mode()}): " + ", ".join(f"{k} {v}" for k, v in vc.items()), int(judge.sum()))

    gt = pd.read_csv(DATA / "ground_truth.csv"); err = set(gt.txn_id)
    legit = set(pd.read_csv(DATA / "legit_campaign_deals.csv").txn_id)
    def prf(ids):
        tp = len(ids & err); return {"flagged": len(ids), "true_errors": tp, "false_alarms": len(ids) - tp,
                                     "precision": round(tp / len(ids), 3) if ids else 0, "recall": round(tp / len(err), 3)}
    before, after = prf(set(ex.txn_id)), prf(set(ex.loc[ex.status == "open", "txn_id"]))
    cut = 1 - after["false_alarms"] / before["false_alarms"] if before["false_alarms"] else 0
    camp_flagged = ex[ex.txn_id.isin(legit)]
    wrongly_closed = int(ex[(ex.status == "auto_closed") & ex.txn_id.isin(err)].shape[0])
    by_type = gt.assign(caught=gt.txn_id.isin(set(ex.loc[ex.status == "open", "txn_id"]))).groupby("anomaly").caught.agg(["sum", "count"]).reset_index()
    by_type.columns = ["error_type", "caught", "planted"]; by_type["recall"] = (by_type.caught / by_type.planted).round(3)
    step("7 evaluate", f"false alarms {before['false_alarms']} -> {after['false_alarms']} (-{cut:.0%}), precision "
                       f"{before['precision']:.1%} -> {after['precision']:.1%}, recall {after['recall']:.1%}, real errors wrongly closed: {wrongly_closed}")

    ex = ex.sort_values(["status", "severity"], key=lambda s: s.map({"open": 0, "auto_closed": 1, **SEV}))
    ex["exception_id"] = [f"EX{i:05d}" for i in range(1, len(ex) + 1)]
    ex["date"] = ex.date.dt.strftime("%Y-%m-%d")
    cols = ["exception_id", "txn_id", "market", "region", "owner", "sku", "family", "month", "date", "qty", "net_eur", "ref_price",
            "discount", "max_discount", "rule", "rule_name", "category", "severity", "verdict", "confidence", "reason", "verdict_source", "status", "source"]
    ex = ex[cols].round({"net_eur": 2, "ref_price": 2, "discount": 4, "confidence": 2})
    open_ex = ex[ex.status == "open"]
    ms = open_ex.groupby(["market", "region", "owner"]).agg(open_exceptions=("exception_id", "size"),
                                                            critical=("severity", lambda s: int((s == "critical").sum()))).reset_index()
    ms["ai_summary"] = ms.market.map({m: market_brief(g) for m, g in open_ex.groupby("market")})
    closed = ex[ex.status == "auto_closed"].groupby("market").size()
    ms["auto_closed_by_agent"] = ms.market.map(closed).fillna(0).astype(int)
    ms["approval_status"] = "Pending"
    ms = ms.sort_values(["critical", "open_exceptions"], ascending=False)

    # ---- publish ----
    run_id = pd.Timestamp.now().strftime("%Y%m%d-%H%M")
    pa_file = PA_OUT / "PriceGuard_Run.xlsx"
    with pd.ExcelWriter(pa_file) as w:
        ms.to_excel(w, sheet_name="MarketSummary", index=False)
        open_ex.to_excel(w, sheet_name="OpenExceptions", index=False)
        pd.DataFrame([{"run_id": run_id, "deals": len(raw), "open": len(open_ex), "auto_closed": int((ex.status == "auto_closed").sum()),
                       "critical": int((open_ex.severity == "critical").sum()), "markets_affected": int(ms.shape[0]), "llm_mode": mode()}]
                     ).to_excel(w, sheet_name="RunInfo", index=False)
    _excel_tables(pa_file, ["tblMarketSummary", "tblOpenExceptions", "tblRunInfo"])
    ex.to_csv(PBI_OUT / "fact_exceptions.csv", index=False)
    df.assign(date=df.date.dt.strftime("%Y-%m-%d"))[["txn_id", "market", "region", "sku", "family", "date", "month", "qty", "net_eur",
       "list_price_eur", "discount", "ratio", "source"]].to_csv(PBI_OUT / "fact_deals.csv", index=False)
    pd.read_csv(MASTER / "markets.csv").to_csv(PBI_OUT / "dim_market.csv", index=False)
    pd.read_csv(MASTER / "price_list.csv").to_csv(PBI_OUT / "dim_product.csv", index=False)
    camps.to_csv(PBI_OUT / "dim_campaign.csv", index=False)
    by_type.to_csv(PBI_OUT / "detection_quality.csv", index=False)
    with sqlite3.connect(DB) as con:
        ex.to_sql("exceptions", con, if_exists="replace", index=False)
        ms.to_sql("market_summary", con, if_exists="replace", index=False)
        con.execute("CREATE TABLE IF NOT EXISTS decisions (market TEXT, decision TEXT, comment TEXT, user TEXT, at TEXT)")
    summary = {"run_id": run_id, "llm_mode": mode(), "runtime_sec": round(time.time() - T0, 1), "deals": len(raw),
               "markets": int(df.market.nunique()), "flags_total": len(ex), "open": len(open_ex),
               "auto_closed": int((ex.status == "auto_closed").sum()), "critical_open": int((open_ex.severity == "critical").sum()),
               "before_agent": before, "after_agent": after, "false_alarm_reduction": round(cut, 3),
               "campaign_deals_flagged": int(len(camp_flagged)), "campaign_deals_auto_closed": int((camp_flagged.status == "auto_closed").sum()),
               "real_errors_wrongly_closed": wrongly_closed, "log": log}
    json.dump(summary, open(OUT / "run_summary.json", "w"), indent=2, default=str)
    step("8 publish", "Power Automate workbook, Power BI CSVs, SQLite and summary written")
    if verbose: print(by_type.to_string(index=False))
    return summary

if __name__ == "__main__":
    run()
