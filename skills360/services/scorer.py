"""
scorer.py — Apply interpretation scoring rules to consolidated data.

Takes a consolidated DataFrame (from consolidator.py) and assigns each
student record its interpretation level (Bajo → Alto) and descriptive
text based on their total_score and the rules in interpretaciones.xlsx.
"""
from __future__ import annotations

import logging

import pandas as pd

from models.skill_interpretation import SkillInterpretation
from services.interpretaciones import InterpretacionesMap

logger = logging.getLogger(__name__)


def apply_scores(
    df: pd.DataFrame,
    interpretaciones: InterpretacionesMap,
) -> pd.DataFrame:
    """Apply interpretation levels to the consolidated DataFrame.

    For each row, looks up the SkillInterpretation for the skill_code,
    finds the level that matches the total_score, and populates the
    'level' and 'interpretation' columns.

    Args:
        df: Consolidated DataFrame with at least 'skill_code' and
            'total_score' columns.
        interpretaciones: Dict of SK code → SkillInterpretation.

    Returns:
        The same DataFrame with 'level' and 'interpretation' columns populated.
    """
    if df.empty:
        return df

    levels: list[str | None] = []
    interpretations: list[str | None] = []
    unmatched_count = 0

    for _, row in df.iterrows():
        sk_code = row.get("skill_code", "")
        total_score = row.get("total_score", 0)

        skill_interp = interpretaciones.get(sk_code)
        if skill_interp is None:
            logger.debug("No interpretation rules for %s", sk_code)
            levels.append(None)
            interpretations.append(None)
            continue

        level = skill_interp.get_level_for_score(total_score)
        if level is not None:
            levels.append(level.level_name)
            interpretations.append(level.description)
        else:
            # Score is outside all defined ranges
            unmatched_count += 1
            logger.debug(
                "Score %.1f for %s out of all ranges (student: %s)",
                total_score,
                sk_code,
                row.get("name", "?"),
            )
            levels.append(_estimate_level(total_score, skill_interp))
            interpretations.append(None)

    df = df.copy()
    df["level"] = levels
    df["interpretation"] = interpretations

    if unmatched_count > 0:
        logger.warning(
            "%d records had scores outside defined ranges",
            unmatched_count,
        )

    scored = df[df["level"].notna()].shape[0]
    logger.info(
        "Scoring complete: %d/%d records scored successfully",
        scored,
        len(df),
    )

    return df


def _estimate_level(
    score: float,
    skill_interp: SkillInterpretation,
) -> str | None:
    """Estimate a level when score is outside all defined ranges.

    Uses nearest-boundary logic: if the score is below the lowest range,
    assign 'Nivel Bajo'. If above the highest, assign 'Nivel Alto'.

    Args:
        score: The out-of-range score.
        skill_interp: The skill's interpretation rules.

    Returns:
        An estimated level name, or None if no levels exist.
    """
    if not skill_interp.levels:
        return None

    lowest = skill_interp.levels[0]
    highest = skill_interp.levels[-1]

    if score < lowest.score_range.min_score:
        return lowest.level_name  # Below minimum → Nivel Bajo
    elif score > highest.score_range.max_score:
        return highest.level_name  # Above maximum → Nivel Alto
    else:
        return None
