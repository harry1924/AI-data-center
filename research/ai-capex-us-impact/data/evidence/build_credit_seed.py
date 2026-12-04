"""Output SEC cash bridge. No cash use or unavailable maturity is set to zero."""
from pathlib import Path
import pandas as pd

root = Path(__file__).resolve().parent
bridge = pd.read_csv(root / 'company_bridge_quarterly.csv')
filings = pd.read_csv(root / 'sec_observations.csv')
latest_period = bridge[bridge['metric'].eq('现金购置PP&E')].groupby('company')[
    'fiscal_quarter_end'
].max().to_dict()
bridge = bridge.loc[
    bridge['fiscal_quarter_end'].eq(bridge['company'].map(latest_period))
]
filings = filings.loc[
    filings['period_end'].eq(filings['company'].map(latest_period))
    & filings['period_start'].isna()
].copy()
filings['amount_usd_bn'] = filings['amount_usd'] / 1e9
flows = bridge.pivot(
    index=['company', 'fiscal_quarter_end'], columns='metric', values='observed_global_nominal_usd_bn'
)
stocks = filings.pivot(index='company', columns='metric', values='amount_usd_bn')
out = flows.reset_index().join(stocks, on='company')
out['经营现金流减现金资本开支'] = out['经营现金流'] - out['现金购置PP&E']
out['再扣融资租赁本金后的已观测余额'] = out['经营现金流减现金资本开支'] - out['融资租赁本金支付']
out['未来净资金缺口_未识别'] = pd.NA
out['含义'] = '全球集团历史现金流快照。扣除明确属于融资现金流的租赁本金，不重复扣除经营现金流中的经营租赁付款、利息、能源与采购。实际到期再融资、流动性下限、未开租与或有担保、现金可调拨性另行核对。'
out.to_csv(root / 'credit_latest_seed.csv', index=False)
