"""check availability, prompt allocation and bounded fairness."""
import unittest
from types import SimpleNamespace
from dispatcher import Dispatcher


class TestWorld:
    def __init__(self, pickup_times):
        self.simTime = 1
        self.pickup_times = pickup_times
        self.allocations = []
        self.reject = False

    def getNode(self, x, y):
        return (x, y)

    def travelTime(self, origin, destination):
        return self.pickup_times[origin]

    def allocateFare(self, origin, cab):
        if self.reject:
            return False
        self.allocations.append(cab.number)
        cab._availableFares[origin] = SimpleNamespace(allocated=True)


class FareAllocationTests(unittest.TestCase):
    def prepare(self, times):
        self.origin, self.destination = (10, 0), (20, 0)
        self.cabs = [SimpleNamespace(number=100+i, currentLocation=(i, 0),
                     onDuty=True, _passenger=None, _availableFares={},
                     _account=256, _maxFareWait=50) for i in range(len(times))]
        self.world = TestWorld({cab.currentLocation: t for cab, t in zip(self.cabs, times)})
        service_map = {cab.currentLocation: {} for cab in self.cabs}
        service_map[self.origin] = {}
        self.central = Dispatcher(self.world, self.cabs, serviceMap=service_map)
        self.central.newFare(self.world, self.origin, self.destination, 0)
        self.fare = self.central._fareBoard[self.origin][self.destination][0]
        self.fare.bidders = list(range(len(times)))

    def allocate(self):
        self.central._allocateFare(self.origin, self.destination, 0)

    def test_single_bid_is_allocated_without_five_tick_wait(self):
        self.prepare([5]); self.allocate()
        self.assertEqual(self.world.allocations, [100])
        self.assertEqual(self.fare.taxi, 0)

    def test_faster_pickup_wins_when_counts_are_equal(self):
        self.prepare([6, 2]); self.allocate()
        self.assertEqual(self.world.allocations, [101])

    def test_fewer_assignments_wins_within_three_minutes(self):
        self.prepare([2, 5])
        self.central._allocationCounts[100] = 3
        self.allocate()
        self.assertEqual(self.world.allocations, [101])

    def test_fairness_does_not_exceed_pickup_tolerance(self):
        self.prepare([2, 6])
        self.central._allocationCounts[100] = 3
        self.allocate()
        self.assertEqual(self.world.allocations, [100])

    def test_busy_off_duty_and_unlocated_bidders_are_skipped(self):
        self.prepare([1, 1, 1, 4])
        self.cabs[0]._passenger = object()
        self.cabs[1].onDuty = False
        self.cabs[2].currentLocation = (-1, -1)
        self.allocate()
        self.assertEqual(self.world.allocations, [103])

    def test_existing_allocation_blocks_double_booking(self):
        self.prepare([1, 3])
        self.cabs[0]._availableFares['other'] = SimpleNamespace(allocated=True)
        self.allocate()
        self.assertEqual(self.world.allocations, [101])

    def test_blocked_unaffordable_and_late_pickups_are_skipped(self):
        self.prepare([-1, 10, 49])
        self.cabs[1]._account = 10
        self.allocate()
        self.assertEqual(self.world.allocations, [])
        self.assertEqual(self.fare.taxi, -1)

    def test_stale_and_duplicate_bids_do_not_cause_multiple_assignments(self):
        self.prepare([2])
        self.fare.bidders = [-1, 0, 0, 99]
        self.allocate(); self.allocate()
        self.assertEqual(self.world.allocations, [100])
        self.assertEqual(self.central._allocationCounts[100], 1)

    def test_rejected_assignment_is_not_recorded(self):
        self.prepare([2]); self.world.reject = True; self.allocate()
        self.assertEqual(self.fare.taxi, -1)
        self.assertEqual(self.central._allocationCounts, {})

    def test_zero_minute_pickup_is_allowed(self):
        self.prepare([0]); self.allocate()
        self.assertEqual(self.world.allocations, [100])

    def test_zero_slack_only_balances_equal_pickup_times(self):
        self.prepare([2, 3])
        self.central._allocationSlack = 0
        self.central._allocationCounts[100] = 5
        self.allocate()
        self.assertEqual(self.world.allocations, [100])


if __name__ == '__main__':
    unittest.main()
