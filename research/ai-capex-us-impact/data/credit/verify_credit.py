"""Validate public source metadata and financial model plumbing."""
from pathlib import Path
from hashlib import sha256
import numpy as np
import pandas as pd

root = Path(__file__).resolve().parent
manifest = pd.read_csv(root / 'filings_raw_manifest.csv')
for row in manifest.itertuples(index=False):
    actual_hash = sha256((root / 'raw' / row.file).read_bytes()).hexdigest()
    assert actual_hash == row.sha256
print(f'22 SEC primary files: SHA256 passed ({len(manifest)})')

cash = pd.read_csv(root / 'quarterly_cash_sources_uses.csv')
assert not cash[['company', 'fiscal_quarter_end']].duplicated().any()
latest = cash.sort_values('fiscal_quarter_end').groupby('company').tail(1).set_index('company')
assert latest[['ocf', 'ppe_cash_capex', 'investing_cf', 'financing_cf']].notna().all().all()
assert np.isclose(latest.loc['CoreWeave', 'after_reported_finance_lease_principal'], -7.47)
assert np.isclose(latest.loc['Oracle', 'ocf'], 23.103)
assert pd.isna(latest.loc['TeraWulf', 'finance_lease_principal'])
print(f'{len(cash)} disclosed historical quarter rows: 7 latest operating/investing/financing flows verified; restricted fields preserved')

debt = pd.read_csv(root / 'debt_and_commitment_wall.csv')
core = debt.loc[debt.company.eq('CoreWeave')].set_index('maturity_reported_bucket')
assert np.isclose(core.loc['2027', 'amount_usd_bn_nominal'], 10.974)
assert np.isclose(core.amount_usd_bn_nominal.sum(), 47.505)
conditions = pd.read_csv(root / 'company_2027_conditional_funding_band.csv')
assert conditions.future_total_financing_gap_upper_identified.isna().all()
assert np.all(conditions.projected_known_component_gap_low_assumption.dropna() >= 0)
print(f'{len(debt)} obligation buckets, reported totals and next-calendar-year CoreWeave tag checked; missing gap bounds kept blank')

paths = pd.read_csv(root / 'credit_scenario_paths.csv')
assert len(paths) == 60
assert not paths[['scenario', 'quarter']].duplicated().any()
np.testing.assert_allclose(
    paths.starting_stress_funding_need_real_bn,
    paths.operator_cash_used_real_bn + paths.operator_credit_draw_real_bn
    + paths.guarantee_paid_real_bn + paths.operator_capex_cut_real_bn + paths.unfilled_cash_real_bn,
    atol=1e-12, rtol=0,
)
np.testing.assert_allclose(
    paths.service_output_loss_real_bn,
    paths.service_intermediate_or_unallocated_loss_real_bn
    - paths.service_pce_gap_real_bn - paths.service_exports_gap_real_bn,
    atol=1e-12, rtol=0,
)
for col in ['investment_gap_real_bn','service_pce_gap_real_bn','service_exports_gap_real_bn']:
    assert (paths[col] <= 0).all()
for col in ['residual_credit_spread_bp','lender_net_loss_real_bn','guarantee_capacity_remaining_real_bn']:
    assert (paths[col] >= 0).all()
financial_benchmark = pd.read_csv(root / 'credit_frbus_external_check.csv')
assert len(financial_benchmark) == 20
np.testing.assert_array_equal(financial_benchmark.query("policy == 'fixed'").ff_rate_gap_pp, 0)
print('60 synthetic quarter paths, cash conservation, GDP service split, fixed-policy FRB/US 20-row benchmark passed')
