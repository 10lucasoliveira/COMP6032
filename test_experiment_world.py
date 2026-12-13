"""check that fare recording distinguishes observed cancellation outcomes."""
import unittest
from types import SimpleNamespace
from networld import junctionDef
from fare import Fare
from experiment_world import ExperimentWorld


class RecordedTaxi:
    FARE_ADVICE = 1
    FARE_ALLOC = 2
    FARE_PAY = 3

    def __init__(self):
        self.number = 100
        self.onDuty = True
        self._account = 256
        self._bidEstimates = {}

    def recvMsg(self, message, **args):
        if message == self.FARE_PAY:
            self._account += args['amount']


class ExperimentWorldTests(unittest.TestCase):
    def setUp(self):
        nodes = [junctionDef(0, 0, 2, True, fareProb=0), junctionDef(2, 0, 2, True, fareProb=0)]
        self.world = ExperimentWorld(3, 1, jctNodes=nodes)
        self.origin = self.world.getNode(0, 0)
        self.destination = self.world.getNode(2, 0)
        self.fare = Fare(self.world, self.origin, self.destination, 0, 5, cost_ceiling=10)
        self.world.insertFare(self.origin, self.fare)

    def test_timeout_is_recorded_separately(self):
        self.world._time = 6
        self.world.removeFare(self.fare)
        self.assertEqual(self.world.fare_events[0]['status'], 'cancelled_wait')

    def test_price_rejection_is_not_counted_as_timeout(self):
        self.world.broadcastFare((0, 0), (2, 0), 20)
        self.world.removeFare(self.fare)
        self.assertEqual(self.world.fare_events[0]['status'], 'cancelled_price')

    def test_negative_time_estimate_is_recorded_separately(self):
        self.origin._traffic = self.origin.maxTraffic
        self.world.broadcastFare((0, 0), (2, 0), 5)
        self.world.removeFare(self.fare)
        self.assertEqual(self.world.fare_events[0]['status'], 'cancelled_unreachable')

    def test_pickup_and_completion_keep_original_coordinates(self):
        self.world.broadcastFare((0, 0), (2, 0), 5)
        paid = []
        cab = SimpleNamespace(FARE_PAY=3, recvMsg=lambda message, **args: paid.append(args['amount']))
        self.fare.assignTaxi(cab)
        self.world._time = 2
        self.fare.pickUp(cab)
        self.fare.dropOff()
        self.world._dispatcher = SimpleNamespace(recvPayment=lambda parent, amount: paid.append(amount))
        self.world._time = 5
        self.world.completeFare(self.fare)
        row = self.world.fare_events[0]
        self.assertEqual(row['status'], 'completed')
        self.assertEqual((row['origin_x'], row['origin_y']), (0, 0))
        self.assertEqual(row['pickup_time'], 2)
        self.assertEqual(row['completion_time'], 5)
        self.assertAlmostEqual(sum(paid), 5)

    def test_realised_return_includes_the_completion_tick_cost(self):
        cab = RecordedTaxi()
        self.world._taxis[cab] = (None, -1)
        self.world.broadcastFare((0, 0), (2, 0), 5)
        self.world.allocateFare((0, 0), cab)
        self.world._time = 2
        self.fare.pickUp(cab)
        self.fare.dropOff()
        self.world._dispatcher = SimpleNamespace(recvPayment=lambda parent, amount: None)
        self.world._time = 4
        cab._account = 253
        self.world.completeFare(self.fare)
        self.assertAlmostEqual(self.world.fare_events[0]['realised_return_gbp'], 0.5)

    def test_realised_return_for_cancelled_assignment(self):
        cab = RecordedTaxi()
        self.world._taxis[cab] = (None, -1)
        self.world.allocateFare((0, 0), cab)
        cab._account = 253
        self.world.removeFare(self.fare)
        self.assertEqual(self.world.fare_events[0]['realised_return_gbp'], -4)

    def test_reassignment_closes_old_costs_without_double_counting(self):
        cab = RecordedTaxi()
        self.world._taxis[cab] = (None, -1)
        self.world.allocateFare((0, 0), cab)
        other = Fare(self.world, self.destination, self.origin, 2, 5, cost_ceiling=10)
        self.world.insertFare(self.destination, other)
        cab._account = 254
        self.world.allocateFare((2, 0), cab)
        cab._account = 250
        self.world.removeFare(self.fare)
        self.assertEqual(self.world.fare_events[0]['realised_return_gbp'], -2)
        self.assertEqual(self.world.fare_events[0]['assignment_outcome'], 'superseded')


if __name__ == '__main__':
    unittest.main()
