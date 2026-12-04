"""Create SEC filing observations and a non-additive bridge seed.

Download sources as given in the dictionary. Store unmodified responses in
sec_companyfacts/{company}.json. SEC submission metadata verifies the 2026-12-04 Beijing cutoff for
filings with a Dec 4 U.S. filing date.
"""
import csv
from datetime import date, timedelta
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
CUTOFF = '2026-12-04'
CUTOFF_UTC = '2026-12-04T16:00:00'
FLOWS = {
    '现金购置PP&E': {
        'Amazon': 'PaymentsToAcquireProductiveAssets',
        'NVIDIA': 'PaymentsToAcquireProductiveAssets',
        '*': 'PaymentsToAcquirePropertyPlantAndEquipment',
    },
    '新增经营租赁使用权': {'*': 'RightOfUseAssetObtainedInExchangeForOperatingLeaseLiability'},
    '新增融资租赁使用权': {'*': 'RightOfUseAssetObtainedInExchangeForFinanceLeaseLiability'},
    '研发费用': {'*': 'ResearchAndDevelopmentExpense'},
    '经营现金流': {'*': 'NetCashProvidedByUsedInOperatingActivities'},
    '融资租赁本金支付': {'*': 'FinanceLeasePrincipalPayments'},
}
STOCKS = {
    '长债流动部分': 'LongTermDebtCurrent',
    '长债非流动部分': 'LongTermDebtNoncurrent',
    '经营租赁未来支付总额未折现': 'LesseeOperatingLeaseLiabilityPaymentsDue',
    '融资租赁未来支付总额未折现': 'FinanceLeaseLiabilityPaymentsDue',
    '非入账采购义务': 'UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount',
    '采购义务': 'PurchaseObligation',
    '预付及其他流动资产': 'PrepaidExpenseAndOtherAssetsCurrent',
    '库存': 'InventoryNet',
    '现金及现金等价物': 'CashAndCashEquivalentsAtCarryingValue',
    '现金及短期投资总额': 'CashCashEquivalentsAndShortTermInvestments',
    '长债未来12月偿还本金': 'LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths',
    '长债未来第二年本金': 'LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo',
    '长债未来第三年本金': 'LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree',
    '未开租经营租赁未折现': 'LesseeOperatingLeaseLiabilityPaymentsDueNotYetCommenced',
    '未开租融资租赁未折现': 'FinanceLeaseLiabilityPaymentsDueNotYetCommenced',
}
OBS_COLUMNS = [
    'company', 'cik', 'metric', 'us_gaap_tag', 'period_start', 'period_end',
    'filed_date', 'form', 'accession', 'amount_usd', 'filing_index_url',
]
OUT_COLUMNS = [
    'company', 'metric', 'quarter_end_bucket', 'economic_owner', 'project_id',
    'asset_class', 'asset_location', 'fiscal_quarter_start', 'fiscal_quarter_end',
    'observed_global_nominal_usd_bn', 'method', 'current_accession',
    'preceding_accession', 'us_ai_fixed_investment_usd_bn',
    'rule', 'filing_index_url',
]

def source_key(item):
    return item.get('start', ''), item['end']

def quarter_bucket(end):
    return f'{end.year}Q{(end.month - 1) // 3 + 1}'

def observations(tags, tag, acceptance):
    reported = tags.get(tag, {}).get('units', {}).get('USD', [])
    bound = [
        item for item in reported
        if item['end'] >= '2019-01-01'
        and (item['filed'] < CUTOFF or
             (item['filed'] == CUTOFF and acceptance.get(item['accn'], '9999') < CUTOFF_UTC))
        and item['form'] in {'10-K', '10-Q', '10-K/A', '10-Q/A'}
    ]
    latest = {}
    for item in sorted(bound, key=lambda item: (item['filed'], item['accn'])):
        latest[source_key(item)] = item
    return list(latest.values())

def metric_quarters(items):
    """Prefer a directly reported ~3-month duration; otherwise difference YTDs."""
    by_end = {}
    groups = {}
    for item in items:
        if 'start' not in item:
            continue
        groups.setdefault(item['start'], []).append(item)
        num_days = (date.fromisoformat(item['end']) - date.fromisoformat(item['start'])).days + 1
        if 76 <= num_days <= 109:
            by_end[item['end']] = (item, None)
    for group in groups.values():
        group.sort(key=lambda item: item['end'])
        for prior, current in zip(group, group[1:]):
            period = (date.fromisoformat(current['end']) - date.fromisoformat(prior['end'])).days
            if 76 <= period <= 109:
                by_end.setdefault(current['end'], (current, prior))
    return by_end

with (
    open(ROOT / 'sec_observations.csv', 'w', newline='') as facts,
    open(ROOT / 'company_bridge_quarterly.csv', 'w', newline='') as bridge
):
    factout = csv.writer(facts)
    factout.writerow(OBS_COLUMNS)
    out = csv.writer(bridge)
    out.writerow(OUT_COLUMNS)
    for raw in sorted((ROOT / 'sec_companyfacts').glob('*.json')):
        company = raw.stem
        data = json.loads(raw.read_text())
        tags = data['facts']['us-gaap']
        cik = data['cik']
        submissions = json.loads((ROOT / 'sec_submissions' / raw.name).read_text())['filings']['recent']
        acceptance = dict(zip(submissions['accessionNumber'], submissions['acceptanceDateTime']))

        def filing_url(accession):
            return f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-", "")}/{accession}-index.html'

        for metric, spec in FLOWS.items():
            tag = spec.get(company, spec['*'] if '*' in spec else None)
            items = observations(tags, tag, acceptance)
            for item in items:
                factout.writerow((company, cik, metric, tag, *source_key(item),
                    item['filed'], item['form'], item['accn'], item['val'], filing_url(item['accn'])))
            quarters = metric_quarters(items)
            for end, (item, prior) in sorted(quarters.items()):
                quarter_start = item['start'] if prior is None else (
                    date.fromisoformat(prior['end']) + timedelta(days=1)).isoformat()
                value = item['val'] if prior is None else item['val'] - prior['val']
                rule = {
                    '现金购置PP&E': '核对资产验收与所有权、AI用途及美国所在地后才进入固定投资。净额或广义支出标签保留原样。',
                    '新增经营租赁使用权': '核对开发商新增实物投资。现有资产租赁、重分类及续租剔除。',
                    '新增融资租赁使用权': '仅首次取得新增资产的经济所有权可入表。去重卖方及承租方。',
                    '研发费用': '待核对境内研发、资本化口径、AI占比及外包重复。费用总额不直接计入。',
                    '经营现金流': '信用分析底表。已包含的租金、采购和能源付款不再从现金流扣减。',
                    '融资租赁本金支付': '融资现金流本金历史实付。若与财务表资金使用额重合只记一次。',
                }[metric]
                out.writerow((company, metric, quarter_bucket(date.fromisoformat(end)),
                    '', '', '', '集团全球/待分配', quarter_start, end, round(value / 1e9, 6),
                    '直接披露' if prior is None else '同财年累计差',
                    item['accn'], '' if prior is None else prior['accn'], '', rule,
                    filing_url(item['accn'])))

        for metric, tag in STOCKS.items():
            items = observations(tags, tag, acceptance)
            for item in items:
                factout.writerow((company, cik, metric, tag, *source_key(item),
                    item['filed'], item['form'], item['accn'], item['val'], filing_url(item['accn'])))
