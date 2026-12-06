"""Rebuild forecasts, independent checks, and editable charts from frozen inputs."""
from pathlib import Path
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
STEPS=(
  ('external_forecasts','scripts/external_forecasts.py'),
  ('realtime_backtest','scripts/realtime_backtest.py'),
  ('nowcast_replay','scripts/nowcast.py'),
  ('ai_wealth_replay','scripts/build_ai_wealth_paths.py'),
  ('housing_module_replay','scripts/housing_wealth.py'),
  ('forecast_replay','scripts/forecast.py'),
  ('q4_reassessment','scripts/q4_reassessment.py'),
  ('r4_external_nowcast','scripts/r4_external_nowcast.py'),
  ('investor_stress_replay','scripts/investor_stress.py'),
  ('transmission_replay','scripts/transmission_amounts.py'),
  ('independent_sources','qa/check_sources.py'),
  ('independent_arithmetic','qa/check_arithmetic.py'),
  ('independent_backtest','qa/check_backtest.py'),
  ('nowcast_checks','qa/check_nowcast.py'),
  ('housing_checks','qa/check_housing.py'),
  ('wealth_history_charts','scripts/wealth_history_charts.py'),
  ('wealth_response','scripts/wealth_response.py'),
  ('chart_delivery','scripts/chart_delivery.py'),
)
if __name__=='__main__':
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','PYTHONDONTWRITEBYTECODE':'1'}
    for log,script in STEPS:
        print(script,flush=True)
        with (ROOT/'qa'/f'{log}.log').open('w',encoding='utf-8') as out:
            command=[sys.executable,script]
            if log in ('independent_sources','independent_arithmetic','independent_backtest'):
                command.append(str(ROOT))
            result=subprocess.run(command,cwd=ROOT,env=env,stdout=out,stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f'{script}: see qa/{log}.log')
