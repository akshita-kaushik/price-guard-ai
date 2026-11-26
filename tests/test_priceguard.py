import json, runpy, pathlib, pytest
from fastapi.testclient import TestClient
from priceguard import pipeline
from priceguard.config import ROOT, PA_OUT
from openpyxl import load_workbook

@pytest.fixture(scope="session", autouse=True)
def summary():
    runpy.run_path(str(ROOT / "src" / "priceguard" / "generate.py"), run_name="__main__")
    return pipeline.run(verbose=False)

def test_agent_cuts_false_alarms(summary):
    assert summary["after_agent"]["false_alarms"] < 0.2 * summary["before_agent"]["false_alarms"]

def test_no_real_error_closed(summary):
    assert summary["real_errors_wrongly_closed"] == 0

def test_recall_kept(summary):
    assert summary["after_agent"]["recall"] >= 0.85

def test_campaign_deals_closed(summary):
    assert summary["campaign_deals_auto_closed"] >= 0.9 * summary["campaign_deals_flagged"]

def test_power_automate_file_has_tables():
    wb = load_workbook(PA_OUT / "PriceGuard_Run.xlsx")
    names = {t for ws in wb.worksheets for t in ws.tables}
    assert {"tblMarketSummary", "tblOpenExceptions", "tblRunInfo"} <= names

def test_api():
    from priceguard.api import app
    c = TestClient(app); m = c.get("/markets").json()[0]["market"]
    assert c.post(f"/markets/{m}/decision", json={"decision": "Approve", "user": "t@example.com"}).json()["approval_status"] == "Approved"
