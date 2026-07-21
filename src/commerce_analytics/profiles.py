"""Quantile-generalized recurring profiles (an AOI-inspired approximation)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd


DEFAULT_NUMERIC_ATTRIBUTES = ("Budget", "Clicks", "Revenue_Generated", "ROI")
DEFAULT_CATEGORICAL_ATTRIBUTES = ("Subscription_Tier",)


def recurring_profiles(
    data: pd.DataFrame,
    *,
    numeric_attributes: Sequence[str] = DEFAULT_NUMERIC_ATTRIBUTES,
    categorical_attributes: Sequence[str] = DEFAULT_CATEGORICAL_ATTRIBUTES,
    min_support: float = 0.005,
) -> tuple[pd.DataFrame, dict[str, dict[str, float]]]:
    """Return generalized recurring combinations, not association rules.

    Numeric attributes are grouped using reproducible 33rd/66th-percentile
    thresholds. The result reports support and independence lift; it does not
    claim confidence, causality, or a full AOI concept-hierarchy traversal.
    """

    if not 0 < min_support <= 1:
        raise ValueError("min_support must be a fraction in (0, 1].")
    attributes = [*numeric_attributes, *categorical_attributes]
    missing = [attribute for attribute in attributes if attribute not in data.columns]
    if missing:
        raise KeyError(f"Missing profile attributes: {missing}")

    generalized = pd.DataFrame(index=data.index)
    thresholds: dict[str, dict[str, float]] = {}
    for attribute in numeric_attributes:
        values = pd.to_numeric(data[attribute], errors="raise")
        lower = float(values.quantile(0.33))
        upper = float(values.quantile(0.66))
        if lower >= upper:
            raise ValueError(f"Cannot form three ordered bins for {attribute!r}.")
        thresholds[attribute] = {"lower_33_percentile": lower, "upper_66_percentile": upper}
        generalized[f"{attribute}_band"] = pd.cut(
            values,
            bins=[-np.inf, lower, upper, np.inf],
            labels=["Low", "Medium", "High"],
            right=False,
        ).astype(str)

    for attribute in categorical_attributes:
        generalized[attribute] = data[attribute].astype("string").fillna("(NULL)").astype(str)

    profile_columns = list(generalized.columns)
    profiles = generalized.value_counts(sort=False).rename("support_count").reset_index()
    profiles["support"] = profiles["support_count"] / len(generalized)

    marginal_probabilities = {
        column: generalized[column].value_counts(normalize=True).to_dict()
        for column in profile_columns
    }
    profiles["expected_support_independent"] = profiles.apply(
        lambda row: float(np.prod([marginal_probabilities[column][row[column]] for column in profile_columns])),
        axis=1,
    )
    profiles["lift_vs_independence"] = profiles["support"] / profiles["expected_support_independent"]
    profiles = profiles[profiles["support"] >= min_support]
    profiles = profiles.sort_values(
        ["support", "lift_vs_independence"], ascending=[False, False], kind="stable"
    ).reset_index(drop=True)
    return profiles, thresholds


def write_profiles(
    input_csv: str | Path,
    output_csv: str | Path,
    thresholds_json: str | Path,
    *,
    min_support: float = 0.005,
) -> dict[str, object]:
    data = pd.read_csv(input_csv)
    profiles, thresholds = recurring_profiles(data, min_support=min_support)
    output_path = Path(output_csv)
    thresholds_path = Path(thresholds_json)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    thresholds_path.parent.mkdir(parents=True, exist_ok=True)
    profiles.to_csv(output_path, index=False)
    thresholds_path.write_text(json.dumps(thresholds, indent=2, sort_keys=True), encoding="utf-8")
    return {"profiles": len(profiles), "thresholds": thresholds}
