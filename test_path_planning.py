"""check route validity and minimum cost on small graphs with known answers."""
import unittest
from taxi import Taxi


class PathPlanningTests(unittest.TestCase):
    def make_taxi(self, graph):
        return Taxi(world=None, taxi_num=100, service_area=graph, start_point=(0, 0))

    def test_cheaper_route_is_found_before_expensive_direct_route(self):
        a, b, c, d = (0, 0), (1, 0), (2, 0), (3, 0)
        graph = {a: {d: (2, 10), b: (2, 1)}, b: {c: (2, 1)},
                 c: {d: (2, 1)}, d: {}}
        self.assertEqual(self.make_taxi(graph)._planPath(a, d), [a, b, c, d])

    def test_later_cheaper_route_replaces_an_earlier_queue_entry(self):
        a, b, c, d = (0, 0), (1, 0), (2, 0), (3, 0)
        graph = {a: {b: (2, 8), c: (2, 1)}, c: {b: (2, 1)},
                 b: {d: (2, 1)}, d: {}}
        self.assertEqual(self.make_taxi(graph)._planPath(a, d), [a, c, b, d])

    def test_dead_end_destination_is_reached(self):
        a, b = (0, 0), (1, 0)
        graph = {a: {b: (2, 1)}, b: {a: (6, 1)}}
        self.assertEqual(self.make_taxi(graph)._planPath(a, b), [a, b])

    def test_equal_origin_and_destination(self):
        a = (0, 0)
        self.assertEqual(self.make_taxi({a: {}})._planPath(a, a), [a])

    def test_unreachable_destination(self):
        a, b = (0, 0), (1, 0)
        self.assertEqual(self.make_taxi({a: {}, b: {}})._planPath(a, b), [])

    def test_cycle_does_not_prevent_completion(self):
        a, b, c = (0, 0), (1, 0), (2, 0)
        graph = {a: {b: (2, 1)}, b: {a: (6, 1), c: (2, 1)}, c: {}}
        self.assertEqual(self.make_taxi(graph)._planPath(a, c), [a, b, c])

    def test_invalid_location_returns_no_route(self):
        cab = self.make_taxi({(0, 0): {}})
        self.assertEqual(cab._planPath((9, 9), (0, 0)), [])
        self.assertEqual(cab._planPath((0, 0), (9, 9)), [])

    def test_initial_entry_point_is_preserved(self):
        cab = self.make_taxi({(0, 0): {}})
        self.assertEqual(cab._planPath(None, (0, 0)), [(0, 0)])


if __name__ == '__main__':
    unittest.main()
