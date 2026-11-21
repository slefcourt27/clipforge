"""The learning part: a Bayesian logistic-regression ranker with Thompson sampling.

Each clip is a feature vector x. A thumbs up is y=1, a thumbs down y=0. We keep a
Gaussian belief over the weights w (mean `mean`, covariance `cov`), starting from
hand-set prior weights, and refit it from all ratings with a Laplace approximation.
To pick clips we *sample* one plausible w from that belief and rank by x.w: confident
weights barely move between samples, uncertain ones vary, which makes the ranker
try less-certain clips some of the time (exploration). This is a contextual bandit.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .candidates import FEATURES, PRIOR_WEIGHTS

PRIOR_VARIANCE = 1.0


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


@dataclass
class Ranker:
    mean: np.ndarray   # weights for [bias] + FEATURES
    cov: np.ndarray
    n_ratings: int = 0

    @classmethod
    def prior(cls) -> "Ranker":
        mean = np.array([0.0] + [PRIOR_WEIGHTS[f] for f in FEATURES])
        return cls(mean, np.eye(len(mean)) * PRIOR_VARIANCE, 0)

    @staticmethod
    def _design(X: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(X)
        return np.hstack([np.ones((X.shape[0], 1)), X])

    def fit(self, X: np.ndarray, y: np.ndarray, iters: int = 50) -> "Ranker":
        """MAP fit from the prior with Newton's method, then Laplace covariance."""
        prior = Ranker.prior()
        m0, P0 = prior.mean, np.linalg.inv(prior.cov)
        if len(y) == 0:
            return prior
        Z = self._design(X)
        w = m0.copy()
        for _ in range(iters):
            p = _sigmoid(Z @ w)
            grad = Z.T @ (p - y) + P0 @ (w - m0)
            H = (Z * (p * (1 - p))[:, None]).T @ Z + P0
            step = np.linalg.solve(H, grad)
            w -= step
            if np.max(np.abs(step)) < 1e-6:
                break
        p = _sigmoid(Z @ w)
        H = (Z * (p * (1 - p))[:, None]).T @ Z + P0
        return Ranker(w, np.linalg.inv(H), int(len(y)))

    def expected(self, X: np.ndarray) -> np.ndarray:
        """Predicted probability of a thumbs up, using the mean weights."""
        return _sigmoid(self._design(X) @ self.mean)

    def sample_scores(self, X: np.ndarray, rng: np.random.Generator, explore: float = 1.0) -> np.ndarray:
        """Thompson sampling: score with one random draw from the weight belief."""
        cov = self.cov * explore ** 2
        w = rng.multivariate_normal(self.mean, (cov + cov.T) / 2)
        return self._design(X) @ w

    def to_json(self) -> dict:
        return {"features": ["bias"] + FEATURES, "mean": self.mean.tolist(),
                "cov": self.cov.tolist(), "n_ratings": self.n_ratings}

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_json(), indent=2))

    @classmethod
    def load(cls, path: Path) -> "Ranker":
        if not path.exists():
            return cls.prior()
        d = json.loads(path.read_text())
        if d.get("features") != ["bias"] + FEATURES:
            return cls.prior()  # feature set changed; start over from the prior
        return cls(np.array(d["mean"]), np.array(d["cov"]), int(d.get("n_ratings", 0)))

    def weights(self) -> dict[str, float]:
        return dict(zip(["bias"] + FEATURES, map(float, self.mean)))
