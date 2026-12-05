"""Check GDP shock path outputs against levels and independent difference identities."""
import argparse
from math import fsum, isclose
from pathlib import Path

from check_annual import read


def near(a, b, label, tol=1e-9):
    assert isclose(float(a), float(b), abs_tol=tol, rel_tol=1e-12), (label, a, b)


def ix(rows, time, scenario):
    table = {(row[time], row[scenario]): row for row in rows}
    assert len(table) == len(rows)
    return table


def compare_scenarios(rows, keys, time, growth, baseline='B'):
    scenario, real, level = keys
    panel = ix(rows, time, scenario)
    by_time = sorted({row[time] for row in rows})
    outcomes = {}
    for t in by_time:
        r = {case: panel[t, case] for case in ('B','I','W','IW')}
        def val(case, name):
            return float(r[case][name])
        for case in r:
            if 'gdp_growth_diff_pp' in r[case]:
                near(val(case, 'gdp_growth_diff_pp'), val(case,growth)-val(baseline,growth),
                     (t,case,'growth difference'))
            if 'gdp_level_diff_pct' in r[case]:
                near(val(case,'gdp_level_diff_pct'),100*(val(case,level)/val(baseline,level)-1),
                     (t,case,'level gap'))
        outcomes[t] = {case: (val(case,growth), val(case,real), val(case,level)) for case in r}
    return outcomes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('quarter', type=Path)
    p.add_argument('annual', type=Path)
    p.add_argument('--bridge', type=Path, required=True)
    p.add_argument('--investments', type=Path, required=True)
    p.add_argument('--shapley', type=Path, nargs=2, required=True)
    p.add_argument('--keys', nargs=3, default=['scenario','ai_real_bn','gdp_level_bn'])
    args = p.parse_args()
    inv = ix(read(args.investments), 'quarter', 'scenario')
    quarter = read(args.quarter)
    for row in quarter:
        row[args.keys[1]]=inv[row['quarter'],row['scenario']][args.keys[1]]
    q = compare_scenarios(quarter, args.keys, 'quarter', 'gdp_qoq_saar_pct')
    for t, result in q.items():
        if t <= '2026Q4':
            for case in ('I','W','IW'):
                for idx in range(3):
                    near(result['B'][idx],result[case][idx],(t,case,idx))
    for y in range(2027,2030):
        for i in range(1,5):
            t = f'{y}Q{i}'
            prior = f'{y}Q{i-1}' if i > 1 else f'{y-1}Q4'
            for case in ('B','I','W','IW'):
                near(q[t][case][0], 100*((q[t][case][2]/q[prior][case][2])**4-1),
                     (t,case,'GDP implied SAAR'))
            for first,second in (('B','W'),('I','IW')):
                near(q[t][first][1],q[t][second][1],(t,first,second,'matched investment'))
            if y > 2027:
                for first,second in (('B','I'),('W','IW')):
                    near(q[t][first][1]/q[prior][first][1],
                         q[t][second][1]/q[prior][second][1],(t,first,second,'investment growth'))
    def annual_total(y, case):
        return fsum(q[f'{y}Q{i}'][case][1] for i in range(1,5))
    # All scenarios share 2026; 2027 target holds exactly.
    if all(f'2026Q{i}' in q for i in range(1,5)):
        base26 = annual_total(2026,'B')
    else:
        bridge = read(args.bridge)
        base26 = fsum(float(r[args.keys[1]]) for r in bridge
                      if r['quarter'].startswith('2026') and r['scenario']=='base')
    ramp = float(inv['2027Q4','I']['investment_proportional_wedge'])
    for t in sorted(q):
        ramp_fraction = (int(t[-1])/4 if t.startswith('2027') else 1 if t[:4]>'2027' else 0)
        for case in ('B','I','W','IW'):
            row,b=inv[t,case],inv[t,'B']
            wedge=ramp*ramp_fraction if case in ('I','IW') else 0
            near(row['investment_proportional_wedge'],wedge,(t,case,'proportional profile'))
            assets=('ai_equipment_bn','ai_structures_bn','ai_ipp_bn')
            near(row['ai_real_bn'],fsum(float(row[k]) for k in assets),(t,case,'investment asset sum'))
            for key in ('ai_import_bn','ai_nominal_total_bn',*assets):
                near(row[key],float(b[key])*(1-wedge),(t,case,key))
            for key in ('wealth_ai_saar_bn','wealth_all_saar_bn'):
                near(row[key],inv[t,('W' if case in ('W','IW') else 'B')][key],(t,case,key))
    for case in ('I','IW'):
        near(100*(annual_total(2027,case)-annual_total(2027,'B'))/base26,-10,
             (case, '2027 investment growth reduction'))
    annual = read(args.annual)
    historical = [r for r in read(args.bridge) if r['scenario']=='base']
    level_history={r['quarter']:float(r[args.keys[2]]) for r in historical}
    for row in annual:
        y,case=int(row['year']), row['scenario']
        row[args.keys[1]]= annual_total(y,case)/4 if y>=2027 else base26/4
    ann = compare_scenarios(annual, args.keys, 'year', 'gdp_calendar_pct')
    for y in range(2027,2030):
        def mean_gdp(year, case):
            return fsum(q[f'{year}Q{i}'][case][2] if f'{year}Q{i}' in q
                        else level_history[f'{year}Q{i}'] for i in range(1,5))/4
        for case in ('B','I','W','IW'):
            near(ann[str(y)][case][0], 100*(mean_gdp(y,case)/mean_gdp(y-1,case)-1),
                 (y,case,'annual growth'))
            near(ann[str(y)][case][2], mean_gdp(y,case), (y,case,'annual mean level'))
    print('Passed quarterly growth from levels, annual means and growth, common origin, annual -10pp and post-2027 parallel investment growth')
    for period,output,attrib in [('quarter',quarter,args.shapley[0]),('year',annual,args.shapley[1])]:
        panel=ix(output,period,'scenario')
        times=sorted({r[period] for r in output})
        cumulative=dict.fromkeys(('I','W','IW'),0.0)
        for moment in times:
            for case in cumulative:
                row=panel[moment,case]
                level_gap=float(row['gdp_level_bn'])-float(panel[moment,'B']['gdp_level_bn'])
                near(row['gdp_level_diff_bn'],level_gap,(moment,case,'level difference in billions'))
                cumulative[case]+=level_gap/(4 if period=='quarter' else 1)
                near(row['cumulative_real_output_diff_bn'],cumulative[case],(moment,case,'cumulative'))
        for row in read(attrib):
            moment, metric = row[period], row['metric']
            key={'growth_pp':'gdp_growth_diff_pp','level_pct':'gdp_level_diff_pct'}.get(
                metric,'gdp_level_diff_bn')
            first,second,joint=[float(panel[moment,s][key]) for s in ('I','W','IW')]
            for name,value in [('I_diff',first),('W_diff',second),('IW_diff',joint),
                               ('interaction',joint-first-second),
                               ('shapley_I',(first+joint-second)/2),
                               ('shapley_W',(second+joint-first)/2)]:
                near(row[name],value,(moment,metric,name))
        print(period, len(times), 'GDP gap, cumulative flow and Shapley decomposition checked')
    for case in ('I','W','IW'):
        near(next(r['cumulative_real_output_diff_bn'] for r in quarter
                  if r['quarter']=='2029Q4' and r['scenario']==case),
             next(r['cumulative_real_output_diff_bn'] for r in annual
                  if r['year']=='2029' and r['scenario']==case),
             (case,'quarterly/annual cumulative equivalence'))
    for y, values in ann.items():
        print(y, [round(values[case][0]-values['B'][0],10) for case in ('I','W','IW')])

if __name__ == '__main__':
    main()
