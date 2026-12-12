"""check fare outcomes and compare traffic planners under matched settings."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
from statistics import mean, pstdev
from analyse_baseline import read_csv, write_csv


def analyse_runs(folders):
    reference = None
    summaries = []
    daily = []
    sources = []
    for folder in folders:
        metadata = json.loads((folder / 'metadata.json').read_text())
        if reference is None:
            reference = metadata
        for key in ['seeds', 'days', 'minutes_per_day', 'python', 'numpy',
                    'source_sha256', 'allocation_slack_minutes', 'fare_margin_gbp']:
            assert reference[key] == metadata[key]
        days = read_csv(folder / 'summary.csv')
        assert [int(day['seed']) for day in days] == metadata['seeds']
        all_waits = []
        all_statuses = Counter()
        solvent = []
        for day in days:
            seed = int(day['seed'])
            fares = read_csv(folder / f'seed_{seed}_fares.csv')
            counts = Counter(row['status'] for row in fares)
            assert len(fares) == int(day['fares_created'])
            for status in ['completed', 'cancelled_wait', 'cancelled_price',
                           'cancelled_unreachable', 'waiting', 'enroute']:
                assert counts[status] == int(day['fares_' + status])
            assert sum(counts.values()) == len(fares)
            revenue = sum(float(row['price']) for row in fares if row['status'] == 'completed')
            assert abs(revenue - float(day['joint_gross_revenue'])) < 0.000001
            for row in fares:
                if row['pickup_time'] != '':
                    assert int(row['pickup_time']) >= int(row['call_time'])
                if row['status'] == 'completed':
                    assert int(row['completion_time']) >= int(row['pickup_time'])
                if row['status'] == 'cancelled_wait':
                    assert row['quote_rejection'] == ''
            waits = [int(row['pickup_time']) - int(row['call_time']) for row in fares
                     if row['pickup_time'] != '']
            if waits:
                assert abs(mean(waits) - float(day['mean_pickup_wait_minutes'])) < 0.000001
            all_waits.extend(waits)
            all_statuses.update(counts)
            timeline = read_csv(folder / f'seed_{seed}_timeline.csv')
            assert len(timeline) == (metadata['minutes_per_day'] + 1) * 4
            last = timeline[-4:]
            assert all(int(row['minute']) == metadata['minutes_per_day'] for row in last)
            solvent.append(sum(row['on_duty'] == '1' and float(row['balance']) > 0 for row in last))
            daily.append({
                'traffic_scale': metadata['traffic_scale'], 'planner': metadata['planner'], 'seed': seed,
                'gross_revenue_gbp': float(day['joint_gross_revenue']),
                'net_return_gbp': float(day['joint_net_return']),
                'created': len(fares), 'completed': counts['completed'],
                'cancelled_wait': counts['cancelled_wait'],
                'cancelled_price': counts['cancelled_price'],
                'cancelled_unreachable': counts['cancelled_unreachable'],
                'pending': counts['waiting'] + counts['enroute'],
                'observed_wait_cancellation_share': counts['cancelled_wait'] / len(fares),
                'mean_pickup_wait_minutes': mean(waits) if waits else '',
            })
        total_created = sum(all_statuses.values())
        summaries.append({
            'traffic_scale': metadata['traffic_scale'], 'planner': metadata['planner'],
            'days': len(days), 'mean_daily_gross_revenue_gbp': mean(float(day['joint_gross_revenue']) for day in days),
            'sd_daily_gross_revenue_gbp': pstdev(float(day['joint_gross_revenue']) for day in days),
            'mean_daily_net_return_gbp': mean(float(day['joint_net_return']) for day in days),
            'mean_created_per_day': total_created / len(days),
            'mean_completed_per_day': all_statuses['completed'] / len(days),
            'mean_wait_cancellations_per_day': all_statuses['cancelled_wait'] / len(days),
            'observed_wait_cancellation_share': all_statuses['cancelled_wait'] / total_created,
            'mean_price_cancellations_per_day': all_statuses['cancelled_price'] / len(days),
            'mean_negative_estimate_cancellations_per_day': all_statuses['cancelled_unreachable'] / len(days),
            'mean_pending_at_end': (all_statuses['waiting'] + all_statuses['enroute']) / len(days),
            'mean_pickup_wait_minutes': mean(all_waits) if all_waits else '',
            'mean_active_taxis_at_end': mean(float(day['active_taxis_at_end']) for day in days),
            'mean_solvent_active_taxis_at_end': mean(solvent),
        })
        sources.append(folder.name)

    improvements = []
    for scale in sorted({row['traffic_scale'] for row in summaries}):
        old = next(row for row in summaries if row['traffic_scale'] == scale and row['planner'] == 'deterministic')
        new = next(row for row in summaries if row['traffic_scale'] == scale and row['planner'] == 'probabilistic')
        improvements.append({
            'traffic_scale': scale,
            'revenue_increase_percent': 100 * (new['mean_daily_gross_revenue_gbp'] / old['mean_daily_gross_revenue_gbp'] - 1),
            'mean_net_return_change_gbp': new['mean_daily_net_return_gbp'] - old['mean_daily_net_return_gbp'],
            'wait_cancellation_share_change_percentage_points': 100 * (new['observed_wait_cancellation_share'] - old['observed_wait_cancellation_share']),
            'mean_wait_cancellation_count_change': new['mean_wait_cancellations_per_day'] - old['mean_wait_cancellations_per_day'],
        })
    output = folders[0].parent / ('task1c_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    output.mkdir()
    write_csv(output / 'traffic_summary.csv', summaries)
    write_csv(output / 'traffic_by_day.csv', daily)
    write_csv(output / 'traffic_comparison.csv', improvements)
    details = {
        'source_folders': sources, 'seeds': reference['seeds'],
        'minutes_per_day': reference['minutes_per_day'],
        'states': ['clear', 'blocked by traffic or occupied taxi capacity'],
        'prior': 'one clear and one blocked pseudo-observation per transition row',
        'delay_horizon_ticks': reference['delay_horizon_ticks'],
        'wait_cancellation_share': 'observed wait cancellations divided by all generated requests within the day',
        'pending': 'waiting and enroute requests are reported separately, not counted as cancellations',
        'limitations': 'same seeds do not fix passenger arrivals; pickup means include only collected requests; traffic estimates may be negative in the supplied world; planning can change route estimates used by the unchanged pricing formula',
    }
    (output / 'traffic_details.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    print(json.dumps(improvements, indent=2))
    print(f'output: {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs='+')
    args = parser.parse_args()
    analyse_runs([folder.resolve() for folder in args.folders])
