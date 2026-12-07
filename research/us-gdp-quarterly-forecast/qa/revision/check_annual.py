"""Independent level-based review of the same-path AI/other contribution bridge."""
import argparse
from collections import defaultdict
import csv
from math import fsum
from pathlib import Path


def read(path):
    with path.open(newline='', encoding='utf-8-sig') as file:
        return list(csv.DictReader(file))


def validate(rows, annual_rows, quarter_keys, annual_keys):
    levels = defaultdict(dict)
    components = defaultdict(dict)
    qkey, skey, ykey, growthkey, *contribution_keys = quarter_keys
    akey, ask, akgrowth, *annual_components = annual_keys
    max_quarter_error = 0.0
    for row in rows:
        scenario = row[skey]
        quarter = row[qkey]
        year, q = quarter.split('Q')
        index = int(year) * 4 + int(q) - 1
        level = float(row[ykey])
        levels[scenario][index] = level
        if any(row.get(key, '') == '' for key in contribution_keys):
            continue
        contributions = list(map(lambda key: float(row[key]), contribution_keys))
        growth = float(row[growthkey])
        error = abs(fsum(contributions) - growth)
        max_quarter_error = max(error, max_quarter_error)
        assert error < 5e-10, (scenario, quarter, contributions, growth)
        components[scenario][index] = (growth, contributions)

    for scenario in levels:
        if scenario == 'base':
            continue
        levels[scenario] = {**levels['base'], **levels[scenario]}
        components[scenario] = {**{i: row for i,row in components['base'].items()
                                    if i < 2026*4+3}, **components[scenario]}

    def get_quarter_increments(scenario):
        by_index = {}
        for index, (growth, parts) in components[scenario].items():
            if index-1 not in levels[scenario]:
                continue
            prev = levels[scenario][index-1]
            curr = levels[scenario][index]
            # Allocate the actual observed quarterly change by contribution shares.
            # Exactly zero growth uses the continuous derivative of annualization.
            link = ((curr - prev) / growth) if abs(growth) > 1e-7 else prev / 400
            by_index[index] = tuple(link * part for part in parts)
            assert abs(fsum(by_index[index]) - (curr-prev)) < 1e-6
        return by_index

    def annual_level_delta(increments, start):
        # Accumulate a component-level series with previous Q1 as zero, then take
        # the change between the two annual averages. This independently gets
        # the author's triangular bridge without using the published weights.
        component_levels = [(0.0,)*3]
        for at in range(start + 1, start + 8):
            component_levels.append(tuple(x+y for x, y in zip(
                component_levels[-1], increments[at])))
        return tuple((fsum(s[4:]) - fsum(s[:4]))/4
                     for s in zip(*component_levels))

    increments = {key: get_quarter_increments(key) for key in levels}
    max_annual_error = 0.0
    max_contribution_error = 0.0
    count = 0
    for row in annual_rows:
        start = (int(row[akey])-1) * 4
        scenario = row[ask] if ask in row else 'base'
        complete = all(k in increments[scenario] for k in range(start+1, start+8))
        if not complete:
            assert not any(row[key] for key in annual_components), (scenario, row)
            continue
        prev_avg = fsum(levels[scenario][k] for k in range(start, start+4)) / 4
        end_avg = fsum(levels[scenario][k] for k in range(start+4, start+8)) / 4
        actual_growth = 100 * (end_avg / prev_avg - 1)
        expected = [float(row[key]) for key in annual_components]
        reconstructed = [100 * value / prev_avg for value in annual_level_delta(
            increments[scenario], start)]
        difference = max(abs(x-y) for x,y in zip(expected,reconstructed))
        max_contribution_error = max(max_contribution_error, difference)
        max_annual_error = max(max_annual_error, abs(actual_growth - float(row[akgrowth])))
        assert difference < 5e-9, (scenario,row[akey],expected,reconstructed)
        assert abs(fsum(expected) - actual_growth) < 5e-9, (scenario,row[akey])
        count += 1
    assert count, 'No annual bridges tested'
    return count, max_quarter_error, max_annual_error, max_contribution_error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('quarterly', type=Path)
    parser.add_argument('annual', type=Path)
    parser.add_argument('--quarter-keys', nargs=7, default=[
        'quarter','scenario','gdp_level_bn','gdp_qoq_saar_pct',
        'ai_direct_pp','ai_wealth_pp','non_ai_pp'])
    parser.add_argument('--annual-keys', nargs=6, default=[
        'year','scenario','gdp_calendar_pct','ai_direct_pp','ai_wealth_pp','non_ai_pp'])
    args = parser.parse_args()
    values = validate(read(args.quarterly), read(args.annual),
                      args.quarter_keys, args.annual_keys)
    print('Annual rows and maximum errors [Quarter closure, annual GDP, contribution]:', *values)


if __name__ == '__main__':
    main()
