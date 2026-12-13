"""measure the current taxi and dispatcher algorithms without opening the display.

Run: python run_baseline.py
Uses the same world, map, taxis and dispatcher as RoboUber.py.
"""
import argparse
import contextlib
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import sys
import threading
from collections import Counter

import numpy
import dispatcher
import networld
import ruparams
import taxi
from experiment_world import ExperimentWorld
from traffic_settings import traffic_junctions
from fare_classifier import load_model


def set_random_generators(world, seed):
    """Seed every generator used by the supplied fare generator for repeatable runs."""
    random.seed(seed)
    seeds = numpy.random.default_rng(seed)

    def new_generator():
        return numpy.random.default_rng(int(seeds.integers(0, 2**63)))

    for node in world.nodes:
        generator = node._fare_generator
        generator._baseGen = new_generator()
        generator._typeGen = new_generator()
        for fare_type in generator._fareTypes.values():
            fare_type._costGen = new_generator()
            fare_type._waitGen = new_generator()
            fare_type._destGen = new_generator()
            # The rich passenger type also has a generator for each destination.
            if hasattr(fare_type, '_samplers'):
                fare_type._samplers = tuple(
                    (mean, covariance, new_generator())
                    for mean, covariance, old_generator in fare_type._samplers
                )


def run_day(seed, output_dir, minutes, allocation_slack=3, fare_margin=20,
            planner='deterministic', traffic_scale=0, bidding='expected', pricing='fixed', minimum_margin=2):
    with (output_dir / f'seed_{seed}_log.txt').open('w', encoding='utf-8') as log:
        with contextlib.redirect_stdout(log):
            world = ExperimentWorld(
                x=ruparams.worldX, y=ruparams.worldY, runtime=minutes,
                fareprob=ruparams.fGenDefault, jctNodes=traffic_junctions(traffic_scale),
                edges=ruparams.streets, interpolateNodes=True,
            )
            set_random_generators(world, seed)
            service_map = world.exportMap()
            start_points = [(20, 0), (49, 15), (15, 49), (0, 35)]
            taxis = [taxi.Taxi(world, 100 + i, service_area=service_map, start_point=point,
                              traffic_planning=planner == 'probabilistic', expected_bidding=bidding == 'expected')
                     for i, point in enumerate(start_points)]
            central = dispatcher.Dispatcher(world, taxis=taxis,
                        fare_model=load_model() if pricing != 'fixed' else None,
                        prediction_votes=3 if pricing == 'guarded' else 1)
            central._minimumMargin = minimum_margin
            central._allocationSlack = allocation_slack
            central._fareMargin = fare_margin
            world.addDispatcher(central)
            for cab in taxis:
                cab.comeOnDuty()

            initial_balances = [cab._account for cab in taxis]
            duty_minutes = [0] * len(taxis)
            lock = threading.Lock()
            fields = ['seed', 'minute', 'taxi', 'on_duty', 'carrying_passenger',
                      'balance', 'operating_cost', 'taxi_receipts', 'taxi_net_return',
                      'dispatcher_receipts', 'active_taxis']
            with (output_dir / f'seed_{seed}_timeline.csv').open('w', newline='', encoding='utf-8') as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                for minute in range(minutes + 1):
                    for i, cab in enumerate(taxis):
                        net_return = cab._account - initial_balances[i]
                        writer.writerow({
                            'seed': seed, 'minute': world.simTime, 'taxi': cab.number,
                            'on_duty': int(cab.onDuty),
                            'carrying_passenger': int(cab._passenger is not None),
                            'balance': cab._account, 'operating_cost': duty_minutes[i],
                            'taxi_receipts': net_return + duty_minutes[i],
                            'taxi_net_return': net_return,
                            'dispatcher_receipts': central._revenue,
                            'active_taxis': sum(t.onDuty for t in taxis),
                        })
                    if minute == minutes:
                        break
                    # Each taxi whose clockTick runs is charged one pound, even
                    # on the tick when it goes off duty. Passenger trips can keep
                    # the original taxi on duty with a negative balance.
                    for i, cab in enumerate(taxis):
                        if cab.onDuty:
                            duty_minutes[i] += 1
                    world.runWorld(ticks=1, outputs={}, outlock=lock)

    summary = {'seed': seed, 'minutes': world.simTime,
               'dispatcher_receipts': central._revenue,
               'active_taxis_at_end': sum(cab.onDuty for cab in taxis)}
    taxi_receipts = 0
    for i, cab in enumerate(taxis):
        net_return = cab._account - initial_balances[i]
        receipts = net_return + duty_minutes[i]
        summary[f'taxi_{cab.number}_receipts'] = receipts
        summary[f'taxi_{cab.number}_net_return'] = net_return
        summary[f'taxi_{cab.number}_final_balance'] = cab._account
        summary[f'taxi_{cab.number}_duty_minutes'] = duty_minutes[i]
        taxi_receipts += receipts
    # Initial capital is not revenue. Central receipts are included only once.
    summary['joint_gross_revenue'] = taxi_receipts + central._revenue
    summary['joint_net_return'] = summary['joint_gross_revenue'] - sum(duty_minutes)
    world.finish_recording()
    with (output_dir / f'seed_{seed}_fares.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=world.fare_fields)
        writer.writeheader()
        writer.writerows(world.fare_events)
    statuses = Counter(row['status'] for row in world.fare_events)
    summary['fares_created'] = len(world.fare_events)
    for status in ['completed', 'cancelled_wait', 'cancelled_price', 'cancelled_unreachable', 'waiting', 'enroute']:
        summary['fares_' + status] = statuses[status]
    picked_up = [row for row in world.fare_events if row['pickup_time'] != '']
    waits = [row['pickup_time'] - row['call_time'] for row in picked_up]
    summary['mean_pickup_wait_minutes'] = sum(waits) / len(waits) if waits else ''
    paid_revenue = sum(row['price'] for row in world.fare_events if row['status'] == 'completed')
    assert abs(paid_revenue - summary['joint_gross_revenue']) < 0.000001
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days', type=int, default=5)
    parser.add_argument('--minutes', type=int, default=ruparams.runTime)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--label', choices=['baseline', 'ucs', 'allocation', 'pricing', 'traffic', 'bidding', 'predictive', 'current'], default='current')
    parser.add_argument('--allocation-slack', type=int, default=3)
    parser.add_argument('--fare-margin', type=float)
    parser.add_argument('--planner', choices=['deterministic', 'probabilistic'],
                        default='probabilistic' if ruparams.trafficPlanning else 'deterministic')
    parser.add_argument('--traffic-scale', type=int, choices=[0, 1, 2], default=1 if ruparams.trafficOn else 0)
    parser.add_argument('--bidding', choices=['legacy', 'expected'], default='expected' if ruparams.expectedBidding else 'legacy')
    parser.add_argument('--pricing', choices=['fixed', 'predictive', 'guarded'],
                        default='predictive' if ruparams.predictivePricing else 'fixed')
    parser.add_argument('--minimum-margin', type=float, default=2)
    args = parser.parse_args()
    if args.fare_margin is None:
        args.fare_margin = ruparams.predictiveFareMargin if args.pricing == 'predictive' else 20
    if args.days < 1 or args.minutes < 1 or args.seed < 0:
        parser.error('Days and minutes must be positive; seed must be non-negative.')
    if args.allocation_slack < 0:
        parser.error('allocation slack must be non-negative.')
    if args.fare_margin < 0 or args.minimum_margin < 0:
        parser.error('fare margin must be non-negative.')

    source = Path(__file__).resolve().parent
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    output_dir = source / 'results' / f'{args.label}_{stamp}'
    output_dir.mkdir(parents=True)
    original_files = ['RoboUber.py', 'ruparams.py', 'networld.py', 'node.py',
                      'fare.py', 'faregenerator.py', 'taxi.py', 'dispatcher.py', 'faretypes.csv',
                      'traffic_settings.py', 'experiment_world.py', 'fare_classifier.py']
    metadata = {
        'purpose': f'{args.label} experiment, with seeded random generators',
        'route_cost': 'estimated time plus expected blocked ticks' if args.planner == 'probabilistic' else {'baseline': 'original depth-first route',
                       'ucs': 'sum of mapped road distances',
                       'allocation': 'sum of mapped road distances',
                       'pricing': 'sum of mapped road distances',
                       'traffic': 'sum of mapped road distances',
                       'bidding': 'sum of mapped road distances',
                       'predictive': 'sum of mapped road distances',
                       'current': 'see source code identified by source_sha256'}[args.label],
        'days': args.days, 'minutes_per_day': args.minutes,
        'seeds': list(range(args.seed, args.seed + args.days)),
        'traffic_on': args.traffic_scale > 0, 'python': sys.version,
        'traffic_scale': args.traffic_scale, 'planner': args.planner,
        'bidding': args.bidding,
        'pricing': args.pricing,
        'minimum_margin_gbp': args.minimum_margin,
        'prediction_votes': 3 if args.pricing == 'guarded' else 1,
        'delay_horizon_ticks': 10,
        'numpy': numpy.__version__,
        'allocation_slack_minutes': args.allocation_slack,
        'fare_margin_gbp': args.fare_margin,
        'source_sha256': {name: hashlib.sha256((source / name).read_bytes()).hexdigest()
                          for name in original_files},
        'definitions': {
            'taxi_receipts': 'Payments received, excluding initial capital and before operating costs.',
            'taxi_net_return': 'Final balance minus initial balance; includes operating costs.',
            'joint_gross_revenue': 'Taxi receipts plus dispatcher receipts; no double-counted commission.',
            'joint_net_return': 'Joint gross revenue minus one pound per taxi clockTick.',
            'minute': 'State at time zero, then state after each completed world tick.',
        },
    }
    (output_dir / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    with (output_dir / 'summary.csv').open('w', newline='', encoding='utf-8') as file:
        writer = None
        for seed in metadata['seeds']:
            print(f'running {args.label} system: seed {seed}...', flush=True)
            result = run_day(seed, output_dir, args.minutes, args.allocation_slack, args.fare_margin,
                             args.planner, args.traffic_scale, args.bidding, args.pricing, args.minimum_margin)
            if writer is None:
                writer = csv.DictWriter(file, fieldnames=list(result))
                writer.writeheader()
            writer.writerow(result)
            file.flush()
            print(f"  Joint revenue: {result['joint_gross_revenue']:.2f}; "
                  f"taxis on duty at end: {result['active_taxis_at_end']}", flush=True)
    print(f'Results saved in: {output_dir}')


if __name__ == '__main__':
    main()
