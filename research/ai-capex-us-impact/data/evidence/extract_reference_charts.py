"""Digitize published comparators, preserving their artifact/precision limits."""
from pathlib import Path
import csv
import fitz

root = Path(__file__).resolve().parent

def line_points(path):
    return [path['items'][0][1]] + [segment[2] for segment in path['items']]

def write_csv(file, columns, rows):
    with open(root / file, 'w', newline='') as fp:
        w = csv.writer(fp)
        w.writerow(columns)
        w.writerows(rows)

fsr = fitz.open(root / 'fed_financial_stability_20261113.pdf')[31]
series = [d for d in fsr.get_drawings() if len(d['items']) in [25, 31]
          and d['rect'].x0 > 120 and d['rect'].x1 > 400]
assert len(series) == 4
coordinates = [line_points(d) for d in series]
assert [len(p) for p in coordinates] == [26, 26, 32, 32]
top_tick_y, bottom_tick_y = 160.195801, 259.195801
fsr_rows = []
for i in range(32):
    values = [
        '' if i >= len(s) else round(10 - (s[i].y - top_tick_y) * 35 / (bottom_tick_y - top_tick_y), 2)
        for s in coordinates
    ]
    fsr_rows.append(((i + 1) / 4, f'{2020 + i // 4}Q{i % 4 + 1}',
                     f'{1995 + i // 4}Q{i % 4 + 1}', *values))
write_csv('fsr_figure_b_digitized.csv',
          ['elapsed_cycle_year', 'hyperscaler_quarter', 'telecom_quarter',
           'hyperscaler_cum_capex_pct_gdp_negative', 'hyperscaler_cum_debt_issuance_pct_gdp',
           'telecom_cum_capex_pct_gdp_negative', 'telecom_cum_debt_issuance_pct_gdp'],
          fsr_rows)

weo = fitz.open(root / 'weo.pdf')[43]
us_paths = [d for d in weo.get_drawings() if len(d['items']) == 5
            and 315 < d['rect'].y0 < 342 and d['rect'].x1 > 455]
assert len(us_paths) == 3
coordinates = [line_points(d) for d in us_paths]
zero_tick_y, one_pp_pixels = coordinates[0][0].y, 20.75
write_csv('imf_box12_us_gdp_digitized.csv',
          ['year', 'A_strong_payoffs_level_pct', 'B_capacity_constraints_level_pct',
           'C_market_correction_level_pct'],
          [(2026+i, *(round((zero_tick_y-s[i].y)/one_pp_pixels, 2) for s in coordinates))
           for i in range(6)])

# Manual y pixel readings of the antialiased curve center in raster xref 130.
# Fig. 2 is rounded to $5bn, its chart reading precision. Three paths are
# identical through 2027Q2, after which the flow-of-new-plans scenarios begin.
raster_y = [367, 362, 353, 345, 319, 291, 277, 247, 227, 209]
raster_paths = [[145, 145], [192, 179.5], [204.5, 208]]
raster_paths[0][0] = 177
origin_y = 383
def read_raster(y):
    return round(((origin_y-y)*250/58)/5)*5
rows = [(f'{2025 + i//4}Q{i%4 +1}', *([read_raster(y)]*3)) for i, y in enumerate(raster_y)]
rows += [
    (f'2027Q{i+3}', *(read_raster(path[i]) for path in raster_paths))
    for i in range(2)
]
write_csv('fed074_figure2_digitized.csv',
          ['quarter', 'inflow_2x_usd_bn_saar', 'inflow_1x_usd_bn_saar', 'inflow_025x_usd_bn_saar'],
          rows)
