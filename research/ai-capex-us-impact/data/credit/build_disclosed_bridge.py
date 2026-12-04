"""Read public cash statements and document incomplete forward liquidity bounds."""
from pathlib import Path
from lxml import html
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent
DISC = pd.read_csv(ROOT / 'identified_commitments.csv')
FILINGS = pd.read_csv(ROOT / 'filings_raw_manifest.csv').set_index('file')
METRICS = {
    'ocf': 'NetCashProvidedByUsedInOperatingActivities',
    'investing_cf': 'NetCashProvidedByUsedInInvestingActivities',
    'financing_cf': 'NetCashProvidedByUsedInFinancingActivities',
    'reported_net_cash_change_including_restricted': 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect',
    'finance_lease_principal': 'FinanceLeasePrincipalPayments',
}
FILES = {
    'Alphabet': ('2026-01-01', '2026-09-30'),
    'Amazon': ('2026-01-01', '2026-09-30'),
    'CoreWeave': ('2026-01-01', '2026-09-30'),
    'Meta': ('2026-01-01', '2026-09-30'),
    'Microsoft': ('2026-07-01', '2026-09-30'),
    'Oracle': ('2026-06-01', '2026-08-31'),
    'TeraWulf': ('2026-01-01', '2026-09-30'),
}
DATE_ENDS = ['2026-03-31', '2026-06-30', '2026-09-30']
CASH_FLOW_METRICS = {'经营现金流': 'ocf', '现金购置PP&E': 'ppe_cash_capex',
                     '融资租赁本金支付': 'finance_lease_principal'}
evidence = pd.read_csv(ROOT.parent / 'evidence' / 'company_bridge_quarterly.csv')
prior = evidence[evidence['metric'].isin(CASH_FLOW_METRICS)].copy()
prior['metric'] = prior['metric'].map(CASH_FLOW_METRICS)
before = prior[
    prior['fiscal_quarter_end'].between('2025-01-01', '2026-09-30')
    & prior['company'].isin(FILES)
]
history_idx = ['company', 'fiscal_quarter_end']
observed_q = before.pivot(
    index=history_idx, columns='metric', values='observed_global_nominal_usd_bn'
).reset_index()
observed_q['basis'] = 'SEC XBRL reported date or YTD difference; group global nominal BN'
source_urls = before.groupby(history_idx)['filing_index_url'].first()
observed_q['source_url'] = [source_urls.loc[tuple(row)] for row in observed_q[history_idx].values]

def read_xbrl(path):
    doc = html.parse(path)
    periods = {}
    for el in doc.xpath('//*[local-name()="xbrli:context"]'):
        dims = [node for node in el.iterdescendants()
                if node.tag.split(':')[-1] in {'explicitmember', 'typedmember', 'scenario', 'segment'}]
        if dims:
            continue
        values = {node.tag.split(':')[-1]: node.text_content().strip()
                  for node in el.iterdescendants()}
        periods[el.get('id')] = (values.get('startdate'), values.get('enddate', values.get('instant')))
    facts = {}
    for el in doc.xpath('//*[local-name()="ix:nonfraction"]'):
        period = periods.get(el.get('contextref'))
        if period is None:
            continue
        tag = el.get('name').split(':')[-1]
        if tag not in set(METRICS.values()) | {"PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"}:
            continue
        raw = ''.join(el.text_content().split()).replace(',', '')
        if not raw or raw in {"N.A.", "N/A"}:
            continue
        raw_number = 0 if raw in {'—', '–', '-'} else float(raw)
        converted = raw_number * 10**int(el.get('scale') or 0) * (-1 if el.get('sign') == '-' else 1)
        facts[(tag, *period)] = converted / 1e9
    return facts

def filename(company, quarter):
    suffix = '_bucket' if company == 'Oracle' else ''
    return f'{company}_2026Q{quarter}{suffix}.htm'

def cumulative_value(facts, tag, period_start, period_end):
    return facts.get((tag, period_start, period_end), np.nan)

def xbrl_components(facts, start, end):
    tags = METRICS | {'ppe_cash_capex': 'PaymentsToAcquirePropertyPlantAndEquipment'}
    return {name: cumulative_value(facts, tag, start, end) for name, tag in tags.items()}

block = []
ytd = []
for company, (start, end) in FILES.items():
    report_qs = [1, 2, 3] if company in {'CoreWeave', 'TeraWulf', 'Meta', 'Amazon', 'Alphabet'} else [3]
    past_cumulative = {name: 0.0 for name in METRICS | {'ppe_cash_capex': ''}}
    for q in report_qs:
        file = filename(company, q)
        facts = read_xbrl(ROOT / 'raw' / file)
        end_date = DATE_ENDS[q - 1] if len(report_qs) > 1 else end
        base = xbrl_components(facts, start, end_date)
        if company == 'Amazon':
            base['ppe_cash_capex'] = cumulative_value(facts, 'PaymentsToAcquireProductiveAssets', start, end_date)
        ytd.append(dict(company=company, fiscal_year_start=start, fiscal_quarter_end=end_date,
                        **base, source_url=FILINGS.loc[file, 'url']))
        if len(report_qs) > 1 or company in {'Oracle', 'Microsoft'}:
            for k, v in past_cumulative.items():
                base[k] -= v
            if base["finance_lease_principal"] < 0:
                base["finance_lease_principal"] = np.nan
            past_cumulative = xbrl_components(facts, start, end_date)
            block.append(dict(company=company, fiscal_quarter_end=end_date, **base,
                              source_url=FILINGS.loc[file, 'url'], basis='原表按财年累计取差'))
