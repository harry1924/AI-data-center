"""Isolated housing block checks before full-model integration."""
import importlib.util
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
path = Path(__file__).resolve().parents[1] / "scripts" / "housing_wealth.py"
spec = importlib.util.spec_from_file_location("housing_wealth", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
history = module.housing_history()

for q, row in history.items():
    assert math.isclose(row["housing_goods_saar_bn"] + row["housing_services_saar_bn"],
                        row["housing_consumption_saar_bn"], abs_tol=1e-9)
    assert math.isclose(row["housing_import_saar_bn"] + row["housing_domestic_pce_saar_bn"],
                        row["housing_consumption_saar_bn"], abs_tol=1e-9)

latest = history["2026Q3"]
real_revaluation = 49791.678 * ((438.31 / 435.45) / 1.31691 - 1 / 1.31)
assert math.isclose(latest["housing_model_real_price_gain_bn"], real_revaluation)
assert latest["housing_z1_revaluation_nominal_bn_nsa"] is None
assert math.isclose(history["2026Q2"]["housing_owner_real_estate_nominal_bn"], 49791.678)

state = module.HousingState.from_history()
prices_same = state.step("2026Q4", 2.5, 2.5)
assert abs(prices_same["housing_model_real_price_gain_bn"]) < 1e-10

for q, row in module.housing_history("off").items():
    assert row["housing_consumption_saar_bn"] == row["housing_import_saar_bn"] == 0

states = [module.HousingState.from_history() for _ in range(3)]
gross = [s.step("2026Q4", rate, 2.5)["housing_consumption_saar_bn"]
         for s, rate in zip(states, (-5, 0, 5))]
assert gross[0] < gross[1] < gross[2]
assert module.housing_history("fast")["2026Q3"]["housing_consumption_saar_bn"] != latest["housing_consumption_saar_bn"]
assert math.isclose(module.housing_history("high_mpc")["2026Q3"]["housing_consumption_saar_bn"]
                    / latest["housing_consumption_saar_bn"], .047/.03)
assert len(history) == 143
print("Housing source anchors, Q3 availability, history and futures units, no real gain with matched nominal inflation, import accounting, rise/flat/fall, lag and MPC perturbations passed.")
