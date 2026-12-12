"""record price calibration separately from the five evaluation days."""
import argparse
import json
from pathlib import Path
from statistics import mean
from analyse_baseline import analyse, read_csv, write_csv
from compare_allocation import compare


def analyse_prices(before, after, calibration_folders):
    output = analyse(after, 'task2b')
    compare(before, after, 'task2b')
    evaluation = json.loads((after / 'metadata.json').read_text())
    calibration = []
    first_metadata = None
    for folder in calibration_folders:
        metadata = json.loads((folder / 'metadata.json').read_text())
        assert set(metadata['seeds']).isdisjoint(evaluation['seeds'])
        for key in ['minutes_per_day', 'traffic_on', 'python', 'numpy',
                    'allocation_slack_minutes', 'source_sha256']:
            assert metadata[key] == evaluation[key]
        if first_metadata is not None:
            assert metadata['seeds'] == first_metadata['seeds']
        first_metadata = metadata
        days = read_csv(folder / 'summary.csv')
        assert [int(day['seed']) for day in days] == metadata['seeds']
        calibration.append({
            'margin_gbp': metadata['fare_margin_gbp'],
            'mean_daily_gross_revenue_gbp': mean(float(day['joint_gross_revenue']) for day in days),
            'mean_daily_net_return_gbp': mean(float(day['joint_net_return']) for day in days),
            'mean_active_taxis_at_end': mean(float(day['active_taxis_at_end']) for day in days),
            'source_folder': folder.name,
        })
    chosen = max(calibration, key=lambda row: row['mean_daily_gross_revenue_gbp'])
    assert chosen['margin_gbp'] == evaluation['fare_margin_gbp']
    assert all(chosen['mean_daily_net_return_gbp'] >= row['mean_daily_net_return_gbp'] for row in calibration)
    write_csv(output / 'pricing_calibration.csv', calibration)
    details = {
        'calibration_seeds': first_metadata['seeds'],
        'evaluation_seeds': evaluation['seeds'],
        'selected_margin_gbp': chosen['margin_gbp'],
        'selection_rule': 'highest mean calibration revenue; selected candidate also had the better mean net return',
        'quote': '(estimated pickup ticks + estimated trip ticks + margin) / 0.9',
        'lower_bound_gbp': 10,
        'upper_bound': 'min(150, 10 * max(direct travel-time estimate, 1))',
        'blocked_journey_quote_gbp': 150,
        'no_available_pickup_estimate_ticks': 25,
        'limitations': 'bounds can prevent cost recovery; no passenger type or private price ceiling is used',
    }
    (output / 'pricing_details.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    print(json.dumps(details, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('calibration', type=Path, nargs='+')
    args = parser.parse_args()
    analyse_prices(args.before.resolve(), args.after.resolve(), [folder.resolve() for folder in args.calibration])