pd.DataFrame(ytd).to_csv(ROOT / 'disclosed_fiscal_ytd_cashflows.csv', index=False)
actual = observed_q.set_index(history_idx).combine_first(pd.DataFrame(block).set_index(history_idx))
# Retain the original source for each historical component in company_bridge_quarterly;
# newly extracted cash statement lines have exact primary names preserved in YTD.
actual = actual.reset_index()
actual['cash_before_financing_including_core_ppe_only'] = actual['ocf'] - actual['ppe_cash_capex']
actual['after_reported_finance_lease_principal'] = (
    actual['cash_before_financing_including_core_ppe_only'] - actual['finance_lease_principal']
)
actual['cash_change_residual_other_fx'] = actual['reported_net_cash_change_including_restricted'] - (
    actual['ocf'] + actual['investing_cf'] + actual['financing_cf']
)
actual.to_csv(ROOT / 'quarterly_cash_sources_uses.csv', index=False)

# 2027 calendar bounds only. Unknown exact amount remains NaN.
# For known fiscal or dual principal/interest buckets, use an explicit accounting envelope.
cash_disclosed = DISC.loc[DISC.metric.eq('cash_plus_securities')].sort_values('as_of').groupby('entity').last()
available = DISC.loc[DISC.metric.eq('conditional_total_available')].sort_values('as_of').groupby('entity').last()
debt_known = {
    'Amazon': (0, 16.566, '2027 债务本金与利息合计; 仅作新增本金的上界'),
    'CoreWeave': (10.974, 10.974, '附注10日历2027年合同本金; 该标签原为未来12月而以人读表更正'),
    'Meta': (2.75, 2.75, '日历2027年债券本金'),
    'Microsoft': (0, 4.4, 'FY2027剩余期4.4含2026Q4且FY2028为零'),
    'TeraWulf': (0.210662, 0.210662, '日历2027年合同本金'),
    'Alphabet': (np.nan, np.nan, '在所取同期10-Q未另列日历到期墙'),
    'Oracle': (np.nan, np.nan, 'FY26 10-K截至5月底且非日历; 11月发债无法更新全表'),
}
now = actual.sort_values('fiscal_quarter_end').groupby('company').tail(1)
bounds = []
for record in now.itertuples(index=False):
    company = record.company
    cash = cash_disclosed.loc[company, 'amount_bn_nominal']
    credit = available.loc[company, 'amount_bn_nominal'] if company in available.index else np.nan
    # Stocks are capped by the published starting measurement, or partial if facilities unknown.
    # Future spend is a stylized window around the recurring-scale quarter and is not a forecast.
    ocf_reference = record.ocf - (11.4 if company == 'Oracle' else 0)
    ocf_lo, ocf_hi = sorted([0.6 * ocf_reference * 4, 1.1 * ocf_reference * 4])
    capex_lo = max(record.ppe_cash_capex * 4 * 0.65, 63.9 if company == 'Amazon' else 0)
    capex_hi = record.ppe_cash_capex * 4 * 1.10
    debt_lo, debt_hi, note = debt_known[company]
    lease_ref = record.finance_lease_principal
    lease_lo, lease_hi = 0, 4 * lease_ref if pd.notna(lease_ref) else np.nan
    liquidity_hi = cash + credit if pd.notna(credit) else cash
    known_lo = max(0, capex_lo + debt_lo + lease_lo - ocf_hi - liquidity_hi) if pd.notna(debt_lo) else np.nan
    known_hi = max(0, capex_hi + debt_hi + lease_hi - ocf_lo) if pd.notna(debt_hi) and pd.notna(lease_hi) else np.nan
    bounds.append(dict(
        company=company, cash_observation_date=cash_disclosed.loc[company, 'as_of'],
        reported_cash_and_short_term_usd_bn=cash,
        conditional_credit_reported_usd_bn=credit,
        actually_drawable_credit_lower_conditional_usd_bn=0 if pd.notna(credit) else np.nan,
        actually_drawable_credit_upper_conditional_usd_bn=credit,
        operating_cashflow_low_assumption=ocf_lo, operating_cashflow_high_assumption=ocf_hi,
        capex_low_assumption=capex_lo, capex_high_assumption=capex_hi,
        debt_principal_2027_lower=debt_lo, debt_principal_2027_upper=debt_hi, principal_note=note,
        lease_principal_low_assumption=lease_lo, lease_principal_high_assumption=lease_hi,
        projected_known_component_gap_low_assumption=known_lo,
        projected_known_component_gap_high_assumption=known_hi,
        future_total_financing_gap_upper_identified='',
        forward_tag='压力假设。仅限已列分项。合约未知项与真实新增融资量留空。四季分布和逐季到期额不另造。',
    ))
pd.DataFrame(bounds).to_csv(ROOT / 'company_2027_conditional_funding_band.csv', index=False)
