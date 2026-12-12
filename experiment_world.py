"""record fare outcomes without changing the world's simulation decisions."""
from networld import NetWorld


class ExperimentWorld(NetWorld):
    fare_fields = ['call_time', 'origin_x', 'origin_y', 'destination_x', 'destination_y',
                   'price', 'status', 'quote_rejection', 'allocation_time',
                   'pickup_time', 'completion_time', 'taxi']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fare_events = []
        self._fareRows = {}

    def insertFare(self, node, fare):
        result = super().insertFare(node, fare)
        row = {'call_time': fare.calltime, 'origin_x': fare.origin[0], 'origin_y': fare.origin[1],
               'destination_x': fare.destination[0], 'destination_y': fare.destination[1],
               'price': 0, 'status': 'waiting', 'quote_rejection': '',
               'allocation_time': '', 'pickup_time': '', 'completion_time': '', 'taxi': ''}
        self.fare_events.append(row)
        self._fareRows[fare] = row
        return result

    def broadcastFare(self, origin, destination, price):
        fare = self._fareQ.get(origin)
        result = super().broadcastFare(origin, destination, price)
        if fare is not None and fare.destination == destination:
            row = self._fareRows[fare]
            row['price'] = fare.price
            if fare.maxWait == 0:
                estimate = self.travelTime(self.getNode(*origin), self.getNode(*destination))
                row['quote_rejection'] = 'unreachable' if estimate < 0 else 'price'
        return result

    def allocateFare(self, origin, cab):
        result = super().allocateFare(origin, cab)
        if result is not False:
            row = self._fareRows[self._fareQ[origin]]
            row['allocation_time'] = self.simTime
            row['taxi'] = cab.number
        return result

    def removeFare(self, fare):
        row = self._fareRows[fare]
        if fare.enroute:
            row['status'] = 'enroute'
            row['pickup_time'] = self.simTime
        else:
            reason = row['quote_rejection'] or 'wait'
            row['status'] = 'cancelled_' + reason
        return super().removeFare(fare)

    def completeFare(self, fare):
        row = self._fareRows[fare]
        row['status'] = 'completed'
        row['completion_time'] = self.simTime
        return super().completeFare(fare)
