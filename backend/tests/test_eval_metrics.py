from eval.metrics import compute_metrics, normalize_label


def test_normalize_label_maps_common_answers():
    assert normalize_label('Bug') == 'bug'
    assert normalize_label('feature request') == 'enhancement'
    assert normalize_label('docs') == 'documentation'
    assert normalize_label('CVE') == 'security'
    assert normalize_label('question') == 'question'
    assert normalize_label('something else') == 'unmapped'


def test_compute_metrics_reports_precision_and_recall():
    expected = ['bug', 'bug', 'enhancement', 'documentation', 'security']
    predicted = ['bug', 'enhancement', 'enhancement', 'documentation', 'question']

    metrics = compute_metrics(expected, predicted)

    assert metrics['per_label']['bug']['support'] == 2
    assert metrics['per_label']['bug']['precision'] == 1.0
    assert metrics['per_label']['bug']['recall'] == 0.5

    assert metrics['per_label']['enhancement']['precision'] == 0.5
    assert metrics['per_label']['enhancement']['recall'] == 1.0

    assert metrics['per_label']['security']['precision'] is None
    assert metrics['per_label']['security']['recall'] == 0.0

    assert metrics['accuracy'] == 0.6
    assert metrics['micro_precision'] == 0.6
    assert metrics['micro_recall'] == 0.6
    assert len(metrics['wrong_predictions']) == 2
