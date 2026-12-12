"""check transition estimates, expected delays and congestion detours."""
import unittest
from math import dist
from taxi import Taxi


class TrafficNode:
    def __init__(self, index):
        self.index = index
        self.traffic = 0
        self.maxTraffic = 8
        self.occupied = 0
        self.capacity = 2
        self.abandoned = False

    @property
    def haveSpace(self):
        return self.traffic < self.maxTraffic

    def abandon(self, direction, cab):
        self.abandoned = True


class TrafficWorld:
    def __init__(self, locations):
        self.simTime = 0
        self.nodes = {location: TrafficNode(location) for location in locations}

    def getNode(self, x, y):
        return self.nodes[(x, y)]

    def travelTime(self, origin, destination):
        if not origin.haveSpace or not destination.haveSpace:
            return -1
        return round((origin.traffic + destination.traffic + dist(origin.index, destination.index)) / 2)


class TrafficPlanningTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c, self.d = (0, 0), (1, 0), (0, 1), (1, 1)
        self.graph = {self.a: {self.b: (2, 1), self.c: (4, 1)},
                      self.b: {self.d: (4, 1)}, self.c: {self.d: (2, 1.2)}, self.d: {}}
        self.world = TrafficWorld(self.graph)
        self.cab = Taxi(self.world, 100, service_area=self.graph, start_point=self.a, traffic_planning=True)

    def test_observations_are_counted_once_per_tick(self):
        self.cab._observeTraffic()
        self.world.simTime = 1
        self.world.nodes[self.b].traffic = 8
        self.cab._observeTraffic()
        self.cab._observeTraffic()
        self.assertEqual(self.cab._trafficCounts[self.b], [[1, 2], [1, 1]])

    def test_prior_delay_is_bounded_sum_of_blocking_probabilities(self):
        self.cab._observeTraffic()
        self.assertAlmostEqual(self.cab._expectedDelay(self.b), 1 - 0.5**10)

    def test_persistent_blocking_increases_expected_delay(self):
        self.cab._observeTraffic()
        self.cab._trafficCounts[self.b] = [[1, 99], [1, 99]]
        self.assertGreater(self.cab._expectedDelay(self.b), 9)
        self.assertLess(self.cab._expectedDelay(self.b), 10)

    def test_current_congestion_changes_the_selected_route(self):
        self.world.nodes[self.b].traffic = 8
        self.assertEqual(self.cab._planPath(self.a, self.d), [self.a, self.c, self.d])

    def test_learned_probabilities_change_route_even_when_currently_clear(self):
        self.cab._observeTraffic()
        self.cab._trafficCounts[self.b] = [[1, 99], [1, 99]]
        self.cab._trafficCounts[self.c] = [[99, 1], [99, 1]]
        self.assertEqual(self.cab._planPath(self.a, self.d), [self.a, self.c, self.d])

    def test_deterministic_control_ignores_traffic_beliefs(self):
        self.cab._trafficPlanning = False
        self.world.nodes[self.b].traffic = 8
        self.assertEqual(self.cab._planPath(self.a, self.d), [self.a, self.b, self.d])

    def test_better_detour_releases_admission_and_resets_attempts(self):
        self.world.nodes[self.b].traffic = 8
        self.cab._loc = self.world.nodes[self.a]
        self.cab._nextLoc = self.world.nodes[self.b]
        self.cab._nextDirection = 0
        self.cab._path = [self.b, self.d]
        self.cab._entryAttempts = 5
        self.assertTrue(self.cab._abandonNext())
        self.assertTrue(self.world.nodes[self.b].abandoned)
        self.assertEqual(self.cab._path, [self.a, self.c, self.d])
        self.assertEqual(self.cab._entryAttempts, 0)

    def test_no_detour_keeps_the_existing_admission(self):
        self.cab._map[self.a] = {self.b: (2, 1)}
        self.cab._loc = self.world.nodes[self.a]
        self.cab._nextLoc = self.world.nodes[self.b]
        self.cab._path = [self.b, self.d]
        self.cab._entryAttempts = 5
        self.assertFalse(self.cab._abandonNext())
        self.assertFalse(self.world.nodes[self.b].abandoned)


if __name__ == '__main__':
    unittest.main()
