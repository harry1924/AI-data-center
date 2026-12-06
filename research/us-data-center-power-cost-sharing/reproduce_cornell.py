"""Recreate the author margins and two project-weighted joint estimates.

Run: python reproduce_cornell.py WORK_DIR [--download]
Public source: PEESEgroup/Data-Center-Equality, MIT license.
Outputs use USD million. Read the methodology in evidence.md before using them.
"""
import argparse
from pathlib import Path
import urllib.request

import numpy as np
import pandas as pd

REF = '4392a722c702fdf5a7256ac76d613acad7dde361'
BASE = f'https://raw.githubusercontent.com/PEESEgroup/Data-Center-Equality/{REF}'
REGIONS = ('CAISO', 'ERCOT', 'MISO', 'PJM')
CLASSES = ('residential', 'data_center', 'other_ci')
ZONE_ALIASES = dict(zip(
    ('LRZ 1', 'LRZ 2,7', 'LRZ 3,5', 'LRZ 6', 'LRZ 8,9,10', 'EKPC'),
    ('MISO_LRZ1', 'MISO_LRZ2_7', 'MISO_LRZ3_5', 'MISO_LRZ6', 'MISO_LRZ8_9_10', 'EKPC PJM'),
))


def read_inputs(directory, region, download):
    sources = {
        f'{region}_projects.xlsx': f'load_and_costs/{region}/03_projects.xlsx',
        f'{region}_attribution.csv': f'results/sankey/{region}_attribution.csv',
        f'{region}_allocation.csv': f'results/sankey/{region}_allocation.csv',
    }
    if download:
        for filename, path in sources.items():
            with urllib.request.urlopen(f'{BASE}/{path}', timeout=30) as remote:
                (directory / filename).write_bytes(remote.read())
    attr = pd.read_csv(directory / f'{region}_attribution.csv')
    alloc = pd.read_csv(directory / f'{region}_allocation.csv')
    projects = pd.read_excel(
        directory / f'{region}_projects.xlsx',
        sheet_name=['Table1_Responsibility', 'Table2_ShareRatio'],
    )
    return attr, alloc, *projects.values()


def class_ratios(margins, zones):
    table = margins.set_index('Zone').reindex(zones)
    residential = table.RU_ratio.fillna(0).to_numpy()
    data_center = table.DC_ratio.fillna(0).to_numpy()
    return np.array([residential, data_center, np.maximum(1-residential-data_center, 0)]).T


def normalize_rows(weights):
    totals = weights.sum(axis=1, keepdims=True)
    return weights / np.where(totals == 0, 1, totals)


def output(directory, download):
    margins, bridges = [], []
    for region in REGIONS:
        attr, alloc, responsibility, payment = read_inputs(directory, region, download)
        zones = attr.Zone.drop_duplicates().tolist()
        cols = [ZONE_ALIASES.get(zone, zone) for zone in zones]
        cost = next(col for col in responsibility.columns if 'Cost' in col and '$M' in col)
        key = list(responsibility.columns[:3])
        assert responsibility[key + ['Year']].equals(payment[key + ['Year']])
        keep = responsibility.Year <= 2025
        raw_weights = responsibility[keep].reindex(columns=cols).fillna(0).to_numpy()
        if raw_weights.sum(axis=1).mean() > 10:
            raw_weights *= 0.01
        for year in sorted(attr.Year.unique()):
            a, b = attr[attr.Year == year], alloc[alloc.Year == year]
            ar, br = class_ratios(a, zones), class_ratios(b, zones)
            y1, y2 = responsibility[responsibility.Year == year], payment[payment.Year == year]
            yearly_cost = pd.to_numeric(y1[cost], errors='coerce').fillna(0).to_numpy()
            left = raw_weights[responsibility.loc[keep, 'Year'].to_numpy() == year]
            right = normalize_rows(y2.reindex(columns=cols).fillna(0).to_numpy())
            # Both scenarios assume each project's destination class shares are independent of its
            # source class conditional on the responsibility/destination zones.
            # The first preserves tracked responsibility shares at source. The second applies
            # the original author's Sankey normalization in both source and destination zones.
            cross = (left * yearly_cost[:, None]).T @ right
            author_cross = (normalize_rows(left) * yearly_cost[:, None]).T @ right
            joint = ar.T @ cross @ br
            author_joint = ar.T @ author_cross @ br
            for i, group in enumerate(CLASSES):
                prefix = ('RU', 'DC', 'Other')[i]
                margins.append([year, region, group, a[f'{prefix}_attr'].sum(),
                                b[f'{prefix}_alloc'].sum(), (author_cross @ br).sum(axis=0)[i],
                                a.Zone_amount.sum(), b.Zone_amount.sum()])
                for j, payer in enumerate(CLASSES):
                    bridges.append([year, region, group, payer, joint[i,j], author_joint[i,j]])
            assert np.isclose(a[['RU_attr','DC_attr','Other_attr']].to_numpy().sum(), a.Zone_amount.sum())
            assert np.isclose(b[['RU_alloc','DC_alloc','Other_alloc']].to_numpy().sum(), b.Zone_amount.sum())
    margin_cols = ['year','grid','class','raw_attribution_usd_m','raw_allocation_usd_m',
                   'author_sankey_display_allocation_usd_m','attribution_sample_usd_m',
                   'allocation_sample_usd_m']
    joint_cols = ['year','grid','source_class','payer_class','tracked_source_usd_m','normalized_source_usd_m']
    pd.DataFrame(margins, columns=margin_cols).to_csv(directory/'cornell_margins.csv', index=False, float_format='%.8f')
    pd.DataFrame(bridges, columns=joint_cols).to_csv(directory/'cornell_joint_sensitivity.csv', index=False, float_format='%.8f')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work_dir', type=Path)
    parser.add_argument('--download', action='store_true')
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    output(args.work_dir, args.download)
