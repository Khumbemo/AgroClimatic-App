"""Plots and observations of a stored experiment, shared by the experiment page and reports."""

from __future__ import annotations


def plots_of(exp: dict) -> list[dict]:
    """Plots in field order with a stable plot number (older layouts had none stored)."""
    return [{**a, "plotNo": a.get("plot") or i + 1} for i, a in enumerate(exp["assignments"])]


def observations(exp: dict, variable: dict) -> list[dict]:
    """One observation per plot that has a value, in the form `anova.analyse` takes."""
    return [
        {
            "block": p["block"],
            "row": p.get("row"),
            "col": p.get("col"),
            "treatment": p["treatment"],
            "subTreatment": p.get("subTreatment"),
            "value": variable["values"][str(p["plotNo"])],
        }
        for p in plots_of(exp)
        if str(p["plotNo"]) in variable["values"]
    ]
