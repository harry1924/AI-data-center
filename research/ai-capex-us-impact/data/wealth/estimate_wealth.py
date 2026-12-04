"""Reconstruct household investable public US equity, 2026Q2 Z.1 and DFA."""
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RAW = ROOT / 'raw'
PERIOD = '2026Q2'
DOMESTIC_FUNDS = ['Mutual Funds', 'ETFs', 'Closed-End Funds', 'Interval and Tender Offer Funds']


def z1(stem, period='2026:Q2'):
    table = pd.read_html(RAW / f'{stem}.html', flavor='lxml')[0]
    return table.set_index('Series')[period].dropna().astype(float)


def matrix(fwtw, instrument):
    selected = fwtw.loc[fwtw['Instrument Name'] == instrument]
    return selected.pivot(index='Holder Name', columns='Issuer Name', values='Level').fillna(0) / 1000


def run():
    fwtw = pd.read_csv(RAW / 'fwtw_equity_2026Q2.csv')
    equity = matrix(fwtw, 'Corporate Equity')
    mutual = matrix(fwtw, 'Mutual Fund Shares')
    equity_issuance = z1('F51_1_s')
    # Broad-market scenario targets domestic listed corporations at the terminal tier.
    public_codes = {
        'Nonfin Corp Bus': 'LM103164115', 'GSE and Agency': None,
        'Business Development Companies': 'LM453164113',
        'Other Fin. Bus.': 'LM503164115', 'PC Ins.': 'LM513164113',
        'Life Ins.': 'LM543164113', 'Mortgage REITs': 'LM643164113',
        'Broker/Dealers': 'LM663164113', 'Holding Companies': 'LM733164113',
        'US-Chartered': 'LM763164113',
    }

    claims_2025 = z1('S1M_e_b', '2025')['LM153064105'] + z1('F522_1_s', '2025')['LM153064205']
    np_fraction = z1('S15_b', '2025')['LM163064005'] / claims_2025
    assert np.isclose(np_fraction + z1('S14_b', '2025')['LM193064105'] / claims_2025, 1, atol=1e-5)
    ext_sectors = {
        '人寿保险独立账户': ('Life Ins.', 'S1281_2_s', 'LM543064185', 'LM543064385'),
        '私营DC养老金': ('Pensions', 'S129s2_1_s', 'LM573064133', 'LM573064255'),
        '联邦DC养老金': ('Pensions', 'S129s2_2_s', 'LM343064125', None),
        '州和地方DC养老金': ('Pensions', 'S129s2_3_s', None, 'LM223064255'),
    }
    capital = np.array([mutual.loc['Total', 'Mutual Funds'],
                        equity.loc['Total', 'ETFs'],
                        equity.loc['Total', 'Closed-End Funds'],
                        equity.loc['Total', 'Interval and Tender Offer Funds']])
    holdings = equity.reindex(index=DOMESTIC_FUNDS, columns=DOMESTIC_FUNDS, fill_value=0)
    holdings['Mutual Funds'] = mutual['Mutual Funds'].reindex(DOMESTIC_FUNDS, fill_value=0)
    recursion = holdings.to_numpy() / capital[:, None]
    assert max(abs(np.linalg.eigvals(recursion))) < 1

    # FWTW proportional allocations cannot identify the actual buyers of private
    # securities. Compare proportional, eligible holders, and all private at households.
    rows = []
    for method in ('比例分配', '私股限合格部门', '私股集中家庭部门'):
        public = {}
        for issuer, code in public_codes.items():
            issuance = equity.loc['Total', issuer]
            listed = equity_issuance[code] if code else 0
            fraction = min(1, listed / issuance)
            h = equity[issuer].drop('Total')
            if method == '比例分配':
                public[issuer] = fraction * h
                continue
            eligible = (['Households'] if method == '私股集中家庭部门' else
                        ['Households', 'Nonfin Corp Bus', 'Pensions', 'Life Ins.',
                         'PC Ins.', 'Hedge Funds', 'US-Chartered', 'Broker/Dealers',
                         'Private Debt Funds', 'Business Development Companies',
                         'Interval and Tender Offer Funds'])
            private = min(issuance - listed, h.loc[eligible].sum())
            private_holdings = pd.Series(0., index=h.index)
            private_holdings.loc[eligible] = h.loc[eligible] * private / h.loc[eligible].sum()
            remaining_private = issuance - listed - private
            remainder = h - private_holdings
            if remainder.sum() > 1e-8:
                remainder *= max(0, 1 - remaining_private / remainder.sum())
            public[issuer] = remainder
        public = pd.DataFrame(public).sum(axis='columns')
        assert np.isclose(public.sum(), sum(equity_issuance[c] for c in public_codes.values() if c), atol=.5)
        fund_share = np.linalg.solve(np.eye(len(capital)) - recursion,
                                     public.loc[DOMESTIC_FUNDS].to_numpy() / capital)
        assert np.all((fund_share >= 0) & (fund_share <= 1))
        fund_exposure = lambda holder: equity.loc[holder, DOMESTIC_FUNDS[1:]].to_numpy() @ fund_share[1:]
        hh_factor = 1 - np_fraction
        entries = {
            '家庭直接上市公司': public['Households'] * hh_factor,
            '家庭直接持有基金穿透': hh_factor * (fund_exposure('Households') +
                mutual.loc['Households', 'Mutual Funds'] * fund_share[0]),
        }
        for label, (holder, stem, direct_code, mutual_code) in ext_sectors.items():
            balance = z1(stem)
            actual_direct = balance[direct_code] if direct_code else 0
            actual_mf = balance[mutual_code] if mutual_code else 0
            equity_share = (public[holder] + fund_exposure(holder)) / equity.loc[holder, 'Total']
            entries[label] = actual_direct * equity_share + actual_mf * fund_share[0]
        for label, amount in entries.items():
            rows.append([method, label, amount])
        rows.append([method, '家庭权益敞口合计', sum(entries.values())])

    exposure = pd.DataFrame(rows, columns=['估计方法','穿透渠道','名义十亿美元'])
    exposure.to_csv(ROOT / 'exposure_2026Q2.csv', index=False)
    midpoint = exposure.loc[(exposure['估计方法'] == '比例分配') &
                            (exposure['穿透渠道'] == '家庭权益敞口合计'), '名义十亿美元'].iloc[0]

    with ZipFile(RAW / 'dfa.zip') as archive:
        data = pd.read_csv(archive.open('dfa-income-levels-detail.csv'))
    data = data.loc[data.Date <= '2026:Q2'].copy()
    data['收入组'] = np.where(data.Category.isin(['pct99to100','pct80to99']), '收入最高20%', '其余80%')
    data['直接配置权重基础'] = data['Corporate equities and mutual fund shares']
    data['间接配置权重基础'] = data['DC pension entitlements'] + data['Annuities']
    groups = data.groupby(['Date','收入组'])[['直接配置权重基础','间接配置权重基础']].sum()
    weights = groups / groups.groupby(level='Date').transform('sum')
    weights.to_csv(ROOT / 'dfa_income_equity_weights.csv')
    current = weights.loc['2026:Q2'].copy()
    central = exposure.query('`估计方法` == "比例分配"')
    direct = central.iloc[:2]['名义十亿美元'].sum()
    current['敞口 名义十亿美元'] = current['直接配置权重基础'] * direct + current['间接配置权重基础'] * (midpoint - direct)
    assert np.isclose(current['敞口 名义十亿美元'].sum(), midpoint)
    proxy = pd.Series({'收入最高20%': .008, '其余80%': .075})
    raw_mpc = (current['敞口 名义十亿美元'] * proxy).sum() / midpoint
    current['异质性总财富系数'] = proxy
    current['股票财富年度MPC 标准化到0.032'] = proxy * .032 / raw_mpc
    current['季度完全传导MPC'] = current['股票财富年度MPC 标准化到0.032'] / 4
    current.to_csv(ROOT / 'wealth_groups_2026Q2.csv')
    print(exposure.to_string(index=False))
    print(current.to_string())
    print(f'Nonprofit share proxy {np_fraction:.2%}; recursive fund maximum abs eigenvalue {max(abs(np.linalg.eigvals(recursion))):.3f}')


if __name__ == '__main__':
    run()
