"""Label normalization and precision/recall for the evaluation set."""
import re

LABELS = ('bug', 'enhancement', 'documentation', 'question', 'security')

# The model may answer with a GitHub label or a close synonym.
ALIASES = {
    'bug': 'bug',
    'bugs': 'bug',
    'bug_report': 'bug',
    'defect': 'bug',
    'regression': 'bug',
    'enhancement': 'enhancement',
    'enhancements': 'enhancement',
    'feature': 'enhancement',
    'features': 'enhancement',
    'feature_request': 'enhancement',
    'new_feature': 'enhancement',
    'improvement': 'enhancement',
    'documentation': 'documentation',
    'document': 'documentation',
    'docs': 'documentation',
    'doc': 'documentation',
    'question': 'question',
    'questions': 'question',
    'support': 'question',
    'security': 'security',
    'security_issue': 'security',
    'vulnerability': 'security',
    'vulnerabilities': 'security',
    'cve': 'security',
}


def normalize_label(value):
    """Map a free-form label to one taxonomy label, or 'unmapped'."""
    key = re.sub(r'[^a-z0-9]+', '_', str(value or '').lower()).strip('_')
    if key in ALIASES:
        return ALIASES[key]
    for label in LABELS:
        if key.startswith(label):
            return label
    return 'unmapped'


def _ratio(numerator, denominator):
    return None if denominator == 0 else numerator / denominator


def compute_metrics(expected, predicted):
    """Return per-label and overall precision/recall.

    Each item has exactly one true label and one predicted label.
    """
    if len(expected) != len(predicted):
        raise ValueError('expected and predicted must have the same length')

    pairs = list(zip(expected, predicted))
    per_label = {}
    for label in LABELS:
        true_positive = sum(1 for truth, guess in pairs if truth == label and guess == label)
        false_positive = sum(1 for truth, guess in pairs if truth != label and guess == label)
        false_negative = sum(1 for truth, guess in pairs if truth == label and guess != label)
        per_label[label] = {
            'support': sum(1 for truth, _ in pairs if truth == label),
            'true_positive': true_positive,
            'false_positive': false_positive,
            'false_negative': false_negative,
            'precision': _ratio(true_positive, true_positive + false_positive),
            'recall': _ratio(true_positive, true_positive + false_negative),
        }

    total_positive = sum(row['true_positive'] for row in per_label.values())
    total_false_positive = sum(row['false_positive'] for row in per_label.values())
    total_false_negative = sum(row['false_negative'] for row in per_label.values())

    scored = [row for row in per_label.values() if row['support'] > 0]
    precisions = [row['precision'] for row in scored if row['precision'] is not None]
    recalls = [row['recall'] for row in scored if row['recall'] is not None]

    return {
        'count': len(pairs),
        'per_label': per_label,
        'accuracy': _ratio(sum(1 for truth, guess in pairs if truth == guess), len(pairs)),
        'micro_precision': _ratio(total_positive, total_positive + total_false_positive),
        'micro_recall': _ratio(total_positive, total_positive + total_false_negative),
        'macro_precision': _ratio(sum(precisions), len(precisions)),
        'macro_recall': _ratio(sum(recalls), len(recalls)),
        'unmapped': sum(1 for _, guess in pairs if guess == 'unmapped'),
        'wrong_predictions': [
            {'expected': truth, 'predicted': guess}
            for truth, guess in pairs
            if truth != guess
        ],
    }
