"""Reproduce BEA PCE domestic content plus cash-response and spending-mix scenarios."""
import csv
import hashlib
from pathlib import Path
import sys

import numpy as np
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
CAPEX_IO = ROOT.parent / "ai-capex-us-impact" / "data" / "io"
DATA = ROOT / "data"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CAPEX_IO))

from calculate import number
from check_io import components

# Summary BEA has only a combined Housing code. Detailed BEA separates rentals.
# These are producer commodity weights applied to final PCE and corresponding direct imports.
SUMMARY_LOW_RESPONSE = frozenset({"HS", "621", "622", "623", "624", "525", "521CI"})
DETAIL_LOW_RESPONSE = frozenset({"531HSO", "531HST", "525000", "52A000"})
GROUPS = {
    "all_pce": (1.0, 1.0),
    "exclude_imputed_owner_rent_2017": (0.0, 1.0),
    "exclude_housing": (0.0, 1.0),
    "partly_downweight_housing_medical_social_finance": (0.5, 0.5),
    "exclude_housing_medical_social_finance": (0.0, 0.0),
}
BLS_CE = {
    51: "total_expenditure",
    61: "food_at_home",
    181: "food_away",
    193: "housing",
    203: "owned_dwellings",
    223: "rented_dwellings",
    228: "other_lodging",
    344: "apparel_and_services",
    400: "vehicle_net_outlays",
    415: "gasoline_other_fuels",
    456: "healthcare",
    482: "entertainment",
    530: "education",
    548: "cash_contributions",
    554: "personal_insurance_pensions",
}
FRBSF_DOMESTIC = np.array([0.767, 0.809, 0.938])
FRBSF_MIXES = {
    "2017_pce_weighted_comparator": (0.105, 0.206, 0.689),
    "goods_tilt": (0.25, 0.30, 0.45),
    "deferrable_mixed_cash": (0.20, 0.25, 0.55),
    "services_tilt": (0.08, 0.12, 0.80),
}


def write_csv(filename, rows):
    with (DATA / filename).open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def verify_freeze():
    checked = {"bea_ar.zip", "bea_req.zip", "bea_dir.zip"}
    for line in (CAPEX_IO / "raw_sha256.txt").read_text().splitlines():
        sha, name = line.split(maxsplit=1)
        if name not in checked:
            continue
        with (CAPEX_IO / name).open("rb") as source:
            assert hashlib.file_digest(source, "sha256").hexdigest() == sha, name
        checked.remove(name)
    assert not checked, checked


def category(code, detail):
    if code in ("HS", "531HSO", "531HST"):
        return "housing"
    if code in (DETAIL_LOW_RESPONSE if detail else SUMMARY_LOW_RESPONSE) or (
        detail and code.startswith(("621", "622", "623", "624"))
    ):
        return "medical_social_finance"
    return "other"


def category_weights(group, codes, detail):
    housing, response = GROUPS[group]
    if group == "exclude_imputed_owner_rent_2017":
        return np.asarray([0.0 if code == "531HSO" else 1.0 for code in codes])
    by_category = {"housing": housing, "medical_social_finance": response, "other": 1.0}
    return np.asarray([by_category[category(code, detail)] for code in codes])


