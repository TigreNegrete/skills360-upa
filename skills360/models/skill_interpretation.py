"""
skill_interpretation.py — Model for a skill's scoring range and interpretation.

Each skill (SK01–SK12) has 5 interpretation levels, each with a score range
and a descriptive text. This model captures one level for one skill.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ScoreRange:
    """A numeric score range [min_score, max_score] for one interpretation level.

    Attributes:
        min_score: Lower bound (inclusive).
        max_score: Upper bound (inclusive).
    """

    min_score: float
    max_score: float

    def contains(self, score: float) -> bool:
        """Check whether a score falls within this range (inclusive).

        Args:
            score: The score to test.

        Returns:
            True if min_score <= score <= max_score.
        """
        return self.min_score <= score <= self.max_score


@dataclass
class InterpretationLevel:
    """One interpretation level for a skill.

    Attributes:
        level_name: Display name, e.g. 'Nivel Bajo', 'Nivel Alto'.
        score_range: The numeric range this level covers.
        description: Full interpretation text from interpretaciones.xlsx.
    """

    level_name: str
    score_range: ScoreRange
    description: str


@dataclass
class SkillInterpretation:
    """All interpretation levels for a single skill.

    Attributes:
        skill_code: e.g. 'SK01'.
        skill_name: e.g. 'Resiliencia y Gestión de Emociones'.
        levels: Ordered list of InterpretationLevel (Bajo → Alto).
    """

    skill_code: str
    skill_name: str
    levels: list[InterpretationLevel]

    def get_level_for_score(self, score: float) -> InterpretationLevel | None:
        """Find the interpretation level that contains the given score.

        Args:
            score: The student's total score for this skill.

        Returns:
            The matching InterpretationLevel, or None if no range matches.
        """
        for level in self.levels:
            if level.score_range.contains(score):
                return level
        return None
