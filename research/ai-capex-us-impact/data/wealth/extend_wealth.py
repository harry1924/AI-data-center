"""Estimate foreign equity proxy and compound three mutually exclusive stock shocks."""
from itertools import product

import numpy as np
import pandas as pd

from estimate_wealth import RAW, ROOT, DOMESTIC_FUNDS, matrix, z1

SHC_TOTAL = 15232.0
SHC_COMMON = 12471.0
DIRECT = ['家庭直接上市公司', '家庭直接持有基金穿透']
MPC_GRID = {
    .01: 'Poterba（2000）首年区间下端，模型作为长期目标的压力设定',
    .02: 'Poterba（2000）首年区间上端，模型作为长期目标的压力设定',
    .032: 'Chodorow-Reich等（2021）股票财富年消费锚',
    .04: '上端压力设定',
}
LAGS = np.array([.20, .30, .30, .20])


def overseas_exposure():
    official = pd.read_csv(RAW / 'fwtw_equity_2026Q2.csv')
    equity = matrix(official, 'Corporate Equity')
    mutual = matrix(official, 'Mutual Fund Shares')
    capital = np.array([mutual.loc['Total', 'Mutual Funds'],
                        equity.loc['Total', 'ETFs'],
                        equity.loc['Total', 'Closed-End Funds'],
                        equity.loc['Total', 'Interval and Tender Offer Funds']])
    holdings = equity.reindex(index=DOMESTIC_FUNDS, columns=DOMESTIC_FUNDS, fill_value=0)
    holdings['Mutual Funds'] = mutual['Mutual Funds'].reindex(DOMESTIC_FUNDS, fill_value=0)
    recursion = holdings.to_numpy() / capital[:, None]
    fwtw_foreign = equity['Rest of World']
    share = np.linalg.solve(np.eye(len(capital)) - recursion,
                            fwtw_foreign.loc[DOMESTIC_FUNDS].to_numpy() / capital)
    assert max(abs(np.linalg.eigvals(recursion))) < 1
    assert np.all((share >= 0) & (share <= 1))

    def via_closed_funds_and_etfs(holder):
        return equity.loc[holder, DOMESTIC_FUNDS[1:]].to_numpy() @ share[1:]

    claims_2025 = z1('S1M_e_b', '2025')['LM153064105'] + z1('F522_1_s', '2025')['LM153064205']
    nonprofit_share = z1('S15_b', '2025')['LM163064005'] / claims_2025
    households = 1 - nonprofit_share
    amounts = {
        DIRECT[0]: fwtw_foreign['Households'] * households,
        DIRECT[1]: households * (mutual.loc['Households', 'Mutual Funds'] * share[0] +
                                 via_closed_funds_and_etfs('Households')),
    }
    providers = {
        '人寿保险独立账户': ('Life Ins.', 'S1281_2_s', 'LM543064185', 'LM543064385'),
        '私营DC养老金': ('Pensions', 'S129s2_1_s', 'LM573064133', 'LM573064255'),
        '联邦DC养老金': ('Pensions', 'S129s2_2_s', 'LM343064125', None),
        '州和地方DC养老金': ('Pensions', 'S129s2_3_s', None, 'LM223064255'),
    }
    for path, (holder, stem, direct_code, mutual_code) in providers.items():
        balance = z1(stem)
        direct_equity = balance[direct_code] if direct_code else 0
        mutual_shares = balance[mutual_code] if mutual_code else 0
        equity_foreign_share = (fwtw_foreign[holder] +
                                via_closed_funds_and_etfs(holder)) / equity.loc[holder, 'Total']
        amounts[path] = direct_equity * equity_foreign_share + mutual_shares * share[0]
    amounts['家庭海外权益合计'] = sum(amounts.values())
    assert amounts['家庭海外权益合计'] <= fwtw_foreign['Total']
    claims = pd.Series(amounts, name='海外注册股权及基金')
    listed_proxy = claims * SHC_COMMON / SHC_TOTAL
    pd.DataFrame({'海外注册股权及基金': claims, '海外普通股代理': listed_proxy}).to_csv(
        ROOT / 'overseas_exposure_2026Q2.csv', index_label='渠道')
    return listed_proxy, float(fwtw_foreign['Total'])


def historical():
    series_names = {
        'BOGZ1LM153064475Q': '家庭及非营利总股权',
        'BOGZ1LM153064175Q': '家庭及非营利间接股权',
    }
    raw = pd.concat([
        pd.read_csv(RAW / f'{series}.csv').set_index('observation_date')[series].rename(name)
        for series, name in series_names.items()
    ], axis=1).loc['1952-01-01':'2026-04-01']/1000
    raw['家庭及非营利直接股权'] = raw['家庭及非营利总股权'] - raw['家庭及非营利间接股权']
    weights = pd.read_csv(ROOT / 'dfa_income_equity_weights.csv')
    weights = weights.loc[weights['收入组'].eq('收入最高20%')].copy()
    weights.index = pd.PeriodIndex(weights['Date'].str.replace(':',''), freq='Q').to_timestamp().strftime('%Y-%m-%d')
    raw['DFA最高收入20%直接持仓权重'] = weights['直接配置权重基础']
    raw['DFA最高收入20%间接持仓权重'] = weights['间接配置权重基础']
    assert raw['家庭及非营利总股权'].notna().all()
    assert np.isclose(raw.iloc[-1]['家庭及非营利总股权'], z1('S1M_e_b')['LM153064475'], atol=.05)
    raw.to_csv(ROOT / 'wealth_observed_history.csv', index_label='季度起始日')


