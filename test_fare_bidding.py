"""check commission, route costs, traffic risk and cancelled pickup handling."""
import unittest
from types import SimpleNamespace
from taxi import Taxi, FareInfo


class BidWorld:
    def __init__(self, graph):
        self.simTime = 0
        self.nodes = {location: SimpleNamespace(index=location, traffic=0, haveSpace=True,
                     occupied=0, capacity=2) for location in graph}

    def getNode(self, x, y):
        return self.nodes[(x, y)]

    def travelTime(self, origin, destination):
        return 2


class FareBiddingTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c, self.d = (0, 0), (1, 0), (2, 0), (3, 0)
        graph = {self.a: {self.b: (2, 1)}, self.b: {self.a: (6, 1), self.c: (2, 1)},
                 self.c: {self.b: (6, 1), self.d: (2, 1)}, self.d: {self.c: (6, 1)}}
        self.world = BidWorld(graph)
        self.cab = Taxi(self.world, 100, service_area=graph, start_point=self.a)
        self.cab._loc = self.world.nodes[self.a]
        self.cab.onDuty = True
        self.cab._account = 256

    def test_positive_net_contribution_is_bid(self):
        self.assertTrue(self.cab._bidOnFare(0, self.b, self.d, 40))
        estimate = self.cab._bidEstimates[0, self.b, self.d]
        self.assertEqual(estimate['expected_pickup_minutes'], 3)
        self.assertEqual(estimate['expected_trip_minutes'], 3)
        self.assertEqual(estimate['expected_return_gbp'], 30)

    def test_commission_can_make_an_offer_unprofitable(self):
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 6.5))
        self.cab._expectedBidding = False
        self.assertTrue(self.cab._bidOnFare(0, self.b, self.d, 6.5))

    def test_pickup_at_current_location_is_allowed(self):
        self.assertTrue(self.cab._bidOnFare(0, self.a, self.d, 40))

    def test_same_origin_and_destination_is_rejected(self):
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.b, 40))

    def test_insufficient_working_balance_is_rejected(self):
        self.cab._account = 6
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 40))

    def test_insufficient_pickup_time_is_rejected(self):
        self.assertFalse(self.cab._bidOnFare(-49, self.b, self.d, 40))

    def test_busy_and_already_allocated_taxis_do_not_bid(self):
        self.cab._passenger = object()
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 40))
        self.cab._passenger = None
        self.cab._availableFares['other'] = SimpleNamespace(allocated=True)
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 40))

    def test_unreachable_journey_is_rejected(self):
        self.cab._map[self.b] = {}
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 40))

    def test_persistent_blocking_can_make_an_offer_unprofitable(self):
        self.cab._trafficPlanning = True
        self.cab._observeTraffic()
        for location in self.cab._map:
            self.cab._trafficCounts[location] = [[1, 99], [1, 99]]
        self.cab._trafficDelay = {}
        self.assertFalse(self.cab._bidOnFare(0, self.b, self.d, 40))
        estimate = self.cab._bidEstimates[0, self.b, self.d]
        self.assertGreaterEqual(estimate['pickup_probability'], 0)
        self.assertLessEqual(estimate['delivery_probability'], 1)

    def test_cancelled_allocation_releases_the_old_route(self):
        info = FareInfo(self.d, 40)
        info.allocated = True
        self.cab._availableFares[0, self.b[0], self.b[1]] = info
        self.cab._path = [self.a, self.b]
        released = []
        self.cab._nextLoc = SimpleNamespace(admitted=lambda cab: 1,
            abandon=lambda direction, cab: released.append(True))
        self.cab.recvMsg(Taxi.FARE_CANCEL, origin=self.b)
        self.assertEqual(released, [True])
        self.assertEqual(self.cab._path, [])
        self.assertIsNone(self.cab._nextLoc)

    def test_unallocated_cancellation_does_not_clear_another_route(self):
        self.cab._availableFares[0, self.b[0], self.b[1]] = FareInfo(self.d, 40)
        self.cab._path = [self.a, self.b]
        self.cab.recvMsg(Taxi.FARE_CANCEL, origin=self.b)
        self.assertEqual(self.cab._path, [self.a, self.b])


if __name__ == '__main__':
    unittest.main()
