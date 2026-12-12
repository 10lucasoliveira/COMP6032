"""summarise simulation days using the saved csv files."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean, pstdev


def read_csv(path):
    with path.open(newline='', encoding='utf-8') as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def close(a, b):
    return abs(a - b) < 0.000001


def analyse(source, label='task1a'):
    metadata = json.loads((source / 'metadata.json').read_text(encoding='utf-8'))
    summary = read_csv(source / 'summary.csv')
    seeds = metadata['seeds']
    minutes = metadata['minutes_per_day']
    assert len(summary) == metadata['days'] == len(seeds)
    assert [int(row['seed']) for row in summary] == seeds
    output = source.parent / (label + '_' + source.name)
    output.mkdir(exist_ok=True)

    daily = []
    active_series = {}
    solvent_series = {}
    revenue_series = {}
    for day in summary:
        seed = int(day['seed'])
        rows = read_csv(source / f'seed_{seed}_timeline.csv')
        assert len(rows) == (minutes + 1) * 4
        active, solvent, revenue = [], [], []
        previous_receipts = {number: 0.0 for number in range(100, 104)}
        completed = 0
        for minute in range(minutes + 1):
            group = rows[minute * 4:minute * 4 + 4]
            assert {int(row['taxi']) for row in group} == set(range(100, 104))
            assert all(int(row['minute']) == minute and int(row['seed']) == seed for row in group)
            active.append(sum(int(row['on_duty']) for row in group))
            solvent.append(sum(int(row['on_duty']) and float(row['balance']) > 0 for row in group))
            central = float(group[0]['dispatcher_receipts'])
            assert all(close(float(row['dispatcher_receipts']), central) for row in group)
            assert all(int(row['active_taxis']) == active[-1] for row in group)
            receipts = sum(float(row['taxi_receipts']) for row in group)
            assert close(receipts, central * 9)
            revenue.append(receipts + central)
            for row in group:
                number = int(row['taxi'])
                paid = float(row['taxi_receipts'])
                assert paid >= previous_receipts[number] - 0.000001
                if paid > previous_receipts[number] + 0.000001:
                    completed += 1
                previous_receipts[number] = paid
                assert close(paid - float(row['operating_cost']), float(row['taxi_net_return']))
                assert close(float(row['balance']) - 256, float(row['taxi_net_return']))
                if minute == minutes:
                    assert close(paid, float(day[f'taxi_{number}_receipts']))
                    assert close(float(row['taxi_net_return']), float(day[f'taxi_{number}_net_return']))
                    assert close(float(row['operating_cost']), float(day[f'taxi_{number}_duty_minutes']))
        assert close(revenue[-1], float(day['joint_gross_revenue']))
        assert close(float(day['joint_net_return']), float(day['dispatcher_receipts']) +
                     sum(float(day[f'taxi_{number}_net_return']) for number in range(100, 104)))
        assert int(day['minutes']) == minutes
        assert active[-1] == int(day['active_taxis_at_end'])
        active_series[seed] = active
        solvent_series[seed] = solvent
        revenue_series[seed] = revenue
        daily.append({
            'seed': seed, 'joint_gross_revenue_gbp': float(day['joint_gross_revenue']),
            'joint_net_return_gbp': float(day['joint_net_return']),
            'dispatcher_receipts_gbp': float(day['dispatcher_receipts']),
            'completed_fares': completed, 'active_taxis_at_end': active[-1],
            'solvent_active_taxis_at_end': solvent[-1],
            'first_minute_with_no_active_taxis': next((i for i, value in enumerate(active) if value == 0), ''),
            'first_minute_with_no_solvent_active_taxis': next((i for i, value in enumerate(solvent) if value == 0), ''),
        })

    agents = []
    for agent in ['taxi 100', 'taxi 101', 'taxi 102', 'taxi 103', 'dispatcher', 'whole operation']:
        if agent.startswith('taxi'):
            number = agent.split()[1]
            receipts = [float(day[f'taxi_{number}_receipts']) for day in summary]
            costs = [float(day[f'taxi_{number}_duty_minutes']) for day in summary]
            net = [float(day[f'taxi_{number}_net_return']) for day in summary]
            balances = [float(day[f'taxi_{number}_final_balance']) for day in summary]
        else:
            gross_key = 'dispatcher_receipts' if agent == 'dispatcher' else 'joint_gross_revenue'
            receipts = [float(day[gross_key]) for day in summary]
            net = receipts if agent == 'dispatcher' else [float(day['joint_net_return']) for day in summary]
            costs = [gross - result for gross, result in zip(receipts, net)]
            balances = net if agent == 'dispatcher' else [1024 + value for value in net]
        agents.append({
            'agent': agent, 'mean_daily_receipts_gbp': mean(receipts),
            'sd_daily_receipts_gbp': pstdev(receipts),
            'mean_daily_operating_cost_gbp': mean(costs),
            'mean_daily_net_return_gbp': mean(net), 'sd_daily_net_return_gbp': pstdev(net),
            'mean_final_balance_gbp': mean(balances),
        })

    activity, revenues = [], []
    for minute in range(minutes + 1):
        a = {'minute': minute}
        r = {'minute': minute}
        for seed in seeds:
            a[f'seed_{seed}'] = active_series[seed][minute]
            r[f'seed_{seed}'] = revenue_series[seed][minute]
        a['mean_active_taxis'] = mean(active_series[seed][minute] for seed in seeds)
        a['mean_solvent_active_taxis'] = mean(solvent_series[seed][minute] for seed in seeds)
        r['mean_joint_gross_revenue_gbp'] = mean(revenue_series[seed][minute] for seed in seeds)
        activity.append(a)
        revenues.append(r)
    write_csv(output / 'agent_summary.csv', agents)
    write_csv(output / 'daily_summary.csv', daily)
    write_csv(output / 'active_taxis.csv', activity)
    write_csv(output / 'revenue_timeline.csv', revenues)
    details = {'source_folder': source.name, 'seeds': seeds,
               'minutes_per_day': minutes, 'traffic_on': metadata['traffic_on'],
               'standard_deviation': 'population sd across the observed days, divided by n',
               'completed_fares': 'counted from positive payment changes for each taxi',
               'mean_completed_fares': mean(day['completed_fares'] for day in daily)}
    (output / 'analysis_details.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    print('checks passed: complete timelines, payment shares, balances and operating costs')
    for row in agents:
        print(f"{row['agent']}: mean receipts {row['mean_daily_receipts_gbp']:.2f}, "
              f"mean net return {row['mean_daily_net_return_gbp']:.2f}")
    print(f'output: {output}')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='folder containing the baseline summary and timelines')
    parser.add_argument('--label', choices=['task1a', 'task1b', 'task2a', 'task2b'], default='task1a')
    args = parser.parse_args()
    analyse(args.source.resolve(), args.label)
