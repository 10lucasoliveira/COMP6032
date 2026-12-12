"""compare returns and taxi schedules between simulation versions."""
import argparse
import json
from pathlib import Path
from statistics import mean
from analyse_baseline import read_csv, write_csv


def schedule_rows(folder, label):
    rows = []
    for day in read_csv(folder / 'summary.csv'):
        seed = int(day['seed'])
        timeline = read_csv(folder / f'seed_{seed}_timeline.csv')
        for number in range(100, 104):
            cab_rows = [row for row in timeline if int(row['taxi']) == number]
            previous = 0
            payments = 0
            for row in cab_rows:
                receipts = float(row['taxi_receipts'])
                if receipts > previous + 0.000001:
                    payments += 1
                previous = receipts
            rows.append({
                'policy': label, 'seed': seed, 'taxi': number,
                'paid_trips': payments,
                'on_duty_minutes': float(cab_rows[-1]['operating_cost']),
                'passenger_snapshots': sum(int(row['carrying_passenger']) for row in cab_rows[1:]),
                'first_off_duty_minute': next((int(row['minute']) for row in cab_rows
                                             if row['on_duty'] == '0'), ''),
            })
    return rows


def compare(before, after, label='task2a'):
    old_meta = json.loads((before / 'metadata.json').read_text())
    new_meta = json.loads((after / 'metadata.json').read_text())
    for key in ['seeds', 'minutes_per_day', 'traffic_on', 'python', 'numpy']:
        assert old_meta[key] == new_meta[key]
    changed = [name for name, value in old_meta['source_sha256'].items()
               if value != new_meta['source_sha256'][name]]
    assert changed == ['dispatcher.py']
    if label == 'task2b':
        assert old_meta['allocation_slack_minutes'] == new_meta['allocation_slack_minutes']
    output = after.parent / (label + '_' + after.name)
    output.mkdir(exist_ok=True)
    old_days = read_csv(before / 'summary.csv')
    new_days = read_csv(after / 'summary.csv')
    assert [day['seed'] for day in old_days] == [day['seed'] for day in new_days]

    finances = []
    for agent in ['taxi 100', 'taxi 101', 'taxi 102', 'taxi 103', 'dispatcher', 'whole operation']:
        row = {'agent': agent}
        for label, days in [('before', old_days), ('after', new_days)]:
            if agent.startswith('taxi'):
                number = agent.split()[1]
                receipts = [float(day[f'taxi_{number}_receipts']) for day in days]
                net = [float(day[f'taxi_{number}_net_return']) for day in days]
            else:
                receipts_key = 'dispatcher_receipts' if agent == 'dispatcher' else 'joint_gross_revenue'
                net_key = 'dispatcher_receipts' if agent == 'dispatcher' else 'joint_net_return'
                receipts = [float(day[receipts_key]) for day in days]
                net = [float(day[net_key]) for day in days]
            row[label + '_mean_receipts_gbp'] = mean(receipts)
            row[label + '_mean_net_return_gbp'] = mean(net)
        finances.append(row)
    write_csv(output / 'comparison_by_agent.csv', finances)

    schedules = schedule_rows(before, 'before') + schedule_rows(after, 'after')
    write_csv(output / 'taxi_schedules_by_day.csv', schedules)
    schedule_means = []
    for number in range(100, 104):
        row = {'taxi': number}
        for label in ['before', 'after']:
            days = [day for day in schedules if day['taxi'] == number and day['policy'] == label]
            for measure in ['paid_trips', 'on_duty_minutes', 'passenger_snapshots']:
                row[label + '_mean_' + measure] = mean(day[measure] for day in days)
        schedule_means.append(row)
    write_csv(output / 'taxi_schedule_summary.csv', schedule_means)

    old_revenue = finances[-1]['before_mean_receipts_gbp']
    new_revenue = finances[-1]['after_mean_receipts_gbp']
    old_net = finances[-1]['before_mean_net_return_gbp']
    new_net = finances[-1]['after_mean_net_return_gbp']
    details = {
        'before_folder': before.name, 'after_folder': after.name,
        'changed_simulation_files': changed,
        'seeds': old_meta['seeds'], 'minutes_per_day': old_meta['minutes_per_day'],
        'traffic_on': old_meta['traffic_on'],
        'allocation_slack_minutes': new_meta['allocation_slack_minutes'],
        'fare_margin_gbp': new_meta.get('fare_margin_gbp'),
        'gross_revenue_increase_percent': 100 * (new_revenue - old_revenue) / old_revenue,
        'mean_net_loss_reduction_percent': 100 * (abs(old_net) - abs(new_net)) / abs(old_net),
        'before_total_paid_trips': sum(day['paid_trips'] for day in schedules if day['policy'] == 'before'),
        'after_total_paid_trips': sum(day['paid_trips'] for day in schedules if day['policy'] == 'after'),
        'schedule_definition': 'passenger snapshots count minute-end observations with a passenger aboard',
        'limitations': 'same seeds do not fix arrivals across policies; estimates do not guarantee actual journey times',
    }
    (output / 'comparison_details.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    print(json.dumps(details, indent=2))
    print(f'output: {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--label', choices=['task2a', 'task2b'], default='task2a')
    args = parser.parse_args()
    compare(args.before.resolve(), args.after.resolve(), args.label)
