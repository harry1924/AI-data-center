"""Cross-check GDP scenario levels using audited consumption flow differences."""
from pathlib import Path
import sys
import pandas as pd
from numpy.testing import assert_allclose

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from forecast import aipaths, build, gdp_data, policies, wealth_history

flows=pd.read_csv(ROOT/'data/wealth_response_quarterly.csv')
ai=flows[flows.scope.eq('ai_basket')].set_index(['quarter','price_shock_pct'])
paths=aipaths()
policy=[row for row in policies() if row['scenario']=='base']
scenarios=list(flows.scenario.unique())
for row in flows.itertuples():
    existing=paths[row.quarter,'base']
    ai_delta=ai.loc[row.quarter,row.price_shock_pct].wealth_pce_gross_change_saar_bn
    paths[row.quarter,row.scenario]={
        **existing,
        'wealth_ai_saar_bn':existing['wealth_ai_saar_bn']+ai_delta,
        'wealth_all_saar_bn':existing['wealth_all_saar_bn']+row.wealth_pce_gross_change_saar_bn,
    }
results,*_=build(gdp_data(),paths,wealth_history(),scenarios=tuple(scenarios),
                 policy_rows=[dict(row,scenario=name) for name in scenarios for row in policy],
                 forecast_only=True,save_inputs=False)
published=flows.set_index(['quarter','scenario'])
test=pd.DataFrame(results).set_index(['quarter','scenario'])
for column in ['gdp_level_bn','gdp_qoq_saar_pct']:
    assert_allclose(test[column],published.loc[test.index,column],rtol=0,atol=1e-9)
print(f'{len(scenarios)} GDP paths, {len(test)} quarterly results reconstructed from independently audited consumption-flow differences.')
