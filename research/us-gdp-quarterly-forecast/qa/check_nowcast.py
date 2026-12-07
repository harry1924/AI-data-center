"""Numerical mixed-frequency bridge checks using the final frozen inputs."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from nowcast import ACTUAL, TARGET, OCT, capital_normal_path, finish_quarter, growth, nipa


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
    center = read("center").iloc[0]
    ledger = read("capital_absorption")
    assert np.allclose(ledger.capital_goods_import_volume_delta_saar_mil,
                       ledger.capital_goods_normal_import_delta_saar_mil +
                       ledger.capital_goods_surprise_import_delta_saar_mil)
    assert np.allclose(ledger.capital_goods_surprise_import_delta_saar_mil,
                       ledger.capital_goods_fixed_equipment_assumed_saar_mil +
                       ledger.capital_goods_surprise_unresolved_saar_mil)
    assert np.allclose(ledger.capital_goods_fixed_equipment_assumed_saar_mil,
                       ledger.capital_delivery_share * ledger.capital_goods_surprise_import_delta_saar_mil)
    assert ledger.capital_goods_identified_inventory_delta_saar_mil.isna().all()
    assert ledger.capital_goods_identified_other_use_saar_mil.isna().all()
    central = ledger[ledger.persistence.eq(center.persistence) & ledger.capital_delivery_share.eq(center.capital_delivery_share)].iloc[0]
    q3 = nipa("nipa_1_5_6_quarterly.json", "Q", {"equipment":30,"exports":46,"imports":49}).loc[ACTUAL]
    pre = read("capital_delivery").equipment_proxy_pre_delivery_saar_pct.iloc[0]
    base_equip = q3.equipment*((1+pre/100)**.25)
    assert np.isclose(growth(base_equip + central.capital_goods_fixed_equipment_assumed_saar_mil, q3.equipment),
                      main.loc["equipment","growth_saar_pct"])
    assert np.isclose(growth(base_equip, q3.equipment),
                      ledger.loc[ledger.capital_delivery_share.eq(0), "equipment_growth_saar_pct"]).all()
    overlap = read("trade_overlap")
    for row in overlap.itertuples():
        assert np.isclose(growth(row.q4_real_saar_mil,q3[row.component]),main.loc[row.component,"growth_saar_pct"])
        assert np.isclose(growth(row.q1_real_saar_mil,row.q4_real_saar_mil),row.q1_growth_saar_pct)
    after_cutoff = read("trade_overlap_monthly").query("month >= '2027-01'")
    assert after_cutoff.status.eq("conditional_forecast").all()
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
    normal, exposure = capital_normal_path(s, OCT)
    s.loc[OCT:] = 1e10
    retest, exposure_later = capital_normal_path(s, OCT)
    assert np.array_equal(normal.to_numpy(), retest.to_numpy()) and exposure==exposure_later
    print("10 component schema, trade/delivery baseline matching, trade monotonicity, no future month leakage, inventory units, and SAAR checks passed.")
    print("Capital imports jointly reconcile normal + surprise and fixed equipment + unclassified; normal stays out of equipment correction; both unknown use columns remain missing; Q4 overlap exactly matches central input.")


if __name__ == "__main__":
    check()
