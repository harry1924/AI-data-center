"""Audit the two-stage split and preserve the independently reviewed baseline."""
from pathlib import Path
import subprocess
import pandas as pd
from numpy.testing import assert_allclose

ROOT = Path(__file__).resolve().parents[2]
REF = "ddbf9cabeb375bac6a228fda36401dc44538d04f"
def read(filename):
    return pd.read_csv(ROOT / 'data' / filename)

def previous(filename):
    path = f'research/us-gdp-quarterly-forecast/data/{filename}'
    return subprocess.check_output(['git','show',f'{REF}:{path}'], cwd=ROOT)

for filename in ('quarterly.csv','annual.csv','nowcast.csv','nowcast_gdp_sensitivity.csv',
                 'ai_shock_annual.csv','ai_stress_quarterly.csv'):
    assert (ROOT / 'data' / filename).read_bytes() == previous(filename), filename
for filename in ('wealth_response_quarterly.csv','wealth_response_annual.csv'):
    source=(ROOT/'data'/filename).read_bytes().splitlines()
    ai=[line for line in source[1:] if b',ai_basket,' in line]
    assert [source[0],*ai]==previous(filename).splitlines(), filename
p = read('nowcast_trade_replay_summary.csv')
q = read('nowcast_q1_handoff_replay.csv')
w = read('nowcast_q1_handoff_scores.csv')
for component in p.component.unique():
    train_p=p.query('component==@component and period_set=="training_2010_2018"')
    rho=train_p.loc[train_p.q4_rmse_pp.idxmin(),'persistence']
    assert train_p.loc[train_p.training_selected,'persistence'].item()==rho
    candidate=q[q.component.eq(component)]
    assert candidate.training_persistence.eq(rho).all()
    training=candidate[candidate.evaluation_split.eq('training_2010_2018')]
    assert training.q1_forecast.max()<='2018Q4'
    assert candidate.loc[candidate.origin_october.eq('2018-10'),'evaluation_split'].eq('embargo').all()
    evaluation=candidate[candidate.evaluation_split.eq('held_out_2019_2025')]
    assert evaluation.origin_october.min()>='2019-10'
    for label,sample in [('training_2010_2018',training),('held_out_2019_2025',evaluation)]:
        scores=w.query('component==@component and split==@label')
        for result in scores.itertuples():
            errors=sample.trend_saar_pct*(1-result.handoff_weight)+sample.continuation_saar_pct*result.handoff_weight-sample.actual_saar_pct
            assert result.n==len(errors)
            assert_allclose(result.mae_pp,errors.abs().mean(),rtol=0,atol=1e-10)
        if label.startswith('training'):
            selected=scores[scores.handoff_weight.le(.5)].sort_values('mae_pp').iloc[0].handoff_weight
        assert scores.loc[scores.selected,'handoff_weight'].item()==selected
    print(component,rho,selected,len(training),len(evaluation))
print("Frozen GDP and AI8 outputs match the reviewed commit byte for byte.")
