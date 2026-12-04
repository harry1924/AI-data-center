"""One command to regenerate the frozen study without network access."""
from pathlib import Path
from subprocess import run
import os
import sys

ROOT = Path(__file__).resolve().parent
STEPS = (
    ('equity_rebuild', 'build_equity_inputs.py'),
    ('mpc_sources', 'scripts/reproduce_mpc_evidence.py'),
    ('mpc_backtest', 'scripts/mpc_backtest.py'),
    ('pce_import_replay', 'scripts/pce_import_shares.py'),
    ('model_results', 'scripts/model.py'),
    ('backtest', 'scripts/backtest.py'),
    ('capex_reconnect', 'scripts/capex_reconnect.py'),
    ('deliverables', 'scripts/deliverables.py'),
    ('core_verification', 'scripts/verify.py'),
    ('independent_model', 'scripts/independent_model.py'),
)

if __name__ == '__main__':
    env = {**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','PYTHONDONTWRITEBYTECODE':'1'}
    for label, command in STEPS:
        print(command, flush=True)
        with (ROOT/'qa'/f'{label}.log').open('w', encoding='utf-8') as log:
            result = run([sys.executable,command, *(['.'] if label == 'independent_model' else [])], cwd=ROOT, env=env, stdout=log, stderr=log)
        if result.returncode:
            sys.exit(f'{command} exited {result.returncode}; see qa/{label}.log')
