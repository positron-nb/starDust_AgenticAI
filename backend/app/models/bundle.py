"""Model containers shared by training and inference."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np


def to_matrix(rows: list[dict[str, float]], features: list[str]) -> np.ndarray:
    X = np.empty((len(rows), len(features)), dtype=np.float64)
    for i, r in enumerate(rows):
        X[i] = [r.get(f, np.nan) for f in features]
    return X


@dataclass
class TabularModel:
    """A fitted estimator (+ optional isotonic calibrator) and its feature order.

    ``impute`` holds training medians for estimators that cannot take NaN."""

    name: str
    estimator: Any
    features: list[str]
    calibrator: Optional[Any] = None
    impute: Optional[np.ndarray] = None
    classes: Optional[list[str]] = None

    def _prep(self, X: np.ndarray) -> np.ndarray:
        if self.impute is not None:
            X = np.where(np.isnan(X), self.impute, X)
        return X

    def raw_proba(self, X: np.ndarray) -> np.ndarray:
        return self.estimator.predict_proba(self._prep(X))

    def proba_pos(self, X: np.ndarray) -> np.ndarray:
        p = self.raw_proba(X)[:, 1]
        if self.calibrator is not None:
            p = self.calibrator.predict(p)
        return np.clip(p, 0.0, 1.0)

    def contributions(self, X: np.ndarray) -> Optional[np.ndarray]:
        """TreeSHAP log-odds contributions (LightGBM only); last column = bias."""
        booster = getattr(self.estimator, "booster_", None)
        if booster is None:
            return None
        return booster.predict(self._prep(X), pred_contrib=True)


@dataclass
class ModelBundle:
    version: str
    actor: TabularModel
    risk_full: TabularModel
    risk_no_mandate: TabularModel
    risk_behaviour: TabularModel
    risk_transaction: TabularModel
    policy_bias: float = 0.0
    policy_bias_no_mandate: float = 0.0
    meta: dict = field(default_factory=dict)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path, compress=3)

    @staticmethod
    def load(path: Path) -> "ModelBundle":
        return joblib.load(path)
