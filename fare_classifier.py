"""lecture 8 k-nearest neighbours using only observed journey coordinates."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import random

import numpy as np

model_k = 1
split_seed = 6032
dataset_sha256 = '43c6a1ab55bc2c63c697fa4a1d0c06e4d4d5f9824030c3e803f62684db0648cf'


def load_data(path):
    rows = []
    with Path(path).open(newline='', encoding='utf-8-sig') as file:
        for row in csv.DictReader(file):
            if row['FareType'] == 'FareType':
                continue
            rows.append(dict(label=row['FareType'],
                coordinates=[float(row[key]) for key in ['originX', 'originY', 'destX', 'destY']],
                max_cost=float(row['MaxCost'])))
    return rows


def split_data(rows, seed=6032):
    groups = {}
    for index, row in enumerate(rows):
        groups.setdefault(row['label'], []).append(index)
    rng = random.Random(seed)
    splits = {'train': [], 'validation': [], 'test': []}
    for label in sorted(groups):
        indices = groups[label]
        rng.shuffle(indices)
        first, second = int(.70 * len(indices)), int(.85 * len(indices))
        splits['train'].extend(indices[:first])
        splits['validation'].extend(indices[first:second])
        splits['test'].extend(indices[second:])
    return splits


class FareClassifier:
    def __init__(self, rows, k):
        self.k = k
        self.coordinates = np.array([row['coordinates'] for row in rows])
        self.minimum = self.coordinates.min(axis=0)
        self.scale = np.maximum(self.coordinates.max(axis=0) - self.minimum, 1)
        self.features = (self.coordinates - self.minimum) / self.scale
        self.labels = [row['label'] for row in rows]
        self.cost_ratios = {}
        for row in rows:
            x, y, dx, dy = row['coordinates']
            distance = max(1, ((x-dx)**2 + (y-dy)**2)**.5)
            self.cost_ratios.setdefault(row['label'], []).append(row['max_cost'] / distance)
        self.price_ratios = {label: float(np.median(values)) for label, values in self.cost_ratios.items()}

    def neighbours(self, coordinates, count):
        point = (np.array(coordinates) - self.minimum) / self.scale
        distances = np.sum((self.features - point)**2, axis=1)
        return np.argsort(distances, kind='stable')[:count]

    def predict(self, coordinates):
        nearest = self.neighbours(coordinates, self.k)
        votes = Counter(self.labels[index] for index in nearest)
        # resolve tied votes by the nearest example of a tied class.
        maximum = max(votes.values())
        return next(self.labels[index] for index in nearest if votes[self.labels[index]] == maximum)

    def price_cap(self, origin, destination, consensus=1):
        label = self.predict([*origin, *destination])
        if consensus > 1:
            nearest = self.neighbours([*origin, *destination], consensus)
            if len(nearest) < consensus or any(self.labels[index] != label for index in nearest):
                return label, None
        distance = max(1, sum((a-b)**2 for a,b in zip(origin, destination))**.5)
        return label, self.price_ratios[label] * distance


def scores(model, rows):
    correct = Counter()
    counts = Counter(row['label'] for row in rows)
    confusion = Counter()
    for row in rows:
        predicted = model.predict(row['coordinates'])
        confusion[row['label'], predicted] += 1
        correct[row['label']] += predicted == row['label']
    return {'accuracy': sum(correct.values()) / len(rows),
            'mean_class_recall': sum(correct[label]/count for label,count in counts.items())/len(counts),
            'recall': {label: correct[label]/counts[label] for label in sorted(counts)},
            'confusion': [{'actual': a, 'predicted': p, 'count': n} for (a,p),n in sorted(confusion.items())]}


def train(path, output):
    rows = load_data(path)
    splits = split_data(rows)
    training = [rows[index] for index in splits['train']]
    validation = [rows[index] for index in splits['validation']]
    candidates = []
    for k in [1, 3, 5, 9, 15, 25]:
        result = scores(FareClassifier(training, k), validation)
        candidates.append({'k': k, 'accuracy': result['accuracy'], 'mean_class_recall': result['mean_class_recall']})
    selected = max(candidates, key=lambda row: (row['accuracy'], row['k']))['k']
    model = FareClassifier(training, selected)
    majority = Counter(row['label'] for row in training).most_common(1)[0][0]
    report = {'seed': 6032, 'split_counts': {name: len(indices) for name,indices in splits.items()},
        'class_counts': dict(Counter(row['label'] for row in rows)), 'candidates': candidates,
        'selected_k': selected, 'validation': scores(model, validation),
        'test': scores(model, [rows[index] for index in splits['test']]),
        'majority_label': majority,
        'majority_test_accuracy': sum(rows[index]['label'] == majority for index in splits['test']) / len(splits['test']),
        'source_sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        'features': ['originX', 'originY', 'destX', 'destY'],
        'scaling': 'min-max fitted on training coordinates only',
        'pricing': 'training median max cost per straight-line distance, grouped by predicted class'}
    output.mkdir(parents=True, exist_ok=True)
    (output / 'classifier_evaluation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    with (output / 'data_split.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(['row_index', 'split'])
        for name, indices in splits.items():
            writer.writerows((index, name) for index in indices)
    print(json.dumps({key: report[key] for key in ['split_counts', 'selected_k', 'candidates', 'majority_test_accuracy']}))
    print('test accuracy:', report['test']['accuracy'], 'mean class recall:', report['test']['mean_class_recall'])


def load_model():
    folder = Path(__file__).resolve().parent
    path = folder / 'faretypes.csv'
    if hashlib.sha256(path.read_bytes()).hexdigest() != dataset_sha256:
        raise ValueError('faretypes.csv changed; re-evaluate the classifier before updating its settings')
    rows = load_data(path)
    indices = split_data(rows, split_seed)['train']
    return FareClassifier([rows[index] for index in indices], model_k)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('results/task3c_classifier'))
    args = parser.parse_args()
    train(Path(__file__).with_name('faretypes.csv'), args.output)
