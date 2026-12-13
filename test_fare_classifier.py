"""check nearest-neighbour voting, data separation and predictive pricing."""
import unittest
from types import SimpleNamespace
from fare_classifier import FareClassifier, load_data, split_data, load_model
from pathlib import Path
import test_fare_costing


def example(label, coordinates, cost=20):
    return {'label': label, 'coordinates': coordinates, 'max_cost': cost}


class ClassifierTests(unittest.TestCase):
    def test_nearest_example_supplies_class(self):
        model = FareClassifier([example('rich', [0, 0, 10, 0]),
                                example('budget', [40, 40, 49, 49])], 1)
        self.assertEqual(model.predict([1, 0, 10, 0]), 'rich')

    def test_majority_vote_overrides_nearest(self):
        model = FareClassifier([example('rich', [0, 0, 10, 0]),
                                example('budget', [1, 1, 10, 0]),
                                example('budget', [2, 2, 10, 0])], 3)
        self.assertEqual(model.predict([0, 0, 10, 0]), 'budget')

    def test_price_estimate_scales_training_class_cost(self):
        model = FareClassifier([example('budget', [0, 0, 10, 0], 20)], 1)
        label, cap = model.price_cap((0, 0), (5, 0))
        self.assertEqual(label, 'budget')
        self.assertEqual(cap, 10)

    def test_constant_features_have_finite_scale(self):
        model = FareClassifier([example('rich', [0, 0, 10, 0])], 1)
        self.assertTrue(all(model.scale > 0))

    def test_guarded_cap_is_withheld_when_neighbours_disagree(self):
        model = FareClassifier([example('rich', [0, 0, 10, 0]),
                                example('budget', [1, 1, 10, 0]),
                                example('rich', [2, 2, 10, 0])], 1)
        label, cap = model.price_cap((0, 0), (10, 0), consensus=3)
        self.assertEqual(label, 'rich')
        self.assertIsNone(cap)

    def test_guarded_cap_is_used_when_three_neighbours_agree(self):
        model = FareClassifier([example('budget', [x, 0, x+10, 0]) for x in [0, 1, 2]], 1)
        label, cap = model.price_cap((0, 0), (5, 0), consensus=3)
        self.assertEqual(label, 'budget')
        self.assertEqual(cap, 10)

    def test_split_is_disjoint_complete_and_repeatable(self):
        rows = load_data(Path(__file__).with_name('faretypes.csv'))
        split = split_data(rows)
        self.assertEqual(split, split_data(rows))
        sets = [set(values) for values in split.values()]
        self.assertEqual(sum(map(len, sets)), len(rows))
        self.assertEqual(len(set.union(*sets)), len(rows))
        for i in range(3):
            for j in range(i):
                self.assertFalse(sets[i] & sets[j])
        for values in split.values():
            self.assertEqual({rows[index]['label'] for index in values}, {row['label'] for row in rows})

    def test_runtime_model_uses_only_training_examples(self):
        model = load_model()
        self.assertEqual(len(model.labels), 2617)
        self.assertEqual(model.k, 1)


class PredictivePriceTests(unittest.TestCase):
    def prepare(self, cap):
        fixture = test_fare_costing.FareCostingTests()
        fixture.prepare()
        self.central, self.fare = fixture.central, fixture.fare
        self.fare.calltime = 0
        self.central._fareModel = SimpleNamespace(price_cap=lambda origin, destination: ('budget', cap))

    def test_class_cap_reduces_quote_within_viable_range(self):
        self.prepare(40)
        self.assertEqual(self.central._costFare(self.fare), 40)
        record = self.central._pricePredictions[0, self.fare.origin, self.fare.destination]
        self.assertEqual(record['predicted_type'], 'budget')

    def test_very_low_cap_does_not_remove_taxi_cost_floor(self):
        self.prepare(1)
        self.assertAlmostEqual(self.central._costFare(self.fare), (5+20+3+2)/.9)

    def test_high_cap_keeps_existing_quote(self):
        self.prepare(1000)
        self.assertAlmostEqual(self.central._costFare(self.fare), (5+20+20)/.9)

    def test_uncertain_prediction_keeps_existing_quote(self):
        self.prepare(None)
        self.assertAlmostEqual(self.central._costFare(self.fare), (5+20+20)/.9)


if __name__ == '__main__':
    unittest.main()
