r"""AI verification agent (LangGraph) for pricing exceptions.

Rules are strict on purpose, so they also flag deals that are fine: deals inside an APPROVED marketing
campaign or tender. Before anything goes to the approver, the agent checks each pricing exception like
an analyst would:
  * is there an approved campaign for this market / product family / month, and is the discount within it?
  * is the price isolated (other deals of the same product and month are normal -> likely a typo)?
  * is the whole region moving the same way (a market trend, not one market's problem)?

Graph:  gather_context -> assess (LLM) -> guardrail --ok--> route
                                              \--fail--> fallback (deterministic analyst logic) -> route
"""
import re
from typing import TypedDict
import pandas as pd
from langgraph.graph import StateGraph, END
from .llm import call_llm, mode

VERDICTS = {"likely_error", "explained_by_campaign", "explained_market_trend", "needs_review"}

SYSTEM_PROMPT = """You review pricing exceptions for a pricing-operations team.
You get ONE exception plus verified context computed by the pipeline. Decide whether it is a real problem
or explained by an approved campaign or a region-wide trend. Use ONLY numbers from the context.
Answer JSON: {"verdict": one of ["likely_error","explained_by_campaign","explained_market_trend","needs_review"],
"confidence": 0-1, "reason": max 40 words citing the context numbers you used}"""

class State(TypedDict, total=False):
    exc: dict; context: dict; verdict: dict; source: str; ok: bool; route: dict

class PricingAgent:
    def __init__(self, df: pd.DataFrame, campaigns: pd.DataFrame):
        self.df = df; self.camp = campaigns
        valid = df[df.ratio.notna()]
        self.cell = valid.groupby(["market", "sku", "month"]).ratio.median()          # other deals, same product & month
        self.valid = valid
        self.graph = self._build()

    def gather_context(self, s: State) -> State:
        e = s["exc"]
        c = self.camp[(self.camp.market == e["market"]) & (self.camp.family == e["family"]) &
                      (self.camp.start_month <= e["month"]) & (self.camp.end_month >= e["month"])]
        camp = c.iloc[0].to_dict() if len(c) else None
        others = self.cell.get((e["market"], e["sku"], e["month"]))
        reg_change = self._region_change(e)
        ctx = {"rule": e["rule"], "rule_name": e["rule_name"], "market": e["market"], "region": e["region"], "family": e["family"],
               "sku": e["sku"], "month": e["month"],
               "discount_pct": round(100 * e["discount"], 1), "policy_max_pct": round(100 * e["max_discount"], 1),
               "price_vs_reference_pct": round(100 * e["ratio"], 1),
               "same_product_month_median_vs_reference_pct": None if others is None else round(100 * others, 1),
               "approved_campaign": None if camp is None else {"id": camp["campaign_id"], "name": camp["campaign_name"],
                                                              "approved_max_discount_pct": round(100 * camp["approved_max_discount"], 1)},
               "region_discount_change_pp": reg_change}
        return {"context": ctx}

    def _region_change(self, e):
        """Discount change of the SAME product family in OTHER markets of the region (excluding markets with
        an approved campaign then), vs their 6-month baseline. Only then is it a genuine regional trend."""
        camp_mkts = set(self.camp[(self.camp.family == e["family"]) & (self.camp.start_month <= e["month"]) &
                                  (self.camp.end_month >= e["month"])].market)
        v = self.valid[(self.valid.region == e["region"]) & (self.valid.family == e["family"]) &
                       (self.valid.market != e["market"]) & ~self.valid.market.isin(camp_mkts)]
        if v.empty: return None
        m = v.groupby("month").discount.median().sort_index()
        prev = m[m.index < e["month"]].tail(6)
        if e["month"] not in m.index or len(prev) < 3: return None
        return round(100 * (m[e["month"]] - prev.median()), 1)

    def assess(self, s: State) -> State:
        try:
            return {"verdict": call_llm(s["context"], SYSTEM_PROMPT), "source": "llm"}
        except Exception:
            return {"verdict": {}, "source": "llm-unavailable"}

    def guardrail(self, s: State) -> State:
        v = s.get("verdict") or {}
        ok = v.get("verdict") in VERDICTS and isinstance(v.get("reason"), str)
        if ok:
            txt = str(s["context"])
            ok = all(n.lstrip("-") in txt for n in re.findall(r"-?\d+(?:\.\d+)?", v["reason"]))
        return {"ok": ok}

    def fallback(self, s: State) -> State:
        c = s["context"]; camp = c["approved_campaign"]
        if camp and c["discount_pct"] <= camp["approved_max_discount_pct"] + 1:
            v = ("explained_by_campaign", 0.9, f"Discount {c['discount_pct']}% is within campaign {camp['id']} ({camp['name']}), approved up to {camp['approved_max_discount_pct']}%.")
        elif c["rule"] in ("PL-02", "PL-03") and c["same_product_month_median_vs_reference_pct"] is not None and \
                85 <= c["same_product_month_median_vs_reference_pct"] <= 115:
            v = ("likely_error", 0.85, f"Price is {c['price_vs_reference_pct']}% of reference while other deals of this product this month are at {c['same_product_month_median_vs_reference_pct']}%: isolated, likely an input error.")
        elif c["rule"] == "PL-04" and c["region_discount_change_pp"] is not None and c["region_discount_change_pp"] >= 4:
            v = ("explained_market_trend", 0.7, f"Whole {c['region']} region's {c['family']} discount rose {c['region_discount_change_pp']} pp, so this is a regional trend, not one market.")
        elif c["rule"] in ("PL-01", "PL-04"):
            v = ("likely_error", 0.8, f"Discount {c['discount_pct']}% exceeds policy {c['policy_max_pct']}% and no approved campaign covers {c['market']} {c['family']} in {c['month']}.")
        else:
            v = ("needs_review", 0.5, f"Price is {c['price_vs_reference_pct']}% of reference; no campaign and no clear pattern found.")
        src = "llm-rejected->fallback" if s.get("source") == "llm" else "offline-fallback"
        return {"verdict": {"verdict": v[0], "confidence": v[1], "reason": v[2]}, "source": src}

    def route(self, s: State) -> State:
        v = s["verdict"]["verdict"]
        return {"route": {"status": "auto_closed" if v.startswith("explained") else "open"}}

    def _build(self):
        g = StateGraph(State)
        for n in ("gather_context", "assess", "guardrail", "fallback", "route"): g.add_node(n, getattr(self, n))
        g.set_entry_point("gather_context"); g.add_edge("gather_context", "assess"); g.add_edge("assess", "guardrail")
        g.add_conditional_edges("guardrail", lambda s: "route" if s["ok"] else "fallback", {"route": "route", "fallback": "fallback"})
        g.add_edge("fallback", "route"); g.add_edge("route", END)
        return g.compile()

    def verify(self, exc: dict) -> dict:
        o = self.graph.invoke({"exc": exc})
        return {**o["verdict"], "source": o["source"], **o["route"], "context": o["context"]}
