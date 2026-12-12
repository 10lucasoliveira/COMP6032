"""check route-based prices, bounds and exclusion of unavailable taxis."""
import unittest
from types import SimpleNamespace
from dispatcher import Dispatcher


class PriceWorld:
    def __init__(self, direct_time):
        self.direct_time = direct_time

    def getNode(self, x, y):
        return (x, y)

    def travelTime(self, origin, destination):
        return self.direct_time


class PriceTaxi:
    def __init__(self, location, pickup_steps, trip_steps):
        self.currentLocation = location
        self.pickup_steps = pickup_steps
        self.trip_steps = trip_steps
        self.onDuty = True
        self._passenger = None
        self._availableFares = {}

    def _planPath(self, origin, destination):
        steps = self.trip_steps if origin == (10, 0) else self.pickup_steps
        return [origin] * (steps + 1)


class FareCostingTests(unittest.TestCase):
    def prepare(self, direct=10, pickup=5, trip=20):
        self.world = PriceWorld(direct)
        self.cab = PriceTaxi((0, 0), pickup, trip)
        self.central = Dispatcher(self.world, [self.cab], serviceMap={(0, 0): {}})
        self.fare = SimpleNamespace(origin=(10, 0), destination=(20, 0))

    def test_quote_covers_route_pickup_and_margin_before_commission(self):
        self.prepare()
        self.assertAlmostEqual(self.central._costFare(self.fare), (5 + 20 + 20) / 0.9)

    def test_lower_bound(self):
        self.prepare(direct=1, pickup=0, trip=0)
        self.central._fareMargin = 0
        self.assertEqual(self.central._costFare(self.fare), 10)

    def test_upper_bound_for_short_journey(self):
        self.prepare(direct=2, pickup=20, trip=50)
        self.assertEqual(self.central._costFare(self.fare), 20)

    def test_absolute_upper_bound(self):
        self.prepare(direct=30, pickup=100, trip=100)
        self.assertEqual(self.central._costFare(self.fare), 150)

    def test_blocked_journey_retains_existing_fallback(self):
        self.prepare(direct=-1)
        self.assertEqual(self.central._costFare(self.fare), 150)

    def test_nearest_available_pickup_route_is_used(self):
        self.prepare(pickup=10)
        other = PriceTaxi((1, 0), 3, 20)
        self.central._taxis.append(other)
        self.central._map[(1, 0)] = {}
        self.assertAlmostEqual(self.central._costFare(self.fare), (3 + 20 + 20) / 0.9)

    def test_unavailable_taxis_do_not_supply_pickup_estimates(self):
        for condition in ['off_duty', 'passenger', 'allocated', 'invalid_location']:
            with self.subTest(condition=condition):
                self.prepare()
                if condition == 'off_duty':
                    self.cab.onDuty = False
                elif condition == 'passenger':
                    self.cab._passenger = object()
                elif condition == 'allocated':
                    self.cab._availableFares['other'] = SimpleNamespace(allocated=True)
                else:
                    self.cab.currentLocation = (-1, -1)
                self.assertAlmostEqual(self.central._costFare(self.fare), (25 + 20 + 20) / 0.9)

    def test_no_taxis_uses_explicit_fallback_estimates(self):
        self.prepare()
        self.central._taxis = []
        self.assertAlmostEqual(self.central._costFare(self.fare), (25 + 10 + 20) / 0.9)


if __name__ == '__main__':
    unittest.main()
