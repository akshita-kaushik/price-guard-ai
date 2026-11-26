from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"; RAW = DATA / "raw"; MASTER = DATA / "master"
OUT = ROOT / "output"; PA_OUT = OUT / "power_automate"; PBI_OUT = OUT / "power_bi"
DB = OUT / "priceguard.sqlite"
