"""
Model terms and effect-coded design matrices for the trial designs, shared by the binomial model
(glm_binomial.py) and the repeated-measures / mixed-model analysis (repeated.py).

Effect (sum-to-zero) coding: a factor with levels L1..Lk gets k − 1 columns; level j < k has 1 in
column j, level k has −1 in every column. With this coding the intercept is the unweighted mean of
the level effects, and averaging any term over the levels of another factor gives zero, so an
estimated marginal mean is simply intercept + the level's own effects.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Term:
    name: str
    factors: tuple[str, ...]
    nuisance: bool = False
    """Blocking terms (block, row, column): fitted, but not tested or compared."""


# Factor names refer to keys produced by `factor_values`.
DESIGN_TERMS: dict[str, list[Term]] = {
    "CRD": [Term("Treatment", ("treatment",))],
    "RCBD": [Term("Block", ("block",), True), Term("Treatment", ("treatment",))],
    "Latin_Square": [Term("Row", ("row",), True), Term("Column", ("col",), True), Term("Treatment", ("treatment",))],
    "Factorial": [
        Term("Block", ("block",), True),
        Term("Factor A", ("treatment",)),
        Term("Factor B", ("subTreatment",)),
        Term("A × B", ("treatment", "subTreatment")),
    ],
}


class ModelError(ValueError):
    """Readable reason the data cannot be analysed with this model."""


def factor_values(obs: dict) -> dict[str, str]:
    return {k: str(obs[k]) for k in ("block", "row", "col", "treatment", "subTreatment") if obs.get(k) is not None}


def levels_of(rows: Sequence[dict], factor: str) -> list[str]:
    """Levels in order of first appearance (treatments keep the order they were entered in)."""
    seen: dict[str, None] = {}
    for r in rows:
        seen.setdefault(r[factor], None)
    return list(seen)


def effect_code(levels: Sequence[str]) -> dict[str, np.ndarray]:
    k = len(levels)
    codes = {}
    for j, lev in enumerate(levels):
        v = np.zeros(k - 1)
        if j < k - 1:
            v[j] = 1.0
        else:
            v[:] = -1.0
        codes[lev] = v
    return codes


def term_columns(term: Term, row: dict, codes: dict[str, dict[str, np.ndarray]]) -> np.ndarray:
    out = np.ones(1)
    for f in term.factors:
        out = np.kron(out, codes[f][row[f]])
    return out


@dataclass
class Design:
    X: np.ndarray
    terms: list[Term]
    slices: dict[str, slice]
    """Columns of X belonging to each term (the intercept is column 0)."""
    levels: dict[str, list[str]]
    codes: dict[str, dict[str, np.ndarray]]

    def row_for(self, term_levels: dict[str, str], term: Term) -> np.ndarray:
        """Contrast row of an estimated marginal mean: intercept + the effects of `term` and its sub-terms."""
        L = np.zeros(self.X.shape[1])
        L[0] = 1.0
        for t in self.terms:
            if set(t.factors) <= set(term.factors):
                L[self.slices[t.name]] = term_columns(t, term_levels, self.codes)
        return L


def build(rows: Sequence[dict], terms: Sequence[Term]) -> Design:
    """Design matrix with an intercept and effect-coded columns for each term, in the given order."""
    factors = sorted({f for t in terms for f in t.factors})
    for f in factors:
        if any(f not in r for r in rows):
            raise ModelError(f"Some plots have no {f}.")
    levels = {f: levels_of(rows, f) for f in factors}
    for t in terms:
        for f in t.factors:
            if len(levels[f]) < 2:
                raise ModelError(f"{t.name} needs at least two levels.")
    codes = {f: effect_code(levels[f]) for f in factors}
    blocks, slices, start = [np.ones((len(rows), 1))], {}, 1
    for t in terms:
        cols = np.array([term_columns(t, r, codes) for r in rows])
        slices[t.name] = slice(start, start + cols.shape[1])
        start += cols.shape[1]
        blocks.append(cols)
    return Design(np.hstack(blocks), list(terms), slices, levels, codes)


def marginal_terms(terms: Sequence[Term], term: Term) -> list[Term]:
    """Type II reduced model for `term`: every term except `term` and the terms that contain it."""
    return [t for t in terms if not set(term.factors) <= set(t.factors)]
