"""Numerical mixed-frequency bridge checks using the final frozen inputs."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from nowcast import TARGET, OCT, finish_quarter, growth


def read(name):
    return pd.read_csv(ROOT / "data" / f"nowcast_{name}.csv")


def check():
    main = pd.read_csv(ROOT / "data" / "nowcast.csv").set_index("component")
    assert len(main) == 10 and main.index.is_unique
    assert main.loc["inventory", "reported_unit"] == "GDP contribution pp"
    assert main.loc[main.index != "inventory", "reported_unit"].eq("% SAAR").all()
    t = read("trade_sensitivity")
    assert np.allclose(t.loc[t.persistence.eq(0.5), "growth_saar_pct"], [main.loc["exports", "growth_saar_pct"],
                                                                          main.loc["imports", "growth_saar_pct"]])
    assert (t.groupby("component").growth_saar_pct.diff().dropna() > 0).all()
    d = read("capital_delivery_sensitivity")
    used = d.loc[d.persistence.eq(0.5) & d.capital_delivery_share.eq(0.4)].iloc[0]
    assert np.isclose(used.equipment_growth_saar_pct, main.loc["equipment", "growth_saar_pct"])
    assert np.isclose(main.loc["inventory", "growth_saar_pct"], read("inventory_details").inventory_contribution_pp.iloc[0])
    monthly = read("monthly_path")
    assert monthly[monthly.month.eq("2026-12")].status.eq("model").all()
    pce = monthly[monthly.series.eq("bea_real_pce")]
    assert pce[pce.month.eq("2026-10")].status.eq("observed").all()
    assert pce[pce.month.gt("2026-10")].status.eq("model").all()
    s = pd.Series(np.arange(120) + 1000.0, index=pd.period_range("2017-01", "2026-12", freq="M"))
    model, rate, _ = finish_quarter(s, TARGET, 1)
    s.loc[OCT + 1:] = 1e9
    retest, comparison, _ = finish_quarter(s, TARGET, 1)
    assert np.array_equal(model.to_numpy(), retest.to_numpy())
    assert rate == comparison
    assert np.isclose(growth(1.01, 1), 4.060401)
    print("10 component schema, trade/delivery baseline matching, trade monotonicity, no future month leakage, inventory units, and SAAR checks passed.")


if __name__ == "__main__":
    check()
