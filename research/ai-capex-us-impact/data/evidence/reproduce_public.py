"""Rebuild the published cross-checks from the Federal Reserve input files.

Fed Figure 7 is reconstructed from its published components, with two-decimal
rounding inherited from the workbook. The FCI-G calculation runs the public lag
weights on explicit counterfactual inputs, and audits component sums in the
published historical files.
"""
from csv import DictReader, DictWriter, reader, writer
from math import log1p
from pathlib import Path
from zipfile import ZipFile
from io import TextIOWrapper

import openpyxl

root = Path(__file__).resolve().parent
wb = openpyxl.load_workbook(
    root / 'feds-ai-buildout-figure-data.xlsx', read_only=True, data_only=True
)

with open(root / 'fed_figure7_reconstruction.csv', 'w', newline='') as file:
    out = writer(file)
    columns = ['quarter', 'software_pp', 'data_centers_pp', 'power_pp',
               'equipment_pp', 'net_exports_pp', 'gross_pp', 'net_pp']
    out.writerow(columns)
    for row in wb['Figure_7'].iter_rows(min_row=5, max_row=21, values_only=True):
        quarter = row[0].replace(':', '')
        effects = [float(value) for value in row[1:]]
        out.writerow((quarter, *effects, round(sum(effects[:4]), 2), round(sum(effects), 2)))

with open(root / 'fed_figure4_global_capex.csv', 'w', newline='') as file:
    out = writer(file)
    out.writerow(['quarter', 'amazon', 'google', 'meta', 'microsoft', 'other',
                  'global_cash_capex_total_nominal_usd_bn'])
    for row in wb['Figure_4'].iter_rows(min_row=5, max_row=33, values_only=True):
        out.writerow((row[0].replace(':', ''), *row[1:], round(sum(row[1:]), 2)))

with open(root / 'fed_figure5_us_investment.csv', 'w', newline='') as file:
    out = writer(file)
    out.writerow(['month', 'data_center_construction_nominal_usd_bn_saar',
                  'computer_equipment_nominal_usd_bn_saar_quarter_end_only'])
    for row in wb['Figure_5'].iter_rows(min_row=5, max_row=69, values_only=True):
        out.writerow(row)

with ZipFile(root / 'public_fci_publicrelease.zip') as bundle:
    with TextIOWrapper(bundle.open('multipliers.csv'), encoding='utf-8') as file:
        data = reader(file)
        next(data)
        weights = [list(map(float, row)) for row in data]

with open(root / 'fci_g_shock_reproduction.csv', 'w', newline='') as file:
    out = writer(file)
    out.writerow(['quarters_since_new_shock', 'stock_level_shock_pct',
                  'bbb_yield_increase_bp_fixed_treasury', 'stock_fci_g_pp',
                  'bbb_fci_g_pp', 'combined_fci_g_pp'])
    for quarter, coefficients in enumerate(weights[:12]):
        for equity_pct in [0, -5, -10, -20, -30]:
            for bbb_bp in [0, 25, 50, 75, 100, 200]:
                # Permanent level step, once in the quarterly difference.
                # Table 1 signs: the ZIP stores the equity weight as printed and BBB with opposite sign.
                stock_impact = 100 * log1p(equity_pct / 100) * coefficients[4]
                bbb_impact = -bbb_bp / 100 * coefficients[3]
                out.writerow((quarter, equity_pct, bbb_bp, stock_impact,
                              bbb_impact, stock_impact + bbb_impact))

audit_fields = ['source_file', 'rows', 'first_date', 'latest_date', 'latest_index_pp',
                'max_component_sum_difference_pp']
with open(root / 'fci_g_historical_audit.csv', 'w', newline='') as audit:
    out = DictWriter(audit, fieldnames=audit_fields)
    out.writeheader()
    for path in sorted(root.glob('fci_g_public_*.csv')):
        with open(path, newline='') as file:
            source = list(reader(file))[1:]
        difference = max(abs(sum(map(float, row[2:])) - float(row[1])) for row in source)
        assert difference < 1e-10, path.name
        out.writerow(dict(zip(audit_fields, [
            path.name, len(source), source[0][0], source[-1][0], source[-1][1], difference
        ])))
