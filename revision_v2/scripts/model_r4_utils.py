"""U1 uses the original B0 penalty grid and the extended logistic design."""

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression


class RestrictedCubic(BaseEstimator, TransformerMixin):
    def __init__(self, uo_index=None, quantiles=(0.05, 0.35, 0.65, 0.95)):
        self.uo_index = uo_index
        self.quantiles = quantiles

    def fit(self, X, y=None):
        self.n_features_in_ = X.shape[1]
        if self.uo_index is not None:
            v = np.asarray(X)[:, self.uo_index]
            self.knots_ = np.quantile(v, self.quantiles)
            if np.any(np.diff(self.knots_) <= 0):
                self.knots_ = np.linspace(v.min(), v.max(), 4)
            if np.any(np.diff(self.knots_) <= 0):
                raise ValueError("UO has insufficient variation for fixed spline")
        return self

    def transform(self, X):
        X = np.asarray(X, dtype=float)
        if self.uo_index is None:
            return X
        x = X[:, self.uo_index]
        k = self.knots_
        scale = (k[-1] - k[0]) ** 2

        def cube(t):
            return np.maximum(x - t, 0) ** 3

        nonlinear = [
            (
                cube(t)
                - cube(k[-2]) * (k[-1] - t) / (k[-1] - k[-2])
                + cube(k[-1]) * (k[-2] - t) / (k[-1] - k[-2])
            )
            / scale
            for t in k[:2]
        ]
        return np.column_stack([X, *nonlinear])


def candidates(name, c):
    assert name == "B0"
    return [
        dict(imputer="median", C=v, l1_ratio=r)
        for v in c["logistic_C"]
        for r in c["logistic_l1_ratio"]
    ]


def build(name, params, c, spec):
    assert (
        name == "E1" and not spec["clinical_features"] and params["imputer"] == "median"
    )
    return Pipeline(
        [
            ("input_scale", StandardScaler()),
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("basis", RestrictedCubic(0, tuple(c["spline_quantiles"]))),
            ("scale", StandardScaler()),
            (
                "model",
                LogisticRegression(
                    penalty="elasticnet",
                    solver="saga",
                    C=params["C"],
                    l1_ratio=params["l1_ratio"],
                    max_iter=20000,
                    tol=1e-6,
                    random_state=c["seed"],
                ),
            ),
        ]
    )