def scenario_grid(overseas):
    # Equity holdings are valued at quarter end. Full deterministic grid.
    domestic_all = pd.read_csv(ROOT / 'exposure_2026Q2.csv').query('`估计方法` == "比例分配"')
    raw = domestic_all.set_index('穿透渠道')['名义十亿美元']
    domestic_total = raw['家庭权益敞口合计']
    domestic_direct = raw.loc[DIRECT].sum()
    overseas_total = overseas['家庭海外权益合计']
    overseas_direct = overseas.loc[DIRECT].sum()
    groups = pd.read_csv(ROOT / 'wealth_groups_2026Q2.csv').set_index('收入组')

    def divide(direct, total):
        return (groups['直接配置权重基础'] * direct +
                groups['间接配置权重基础'] * (total-direct)).to_numpy()

    domestic = divide(domestic_direct, domestic_total)
    foreign = divide(overseas_direct, overseas_total)
    heterogeneity = groups['异质性总财富系数'].to_numpy()
    base_exposure = domestic + foreign
    base_mpc = np.dot(base_exposure, heterogeneity) / base_exposure.sum()
    rows = []
    quarter_rows = []
    exposure_rows = []
    for ai_share in (.15, .25, .35):
        claims = np.vstack([domestic * ai_share, domestic * (1-ai_share), foreign]).T
        assert np.allclose(claims.sum(axis=1), domestic + foreign)
        for k, segment in enumerate(groups.index):
            exposure_rows.append([ai_share, segment, *claims[k], claims[k].sum()])
        for mpc, (ai, other, abroad) in product(MPC_GRID, product([0., .10, .20, .30], repeat=3)):
            gap = -(claims @ np.array([ai, other, abroad]))
            annual_group_mpc = mpc * heterogeneity / base_mpc
            quarter_full = np.dot(annual_group_mpc / 4, gap)
            # The same price level gap persists for four quarters. It then
            # recovers in full, with consumption still responding to prior gaps.
            level_path = np.r_[np.full(4, quarter_full), np.zeros(4)]
            spent = np.convolve(level_path, LAGS)[:8]
            assert np.isclose(whole := spent.sum(), 4 * quarter_full)
            assert np.isclose(spent[3], quarter_full)
            assert np.isclose(spent[-1], 0)
            if ai == other:
                assert np.allclose(gap, -domestic * ai - foreign * abroad)
            implied_market_gap = ai_share * ai + (1-ai_share) * other
            rows.append([ai_share, mpc, ai, other, abroad, implied_market_gap,
                         gap.sum(), quarter_full, spent[:4].sum(), spent[4:].sum(), whole])
            quarter_rows += [[ai_share, mpc, ai, other, abroad, q+1, level_path[q], spent[q]]
                             for q in range(len(spent))]
    names = ['AI敞口份额','年财富MPC','AI股价跌幅','其他美国股价跌幅','海外股价跌幅']
    pd.DataFrame(rows, columns=names+['美国股票组合隐含跌幅','家庭财富缺口 名义十亿美元',
        '满传导季度消费缺口 名义十亿美元','首年消费缺口 名义十亿美元',
        '恢复年消费缺口 名义十亿美元','两年累计消费缺口 名义十亿美元']).to_csv(
        ROOT / 'wealth_sensitivity_exclusive_assets.csv', index=False)
    pd.DataFrame(quarter_rows, columns=names+['序号季度','同期无时滞消费流量 名义十亿美元',
        '有滞后消费流量 名义十亿美元']).to_csv(ROOT / 'wealth_sensitivity_quarters.csv', index=False)
    pd.DataFrame(exposure_rows, columns=['AI敞口份额','收入组','AI敞口','美国其他敞口','海外普通股敞口',
        '合计敞口']).to_csv(ROOT / 'wealth_exclusive_asset_exposures.csv', index=False)
    pd.Series(MPC_GRID, name='适用').to_csv(ROOT / 'wealth_mpc_grid.csv', index_label='年消费系数')


if __name__ == '__main__':
    historical()
    abroad, foreign_total = overseas_exposure()
    scenario_grid(abroad)
    print(abroad.to_string())
    print(f'2026Q2 all US holdings of foreign equity and fund claims: {foreign_total:,.1f} USD bn')
