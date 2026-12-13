"""compare matched bidding trials and forecast errors for resolved assignments."""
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
    daily, predictions, agents = [], [], []
    reference = None
    for folder in folders:
        metadata = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
        settings = [metadata[key] for key in ['seeds', 'minutes_per_day',
                    'allocation_slack_minutes', 'fare_margin_gbp', 'source_sha256']]
        if reference is None:
            reference = settings
        assert settings == reference, 'trials must use matched sources and settings'
        traffic = metadata['traffic_scale']
        assert (traffic == 0 and metadata['planner'] == 'deterministic') or (
            traffic == 1 and metadata['planner'] == 'probabilistic')
        for row in read_rows(folder / 'summary.csv'):
            seed = int(row['seed'])
            for taxi in range(100, 104):
                agents.append({'traffic_scale': traffic, 'bidding': metadata['bidding'],
                    'seed': seed, 'taxi': taxi,
                    'net_return_gbp': float(row[f'taxi_{taxi}_net_return'])})
            fares = read_rows(folder / f'seed_{seed}_fares.csv')
            assigned = [fare for fare in fares if fare['allocation_time'] != '']
            resolved = [fare for fare in assigned if fare['realised_return_gbp'] != '']
            assert all(fare['assignment_outcome'] in ['completed', 'cancelled', 'superseded']
                       for fare in resolved)
            assert abs(sum(float(fare['price']) for fare in fares if fare['status'] == 'completed')
                       - float(row['joint_gross_revenue'])) < 1e-6
            group = {'traffic_scale': traffic, 'bidding': metadata['bidding'], 'seed': seed}
            daily.append(dict(group, gross_revenue_gbp=float(row['joint_gross_revenue']),
                net_return_gbp=float(row['joint_net_return']),
                completed=int(row['fares_completed']), active_at_end=int(row['active_taxis_at_end']),
                assigned=len(assigned), resolved=len(resolved), censored=len(assigned)-len(resolved)))
            if metadata['bidding'] == 'expected':
                assert all(fare['expected_return_gbp'] != '' for fare in assigned)
                for fare in assigned:
                    assert float(fare['expected_return_gbp']) > 0
                    assert all(0 <= float(fare[key]) <= 1 for key in
                               ['pickup_probability', 'delivery_probability'])
                expected = [float(fare['expected_return_gbp']) for fare in resolved]
                actual = [float(fare['realised_return_gbp']) for fare in resolved]
                assert expected, 'no resolved predictions'
                predictions.append(dict(group, resolved=len(resolved),
                    completed=sum(fare['assignment_outcome'] == 'completed' for fare in resolved),
                    cancelled=sum(fare['assignment_outcome'] == 'cancelled' for fare in resolved),
                    superseded=sum(fare['assignment_outcome'] == 'superseded' for fare in resolved),
                    censored=len(assigned)-len(resolved),
                    mean_expected_gbp=mean(expected), mean_actual_gbp=mean(actual),
                    mean_error_actual_minus_expected_gbp=mean(a-e for a,e in zip(actual, expected)),
                    mean_absolute_error_gbp=mean(abs(a-e) for a,e in zip(actual, expected))))
    summary = []
    for traffic in [0, 1]:
        for bidding in ['legacy', 'expected']:
            rows = [row for row in daily if row['traffic_scale'] == traffic and row['bidding'] == bidding]
            assert len(rows) >= 3 and len({row['seed'] for row in rows}) == len(rows)
            summary.append(dict(traffic_scale=traffic, bidding=bidding, trials=len(rows),
                **{'mean_' + key: mean(row[key] for row in rows) for key in
                   ['gross_revenue_gbp', 'net_return_gbp', 'completed', 'active_at_end']}))
    output.mkdir(parents=True, exist_ok=False)
    write_rows(output / 'daily_comparison.csv', daily)
    write_rows(output / 'prediction_comparison.csv', predictions)
    write_rows(output / 'bidding_summary.csv', summary)
    agent_summary = []
    for traffic in [0, 1]:
        for taxi in range(100, 104):
            record = {'traffic_scale': traffic, 'taxi': taxi}
            for policy in ['legacy', 'expected']:
                values = [row['net_return_gbp'] for row in agents if row['traffic_scale'] == traffic
                          and row['taxi'] == taxi and row['bidding'] == policy]
                record[policy + '_mean_net_return_gbp'] = mean(values)
            agent_summary.append(record)
    write_rows(output / 'agent_comparison.csv', agent_summary)
    definitions = {
        'sources': [str(folder) for folder in folders],
        'prediction_cohort': 'resolved allocated assignments; completed, cancelled and superseded included',
        'actual_assignment_return': 'taxi cash change from allocation through resolution, including final tick cost',
        'superseded': 'new assignment ends previous cost interval; later cancellation cannot count costs twice',
        'censored': 'assignment unresolved at day end; excluded from forecast error averages',
        'daily_net': 'taxi and dispatcher receipts minus all taxi duty costs, including idle time',
        'limitations': 'route availability is an independence approximation, not a calibrated passenger survival model; '
                       'policy also retries declined offers and releases cancelled pickup routes',
    }
    (output / 'definitions.json').write_text(json.dumps(definitions, indent=2), encoding='utf-8')
    for row in summary:
        print(row)
    print('forecast comparisons saved in', output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs=4, type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    analyse(args.folders, args.output)
