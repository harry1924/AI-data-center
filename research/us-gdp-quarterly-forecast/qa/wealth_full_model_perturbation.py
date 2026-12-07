"""Perturb one parameter file in two scratch copies and rerun both modules."""
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import run
import csv
import json
import os
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]

def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def observations(root):
    c=next(r for r in read(root/'data/estimated_coefficients.csv') if r['component']=='services')
    w={(r['quarter'],r['scenario']):r for r in read(root/'data/ai_wealth_paths.csv')}
    y={(r['year'],r['scenario']):r for r in read(root/'data/annual.csv')}
    q={(r['quarter'],r['scenario']):r for r in read(root/'data/quarterly.csv')}
    return dict(services_fit_intercept=float(c['intercept']),
        wealth_2022q4_ai_bn=float(w['2022Q4','base']['wealth_ai_saar_bn']),
        wealth_2026q3_all_bn=float(w['2026Q3','base']['wealth_all_saar_bn']),
        wealth_2027q2_ai_bn=float(w['2027Q2','base']['wealth_ai_saar_bn']),
        gdp_2027_pct=float(y['2027','base']['gdp_calendar_pct']),
        q4_nowcast_pct=float(q['2026Q4','base']['gdp_qoq_saar_pct']))

def main():
    baseline=observations(ROOT)
    results=[dict(test='baseline',**baseline)]
    with TemporaryDirectory() as tmp:
        repo=Path(tmp)
        for name in ('ai-wealth-effect','ai-capex-us-impact'):
            (repo/name).symlink_to(ROOT.parent/name,target_is_directory=True)
        for label,mapping in [('mpc_plus_20pct',{'mpc':.018}),
                              ('lag_first_two_swapped',{'weights':[.13,.08,.18,.22,.22,.17]})]:
            mirror=repo/label
            shutil.copytree(ROOT,mirror,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            p=mirror/'data/wealth_calibration.json'
            cfg=json.loads(p.read_text())
            cfg['center'].update(mapping)
            p.write_text(json.dumps(cfg))
            env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','PYTHONDONTWRITEBYTECODE':'1'}
            for command in ('scripts/build_ai_wealth_paths.py','scripts/forecast.py'):
                run([sys.executable,command],check=True,cwd=mirror,env=env,capture_output=True,text=True)
            observed=observations(mirror)
            for field in baseline:
                if field=='q4_nowcast_pct':
                    assert abs(observed[field]-baseline[field])<1e-10
                else:
                    assert abs(observed[field]-baseline[field])>1e-8,(label,field)
            results.append(dict(test=label,**observed))
    with (ROOT/'data/wealth_config_full_model_perturbation.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(results[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(results)
    for row in results:print(row)
    print('Historic wealth, consumption estimation and forecast all respond to both perturbations; Q4 fixed bridge is invariant.')

if __name__=='__main__':
    main()
