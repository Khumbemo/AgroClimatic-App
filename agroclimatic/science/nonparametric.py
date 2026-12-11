"""
Rank-based alternatives when ANOVA assumptions fail: Kruskal–Wallis (CRD) with Dunn's test and
Holm-adjusted p-values, and Friedman's test (RCBD). Verified against SciPy and scikit-posthocs.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from scipy import stats

from .anova import AnalysisError, compact_letters


@dataclass
class RankTest:
    name: str
    statistic: float
    df: int
    p: float
    medians: list[tuple[str, float, int]]
    """(level, median, n), highest median first."""
    pairs: list[tuple[str, str, float]]
    """(a, b, Holm-adjusted p) from Dunn's test (Kruskal–Wallis only)."""
    letters: dict[str, str]


def holm(pvalues: list[float]) -> list[float]:
    """Holm's step-down adjustment."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adj, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adj[i] = running
    return adj


def kruskal_dunn(groups: dict[str, list[float]]) -> RankTest:
    groups = {k: [v for v in vs if math.isfinite(v)] for k, vs in groups.items()}
    groups = {k: vs for k, vs in groups.items() if vs}
    if len(groups) < 2 or sum(len(v) for v in groups.values()) < len(groups) + 1:
        raise AnalysisError("Kruskal–Wallis needs at least two groups with values.")
    allv = np.concatenate([np.asarray(v, float) for v in groups.values()])
    if np.ptp(allv) == 0:
        raise AnalysisError("All values are equal; there is nothing to rank.")
    h = stats.kruskal(*groups.values())
    ranks = stats.rankdata(allv)
    n = len(allv)
    _, counts = np.unique(allv, return_counts=True)
    tie = float(np.sum(counts**3 - counts))
    mean_rank, sizes, start = {}, {}, 0
    for k, vs in groups.items():
        mean_rank[k], sizes[k] = float(ranks[start : start + len(vs)].mean()), len(vs)
        start += len(vs)
    keys = sorted(groups)
    raw, pairs = [], []
    for a, b in itertools.combinations(keys, 2):
        # Dunn (1964) z with tie correction
        var = (n * (n + 1) / 12 - tie / (12 * (n - 1))) * (1 / sizes[a] + 1 / sizes[b])
        z = abs(mean_rank[a] - mean_rank[b]) / math.sqrt(var)
        raw.append(2 * stats.norm.sf(z))
        pairs.append((a, b))
    adj = holm(raw)
    medians = sorted(((k, float(np.median(v)), len(v)) for k, v in groups.items()), key=lambda m: -m[1])
    sig = {frozenset(pr): p < 0.05 for pr, p in zip(pairs, adj, strict=True)}
    letters = compact_letters([m[0] for m in medians], lambda a, b: sig.get(frozenset((a, b)), False))
    return RankTest(
        "Kruskal–Wallis",
        float(h.statistic),
        len(groups) - 1,
        float(h.pvalue),
        medians,
        [(a, b, p) for (a, b), p in zip(pairs, adj, strict=True)],
        letters,
    )


def friedman(blocks: dict, treatments: list[str]) -> RankTest:
    """blocks: {block: {treatment: value}}; only complete blocks are used."""
    complete = [b for b in blocks.values() if all(t in b and math.isfinite(b[t]) for t in treatments)]
    if len(treatments) < 3 or len(complete) < 2:
        raise AnalysisError("Friedman's test needs at least three treatments and two complete blocks.")
    res = stats.friedmanchisquare(*[[b[t] for b in complete] for t in treatments])
    medians = sorted(
        ((t, float(np.median([b[t] for b in complete])), len(complete)) for t in treatments), key=lambda m: -m[1]
    )
    return RankTest("Friedman", float(res.statistic), len(treatments) - 1, float(res.pvalue), medians, [], {})
