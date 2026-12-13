"""compare predictive pricing with the previous rule and a matching-margin control."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean


def read_rows(path):
    with path.open(newline='', encoding='utf-8') as file:
        return list(csv.DictReader(file))


def write_rows(path, rows):
    with path.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def analyse(folders, output):
    daily = []
    reference = None
    for folder in folders:
        metadata = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
        common = [metadata[key] for key in ['source_sha256', 'seeds', 'minutes_per_day', 'bidding',
                    'allocation_slack_minutes', 'minimum_margin_gbp']]
        if reference is None:
            reference = common
        assert common == reference, 'final comparisons require identical sources and common settings'
        policy = metadata['pricing'] if metadata['pricing'] != 'fixed' else 'fixed_' + str(int(metadata['fare_margin_gbp']))
        assert metadata['bidding'] == 'expected'
        for row in read_rows(folder / 'summary.csv'):
            seed = int(row['seed'])
            fares = read_rows(folder / f'seed_{seed}_fares.csv')
            created = int(row['fares_created'])
            assert created == len(fares)
            completed = int(row['fares_completed'])
            price = int(row['fares_cancelled_price'])
            wait = int(row['fares_cancelled_wait'])
            unreachable = int(row['fares_cancelled_unreachable'])
            pending = int(row['fares_waiting']) + int(row['fares_enroute'])
            assert created == completed + price + wait + unreachable + pending
            assert abs(sum(float(fare['price']) for fare in fares if fare['status'] == 'completed')
                       - float(row['joint_gross_revenue'])) < 1e-6
            if policy in ['predictive', 'guarded']:
                assert any(fare['predicted_type'] != '' for fare in fares)
            daily.append({'traffic_scale': metadata['traffic_scale'], 'policy': policy, 'seed': seed,
                'created': created, 'completed': completed, 'price_cancellations': price,
                'wait_cancellations': wait, 'unreachable_cancellations': unreachable, 'pending': pending,
                'completion_share': completed / created,
                'observed_cancellation_share': (price+wait+unreachable) / created,
                'gross_revenue_gbp': float(row['joint_gross_revenue']),
                'net_return_gbp': float(row['joint_net_return'])})
    summary = []
    policies = list(dict.fromkeys(row['policy'] for row in daily))
    for traffic in [0, 1]:
        for policy in policies:
            rows = [row for row in daily if row['traffic_scale'] == traffic and row['policy'] == policy]
            assert len(rows) >= 3 and len({row['seed'] for row in rows}) == len(rows)
            created = sum(row['created'] for row in rows)
            summary.append({'traffic_scale': traffic, 'policy': policy, 'trials': len(rows),
                **{'mean_' + key: mean(row[key] for row in rows) for key in
                   ['completed', 'gross_revenue_gbp', 'net_return_gbp']},
                'completion_share': sum(row['completed'] for row in rows) / created,
                'price_cancellation_share': sum(row['price_cancellations'] for row in rows) / created,
                'wait_cancellation_share': sum(row['wait_cancellations'] for row in rows) / created,
                'observed_cancellation_share': sum(row['price_cancellations'] + row['wait_cancellations'] +
                    row['unreachable_cancellations'] for row in rows) / created,
                'pending_share': sum(row['pending'] for row in rows) / created})
    output.mkdir(parents=True, exist_ok=False)
    write_rows(output / 'daily_comparison.csv', daily)
    write_rows(output / 'pricing_summary.csv', summary)
    definitions = {'sources': [str(folder) for folder in folders],
        'fixed_20': 'section 3a pricing, margin 20, no fare classifier',
        'fixed_10': 'same margin as predictive pricing, no fare classifier',
        'predictive': 'margin 10, predicted-class training median affordability cap, minimum margin 2',
        'guarded': 'three-neighbour agreement before applying cap; margin recorded in each run metadata',
        'observed_cancellation_share': 'all observed cancellations divided by generated requests',
        'pending_share': 'waiting or enroute at end; not treated as cancelled or completed',
        'comparison': 'same seeds and settings; requests need not match because node availability affects demand',
        'classifier': 'k chosen on validation accuracy; test used for final offline assessment only',
        'calibration': 'original predictive policy: seeds 101-103; revised guarded policy: seeds 201-203, '
                       'margins 10, 20, 30; selected by completion share separately in each traffic condition '
                       'among candidates with positive mean joint net return'}
    (output / 'definitions.json').write_text(json.dumps(definitions, indent=2), encoding='utf-8')
    for row in summary:
        print(row)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs=6, type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    analyse(args.folders, args.output)
