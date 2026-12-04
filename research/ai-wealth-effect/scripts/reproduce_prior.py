"""Unpack and run the exact legacy snapshot in a temporary directory."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import math

ROOT=Path(__file__).resolve().parents[1]

def unpack(target):
    snap=json.loads((ROOT/'review_inputs/prior_estimate_snapshot.json').read_text())
    for obj in snap['files']:
        rel=Path(obj['path'])
        if rel.is_absolute() or '..' in rel.parts:
            raise ValueError(rel)
        dest=target/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(obj['text'])

def reproduce(target):
    unpack(target)
    run=subprocess.run([sys.executable,str(target/'work/wealth_sensitivity_explainer.py')],
                       cwd=target,check=True,capture_output=True,text=True)
    actual=json.loads(run.stdout)['base']
    for key,value,tol in [
        ('q3_2026_growth_contribution_saar_pp',.1551426047677711,1e-12),
        ('annual_2026_growth_contribution_accounting_pp',.17732564068356724,1e-12),
        ('q3_2026_gdp_level_support_pct',.5138835,2e-6),
    ]:
        assert math.isclose(actual[key],value,rel_tol=0,abs_tol=tol),(key,actual[key],value)
        print(key, f'{actual[key]:.12f}', 'PASS')
    return actual

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reproduce(Path(tmp))
