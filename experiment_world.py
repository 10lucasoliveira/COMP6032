"""record fare outcomes without changing the world's simulation decisions."""
from networld import NetWorld


class ExperimentWorld(NetWorld):
    fare_fields = ['call_time', 'origin_x', 'origin_y', 'destination_x', 'destination_y',
                   'price', 'status', 'quote_rejection', 'allocation_time',
                   'pickup_time', 'completion_time', 'taxi',
                   'expected_pickup_minutes', 'expected_trip_minutes',
                   'pickup_probability', 'delivery_probability', 'expected_return_gbp',
                   'realised_return_gbp', 'assignment_outcome', 'observed_return_at_end_gbp',
                   'predicted_type', 'predicted_price_cap']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fare_events = []
        self._fareRows = {}
        self._assignmentBalances = {}
        self._activeAssignments = {}

    def insertFare(self, node, fare):
        result = super().insertFare(node, fare)
        row = dict.fromkeys(self.fare_fields, '')
        row.update({'call_time': fare.calltime, 'origin_x': fare.origin[0], 'origin_y': fare.origin[1],
               'destination_x': fare.destination[0], 'destination_y': fare.destination[1],
               'price': 0, 'status': 'waiting', 'quote_rejection': '',
               'allocation_time': '', 'pickup_time': '', 'completion_time': '', 'taxi': ''})
        self.fare_events.append(row)
        self._fareRows[fare] = row
        return result

    def broadcastFare(self, origin, destination, price):
        fare = self._fareQ.get(origin)
        result = super().broadcastFare(origin, destination, price)
        if fare is not None and fare.destination == destination:
            row = self._fareRows[fare]
            row['price'] = fare.price
            predictions = getattr(self._dispatcher, '_pricePredictions', {})
            row.update(predictions.get((fare.calltime, fare.origin, fare.destination), {}))
            if fare.maxWait == 0:
                estimate = self.travelTime(self.getNode(*origin), self.getNode(*destination))
                row['quote_rejection'] = 'unreachable' if estimate < 0 else 'price'
        return result

    def allocateFare(self, origin, cab):
        result = super().allocateFare(origin, cab)
        if result is not False:
            fare = self._fareQ[origin]
            if cab in self._activeAssignments:
                self._finishAssignment(self._activeAssignments[cab], 'superseded', charge_tick=False)
            row = self._fareRows[fare]
            row['allocation_time'] = self.simTime
            row['taxi'] = cab.number
            self._assignmentBalances[fare] = (cab, cab._account)
            self._activeAssignments[cab] = fare
            estimate = getattr(cab, '_bidEstimates', {}).get((fare.calltime, fare.origin, fare.destination), {})
            for name in ['expected_pickup_minutes', 'expected_trip_minutes',
                         'pickup_probability', 'delivery_probability', 'expected_return_gbp']:
                row[name] = estimate.get(name, '')
        return result

    def removeFare(self, fare):
        row = self._fareRows[fare]
        if fare.enroute:
            row['status'] = 'enroute'
            row['pickup_time'] = self.simTime
        else:
            reason = row['quote_rejection'] or 'wait'
            row['status'] = 'cancelled_' + reason
            self._finishAssignment(fare, 'cancelled', charge_tick=True)
        return super().removeFare(fare)

    def completeFare(self, fare):
        row = self._fareRows[fare]
        row['status'] = 'completed'
        row['completion_time'] = self.simTime
        result = super().completeFare(fare)
        self._finishAssignment(fare, 'completed', charge_tick=True)
        return result

    def _finishAssignment(self, fare, outcome, charge_tick):
        if fare not in self._assignmentBalances:
            return
        cab, starting_balance = self._assignmentBalances[fare]
        if self._activeAssignments.get(cab) is not fare:
            return
        # completion is recorded before the taxi's final one-pound clock charge.
        final_charge = 1 if charge_tick and cab.onDuty else 0
        row = self._fareRows[fare]
        row['realised_return_gbp'] = cab._account - starting_balance - final_charge
        row['assignment_outcome'] = outcome
        del self._activeAssignments[cab]

    def finish_recording(self):
        for cab, fare in self._activeAssignments.items():
            starting_balance = self._assignmentBalances[fare][1]
            self._fareRows[fare]['observed_return_at_end_gbp'] = cab._account - starting_balance
