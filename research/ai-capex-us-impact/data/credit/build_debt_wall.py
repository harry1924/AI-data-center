"""Transcribe company-labeled cash obligation maturity buckets. Do not re-interpret fiscal buckets."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent
sources = pd.read_csv(ROOT / 'filings_raw_manifest.csv').set_index('file')
cal_buckets = ['2026Q4', '2027', '2028', '2029', '2030', 'Thereafter']
orcl_fy = ['FY2027 remainder', 'FY2028', 'FY2029', 'FY2030', 'FY2031', 'FY2032', 'Thereafter']
series = [
    ('CoreWeave', '2026-09-30', 'debt_principal', cal_buckets, [2.433,10.974,5.479,4.727,4.247,19.645], 'CoreWeave_2026Q3.htm', 'Note 10 Debt - maturities; SEC tag next 12 months for 2027 is overridden by printed label'),
    ('TeraWulf', '2026-09-30', 'debt_principal', cal_buckets, [.014158,.210662,.296744,.302678,2.875758,2.025], 'TeraWulf_2026Q3.htm','Note 10 debt maturities'),
    ('Meta', '2026-09-30', 'debt_principal', cal_buckets, [0,2.750,1.500,1.000,5.000,73.750], 'Meta_2026Q3.htm','Debt footnote - remaining contractual maturities'),
    ('Microsoft', '2026-09-30', 'debt_principal', ['FY2027 remainder', 'FY2028', 'FY2029', 'FY2030', 'FY2031', 'Thereafter'], [4.4,0,1.988,0,.5,34.381], 'Microsoft_2026Q3.htm','Fixed date June 30 fiscal years; US calendar mapping is partial'),
    ('Amazon', '2026-09-30', 'principal_plus_interest', cal_buckets, [1.413,16.566,19.567,39.185,12.489,205.034], 'Amazon_2026Q3.htm','Note 5 commitments - gross interest and principal, cannot assume pure incremental principal; interest in OCF'),
    ('Amazon', '2026-09-30', 'ppe_commitment', cal_buckets, [13.955,63.900,25.220,25.400,28.941,2.224], 'Amazon_2026Q3.htm','Note 5 commitments - already subset of future cash CAPEX'),
    ('Amazon', '2026-09-30', 'lease_not_yet_started', cal_buckets, [2.590,12.448,11.477,12.193,11.385,114.829], 'Amazon_2026Q3.htm','Note 5 commitments - subset by calendar bucket, distinguish operating payments or financing principal'),
    ('Amazon', '2026-09-30', 'operating_lease_liabilities_undiscounted', cal_buckets, [5.320,15.889,14.938,13.760,12.213,59.372], 'Amazon_2026Q3.htm','Note 5 commitments - do not deduct operating lease twice'),
    ('Amazon', '2026-09-30', 'finance_lease_principal_and_interest', cal_buckets, [.730,1.956,2.061,1.824,1.400,9.984], 'Amazon_2026Q3.htm','Note 5 commitments - principal must be distinguished from OCF interest'),
    ('Amazon', '2026-09-30', 'purchase_commitments', cal_buckets, [6.000,10.152,10.209,8.759,8.185,51.454], 'Amazon_2026Q3.htm','Note 5 commitments - includes energy/ordinary purchases covered in OCF'),
    ('Oracle', '2026-05-31', 'debt_principal_reconciled_as_of_annual', ['FY2027','FY2028','FY2029','FY2030','FY2031','Thereafter'], [7.210,10.145,5.500,7.250,9.750,90.250], 'Oracle_2026FY.htm','Note Notes Payable - Fiscal May 31; outdated snapshot, no assumption of calendar allocation'),
    ('Oracle', '2026-08-31', 'unconditional_purchase_obligations', orcl_fy, [5.449,6.176,3.863,4.318,6.768,.954,6.622], 'Oracle_2026Q3_bucket.htm','Note 6 purchase obligations; exclude overlap with OCF or CAPEX'),
    ('Oracle', '2026-08-31', 'operating_leases_gross', orcl_fy, [3.219,4.135,4.097,4.109,4.089,4.030,24.371], 'Oracle_2026Q3_bucket.htm','Note 6 already-started leases only'),
    ('Oracle', '2026-08-31', 'finance_lease_principal_and_interest', orcl_fy, [.620,.852,.923,.947,.971,.996,9.886], 'Oracle_2026Q3_bucket.htm','Note 6 already-started leases; future interest not additional to operating cash flow'),
    ('Oracle', '2026-11-04', 'new_issuance_principal_due', ['2029','2031','2033','2037','2046'], [2,1.75,2.25,2.50,1.50], 'Oracle_2026Nov_8K.htm','New issue known in November; not a full updated debt wall'),
]
rows = [
    dict(company=company, as_of=as_of, cash_requirement_category=category,
         maturity_reported_bucket=bucket, amount_usd_bn_nominal=value,
         source_locator=locator, source_url=sources.loc[source, 'url'])
    for company, as_of, category, buckets, values, source, locator in series
    for bucket, value in zip(buckets, values, strict=True)
]
wall = pd.DataFrame(rows)
wall.to_csv(ROOT / 'debt_and_commitment_wall.csv', index=False)
quarters = []
for row in rows:
    bucket = row['maturity_reported_bucket']
    if bucket == '2026Q4':
        quarters.append(row | {'quarter': bucket, 'qualifying_amount_lower': row['amount_usd_bn_nominal'],
                               'qualifying_amount_upper': row['amount_usd_bn_nominal'],
                               'allocation_constraint': 'reported quarter'})
    elif bucket in {'2027','2028','2029','2030'}:
        for n in range(1,5):
            quarters.append(row | {'quarter': f'{bucket}Q{n}', 'qualifying_amount_lower': 0.0,
                                   'qualifying_amount_upper': row['amount_usd_bn_nominal'],
                                   'allocation_constraint': 'each quarter marginal bound; jointly sum to the annual bucket. Do not sum ceilings'})
pd.DataFrame(quarters).to_csv(ROOT / 'quarterly_commitment_allocation_bounds.csv', index=False)
assert round(wall.query("company == 'CoreWeave'").amount_usd_bn_nominal.sum(),3) == 47.505
assert round(wall.query("company == 'TeraWulf'").amount_usd_bn_nominal.sum(),3) == 5.725
assert round(wall.query("company == 'Amazon' and cash_requirement_category == 'ppe_commitment'").amount_usd_bn_nominal.sum(),3) == 159.640
assert round(wall.query("company == 'Oracle' and cash_requirement_category == 'unconditional_purchase_obligations'").amount_usd_bn_nominal.sum(),3) == 34.150
