"""One command: generate data -> run pipeline -> build dashboard."""
import runpy, sys, pathlib
root = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(root / "src"))
runpy.run_path(str(root / "src" / "priceguard" / "generate.py"), run_name="__main__")
from priceguard import pipeline, dashboard
print(); pipeline.run(); print("\nDashboard:", dashboard.build())
print("Power Automate file:", root / "output" / "power_automate" / "PriceGuard_Run.xlsx")