def bea_pce(year, detail=False):
    (codes, inds, ratios, req, mkt, use, imp, final_cols, rebuilt,
     intermediate_import_rates, taxes, bd) = components(year, detail)
    col = final_cols["F01000" if detail else "Personal consumption expenditures"]
    gross = np.asarray([number(use[c][col]) if c in use else 0 for c in codes])
    m_direct = np.asarray([number(imp[c][col]) if c in imp else 0 for c in codes])
    df = gross - m_direct
    sector_va = ratios[0] @ req
    sector_m = intermediate_import_rates @ req
    stock_adjustments = (1 - mkt.sum(axis=0))[:, None] * bd
    rows = []
    inventory_codes = [codes.index(c) for c in ("S00401", "S00402", "Used") if c in codes]
    for group in GROUPS:
        if group == "exclude_imputed_owner_rent_2017" and not detail:
            continue
        w = category_weights(group, codes, detail)
        total = w @ gross
        output = req @ (w * df)
        direct = w @ m_direct / total
        intermediate = intermediate_import_rates @ output / total
        va = ratios[0] @ output / total
        reconstruction_error = ratios[0] @ ((rebuilt - req) @ (w * df)) / total
        assert abs(reconstruction_error) < 1e-5
        # Some old goods enter directly as final purchases. Others enter as production inputs.
        final_without_new_supply = (1 - mkt.sum(axis=0)) * w * df
        old_capital = sum(stock_adjustments[i] @ output + final_without_new_supply[i]
                          for i in inventory_codes) / total
        assert abs(1 - direct - intermediate - va - old_capital) < 1e-4
        rows.append(dict(
            bea_table_year=year, bea_resolution="detail" if detail else "summary",
            assumption=group, pce_gross_usd_million=total,
            direct_import_share=direct, intermediate_import_share=intermediate,
            domestic_va_share=va, old_capital_boundary_share=old_capital,
            accounting_gap_before_boundary=1 - direct - intermediate - va,
            accounting_gap_after_used_capital_boundary=1 - direct - intermediate - va - old_capital,
            independent_matrix_reconstruction_va_gap=reconstruction_error,
            net_taxes_on_production_and_imports_included_share=taxes @ output / total,
        ))
    composition = [
        dict(
            bea_table_year=year, commodity_code=c,
            label=use[c][1] if c in use else "",
            response_block=category(c, detail),
            pce_gross_producer_usd_million=g, direct_import_usd_million=m,
            pce_domestic_producer_usd_million=f, domestic_va_usd_million=f * v,
            intermediate_import_usd_million=f * n,
        )
        for c, g, m, f, v, n in zip(codes, gross, m_direct, df, sector_va, sector_m)
        if g != 0 or m != 0
    ]
    assert np.isclose(sum(c["domestic_va_usd_million"] for c in composition),
                      rows[0]["pce_gross_usd_million"] * rows[0]["domestic_va_share"])
    pure_import = np.zeros(len(codes))
    pure_import[0] = 1_000
    assert np.array_equal(req @ (pure_import - pure_import), np.zeros(len(inds)))
    return rows, composition


def ce_quintiles():
    wb = load_workbook(DATA / "raw" / "bls_ce_quintiles_2025.xlsx", read_only=True, data_only=True)
    table = list(wb["Table 1101"].values)
    total = np.asarray(table[51][1:], dtype=float)
    ex_pension_transfers = total - np.asarray(table[554][1:], dtype=float) - np.asarray(table[548][1:], dtype=float)
    labels = ("All", "Q1", "Q2", "Q3", "Q4", "Q5")
    rows = []
    for line, item in BLS_CE.items():
        record = table[line]
        assert record[0] == "Mean", (item, record)
        for i, label in enumerate(labels):
            value = record[i + 1]
            share_cash = None
            if item not in {"total_expenditure", "cash_contributions", "personal_insurance_pensions"}:
                share_cash = value / ex_pension_transfers[i]
            rows.append(dict(
                year=2025, income_group=label, category=item, published_category=table[line - 1][0],
                source_cell=f"{chr(66 + i)}{line + 1}", mean_usd_per_consumer_unit=value,
                share_all_ce=value / total[i],
                share_excluding_pensions_insurance_and_cash_contributions=share_cash,
            ))
    wb.close()
    return rows


def sf_mixes():
    rows = []
    for name, weights in FRBSF_MIXES.items():
        assert np.isclose(sum(weights), 1)
        va = weights @ FRBSF_DOMESTIC
        rows.append(dict(
            mixing_scenario=name, pce_durable_weight=weights[0], pce_nondurable_weight=weights[1],
            pce_services_weight=weights[2], domestic_va_share=va, import_content_share=1 - va,
            classification="published mix plus rounded category rates" if name.startswith("2017_") else "illustrative marginal mix",
        ))
    return rows


if __name__ == "__main__":
    verify_freeze()
    bea = []
    for year in range(2017, 2026):
        rows, composition = bea_pce(year)
        bea.extend(rows)
        if year == 2025:
            write_csv("pce_import_bea_2025_commodity.csv", composition)
    rows, composition = bea_pce(2017, True)
    write_csv("pce_import_bea_2017_detail_commodity.csv", composition)
    bea.extend(rows)
    write_csv("pce_import_bea_scenarios.csv", bea)
    write_csv("pce_import_frbsf_mix.csv", sf_mixes())
    write_csv("pce_import_bls_ce_quintiles.csv", ce_quintiles())
    print("BEA raw SHA-256 checks and pure-import/commodity-add-up/matrix reconciliation tests passed.")
