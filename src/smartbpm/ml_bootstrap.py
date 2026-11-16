"""Case-level percentile bootstrap confidence intervals (pre-registered in docs/LOCKED_TEST_PROTOCOL.md §2).

Method: resample the cases with replacement (same size), `numpy.random.default_rng(seed)`, recompute each metric,
and take the 2.5th / 97.5th percentiles (numpy 'linear' method). Resamples that contain only one class make AP and
ROC-AUC undefined; they are skipped for every metric and counted, never silently imputed. Point estimates come from
`ml_evaluation.evaluate`, so they are identical to the reported metrics. No fitting happens here.
"""
import numpy as np
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score

from smartbpm.ml_evaluation import checked_outcomes, evaluate

METRICS = ('average_precision', 'roc_auc', 'precision', 'recall', 'f1')
METHOD = ('Case-level percentile bootstrap: resample cases with replacement (same size), recompute each metric, '
          '2.5th/97.5th percentiles; single-class resamples skipped and counted.')


def _metrics(y, p, threshold):
    predicted = (p >= threshold).astype('int8')
    return {'average_precision': average_precision_score(y, p), 'roc_auc': roc_auc_score(y, p),
            'precision': precision_score(y, predicted, zero_division=0),
            'recall': recall_score(y, predicted, zero_division=0), 'f1': f1_score(y, predicted, zero_division=0)}


def bootstrap_ci(y, probabilities, decision_threshold, n_resamples=2000, seed=42, level=0.95):
    y, p = checked_outcomes(y, probabilities)
    if type(n_resamples) is not int or not 100 <= n_resamples <= 100_000:
        raise ValueError('Use 100 to 100,000 bootstrap resamples')
    if not 0 < level < 1 or not 0 <= decision_threshold <= 1:
        raise ValueError('Invalid confidence level or decision threshold')
    if len(np.unique(y)) < 2:
        raise ValueError('Both classes are required for AP and ROC-AUC')
    point = evaluate(y, p, decision_threshold)
    rng = np.random.default_rng(seed)
    samples, skipped = {m: [] for m in METRICS}, 0
    for _ in range(n_resamples):
        index = rng.integers(0, len(y), size=len(y))
        yy, pp = y[index], p[index]
        if yy.min() == yy.max():
            skipped += 1
            continue
        for name, value in _metrics(yy, pp, decision_threshold).items():
            samples[name].append(value)
    tail = (1 - level) / 2 * 100
    intervals = {}
    for name in METRICS:
        values = np.asarray(samples[name], dtype=float)
        low, high = np.percentile(values, [tail, 100 - tail])
        intervals[name] = {'point': point[name], 'low': float(low), 'high': float(high)}
    return {'method': METHOD, 'n_resamples': n_resamples, 'used_resamples': n_resamples - skipped,
            'skipped_single_class_resamples': skipped, 'seed': seed, 'level': level,
            'decision_threshold': float(decision_threshold), 'cases': len(y), 'intervals': intervals}
