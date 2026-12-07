"""Replay the full GDP forecast under two isolated stock-wealth calibrations."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
SETTINGS = "wealth_calibration.json"


def run(*args, at):
    completed = subprocess.run([sys.executable, *args], cwd=at, check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return completed.stdout


def replay(work, config):
    (work / "data" / SETTINGS).write_text(json.dumps(config), encoding="utf-8")
    run("scripts/build_ai_wealth_paths.py", at=work)
    run("scripts/forecast.py", at=work)
    historical = run("-c",
        "import json,sys; sys.path.insert(0,'scripts'); import forecast; "
        "print(json.dumps(forecast.wealth_history()))", at=work)
    historical = pd.Series(json.loads(historical.splitlines()[-1]))
    equity = pd.read_csv(work / "data/ai_wealth_paths.csv").query('scenario == "base"').set_index("quarter")
    gdp = pd.read_csv(work / "data/quarterly.csv")
    scenario_column = "base" if "base" in gdp.scenario.unique() else "B"
    gdp = gdp.query('scenario == @scenario_column').set_index("quarter")
    return historical, equity, gdp


def vintages(work):
    for name in ("ai-capex-us-impact","ai-wealth-effect"):
        (work.parent / name).symlink_to(HERE.parent / name, target_is_directory=True)
    for directory in ("scripts","data"):
        shutil.copytree(HERE / directory, work / directory,
                        ignore=shutil.ignore_patterns("__pycache__"))


def main():
    with TemporaryDirectory(prefix="us-gdp-wealth-calibration-") as scratch:
        work = Path(scratch) / HERE.name
        vintages(work)
        config = json.loads((HERE / "data" / SETTINGS).read_text())
        base_hist, base_eq, base_gdp = replay(work, config)
        mpc_setting = json.loads(json.dumps(config))
        mpc_setting["center"]["mpc"] *= 1.2
        mpc_hist, mpc_eq, mpc_gdp = replay(work, mpc_setting)
        lag_setting = json.loads(json.dumps(config))
        lag_setting["center"]["weights"].insert(0,0.)
        lag_hist, lag_eq, lag_gdp = replay(work, lag_setting)
        np.testing.assert_allclose(mpc_hist, base_hist * 1.2, atol=1e-8)
        np.testing.assert_allclose(lag_hist.iloc[1:], base_hist.iloc[:-1], atol=1e-8)
        for kind in ("ai", "all"):
            dollars = f"wealth_{kind}_saar_bn"
            stocks = f"wealth_{kind}_stock_real_bn"
            np.testing.assert_allclose(mpc_eq[dollars], 1.2 * base_eq[dollars], atol=1e-8)
            np.testing.assert_allclose(lag_eq[dollars].iloc[1:], base_eq[dollars].iloc[:-1], atol=1e-8)
            np.testing.assert_allclose(mpc_eq[stocks], base_eq[stocks], atol=1e-8)
            np.testing.assert_allclose(lag_eq[stocks], base_eq[stocks], atol=1e-8)
        for comparison in (mpc_gdp,lag_gdp):
            diff = comparison.loc["2027Q1":"2029Q4","gdp_level_bn"] - base_gdp.loc["2027Q1":"2029Q4","gdp_level_bn"]
            assert diff.abs().max() > 0.01
        print("MPC x1.2 scales the historical adjustment and projected PCE stock-flow response by x1.2.")
        print("A one-quarter lag delay moves the historical adjustment and projected support jointly.")
        print("Underlying marked stock assets are invariant to a pure consumption-coefficient or lag change.")
        for quarter in ["2027Q4","2028Q4","2029Q4"]:
            print(quarter, "GDP level (2017 USD bn SAAR)",
                  round(base_gdp.at[quarter,"gdp_level_bn"],6),
                  round(mpc_gdp.at[quarter,"gdp_level_bn"],6),
                  round(lag_gdp.at[quarter,"gdp_level_bn"],6))


if __name__ == "__main__":
    main()
