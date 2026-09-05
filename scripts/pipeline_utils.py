"""Framework helpers; requires NumPy and scikit-learn.
Inputs are caller-supplied arrays; no filesystem access or hidden fit state.
Outputs are explicit arrays/scalars; caller controls storage and fixed seeds.
"""
import numpy as np
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
from sklearn.model_selection import StratifiedGroupKFold


def urine_rate(volume_ml, weight_kg, hours=18):
    volume, weight = np.asarray(volume_ml, dtype=float), np.asarray(weight_kg, dtype=float)
    if volume.shape != weight.shape or hours <= 0:
        raise ValueError('Matching shapes and a positive window are required')
    if not np.all(np.isfinite(volume)) or not np.all(np.isfinite(weight)):
        raise ValueError('Apply the declared observation/missingness policy first')
    if np.any(volume < 0) or np.any(weight <= 0):
        raise ValueError('Volume must be nonnegative and weight positive')
    return volume / weight / hours


def development_cutoff(rates):
    values = np.asarray(rates, dtype=float)
    if values.size == 0 or not np.all(np.isfinite(values)):
        raise ValueError('Finite development rates required')
    return float(np.quantile(values, .25))


def grouped_folds(labels, subjects, n_splits=5, seed=20260903):
    labels, subjects = np.asarray(labels), np.asarray(subjects)
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    for train, test in splitter.split(np.zeros(len(labels)), labels, groups=subjects):
        assert not set(subjects[train]) & set(subjects[test]), 'Subject leakage'
        yield train, test


def binary_metrics(labels, probabilities):
    y, p = np.asarray(labels), np.asarray(probabilities, dtype=float)
    if y.shape != p.shape or set(np.unique(y)) != {0, 1}:
        raise ValueError('Matching binary arrays with both outcome classes required')
    if not np.all(np.isfinite(p)) or np.any((p < 0) | (p > 1)):
        raise ValueError('Probabilities must be finite and in [0, 1]')
    return {'auroc': float(roc_auc_score(y, p)),
            'pr_auc_average_precision': float(average_precision_score(y, p)),
            'brier_score': float(brier_score_loss(y, p))}
