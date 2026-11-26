"""Optional REST API (advanced setup). Power Automate can call it with the HTTP action through a tunnel.
Run:  uvicorn priceguard.api:app --app-dir src     docs: http://127.0.0.1:8000/docs"""
import sqlite3, json
from datetime import datetime
from typing import Literal, Optional
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from .config import DB, OUT
from . import pipeline

app = FastAPI(title="PriceGuard AI API", version="1.0.0")

def q(sql, p=()):
    if not DB.exists(): raise HTTPException(409, "No run yet: POST /runs")
    with sqlite3.connect(DB) as c: return pd.read_sql(sql, c, params=p)

class Decision(BaseModel):
    decision: Literal["Approve", "Reject"]; comment: str = ""; user: str

@app.get("/health")
def health(): return {"status": "ok", "has_run": DB.exists()}

@app.post("/runs")
def runs():
    s = pipeline.run(verbose=False); s.pop("log", None); return s

@app.get("/summary")
def summary():
    s = json.load(open(OUT / "run_summary.json")); s.pop("log", None); return s

@app.get("/markets")
def markets(): return q("SELECT * FROM market_summary").to_dict("records")

@app.get("/exceptions")
def exceptions(market: Optional[str] = None, status: str = "open", limit: int = 100):
    df = q("SELECT * FROM exceptions WHERE status = ?", (status,))
    if market: df = df[df.market == market]
    return df.head(limit).to_dict("records")

@app.post("/markets/{market}/decision")
def decide(market: str, d: Decision):
    if q("SELECT market FROM market_summary WHERE market = ?", (market,)).empty: raise HTTPException(404, "Unknown market")
    with sqlite3.connect(DB) as c:
        c.execute("INSERT INTO decisions VALUES (?,?,?,?,?)", (market, d.decision, d.comment, d.user, datetime.now().isoformat(timespec="seconds")))
        c.execute("UPDATE market_summary SET approval_status = ? WHERE market = ?", (d.decision + "d", market))
    return {"market": market, "approval_status": d.decision + "d"}
