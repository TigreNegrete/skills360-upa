"""
student_record.py — Core data model for a single student's skill evaluation.

Each row in the consolidated output corresponds to one StudentRecord:
one student × one skill × one evaluation era.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class StudentRecord:
    """Represents a single student's evaluation for one skill.

    Attributes:
        email: Student email (may be empty for 2025-3 rubric-based evals).
        matricula: Student ID / No. Control (e.g. 'IA-2024-0001'); empty if
            not available in the source file.
        group: Group code, e.g. 'AER00A', 'IMA00C'.
        name: Full student name (last name first in legacy format).
        skill_code: SK code, e.g. 'SK01', 'SK07'.
        era: Evaluation period identifier, e.g. '2024-3' or '2025-3'.
        evaluator: Name of the evaluating professor (2025-3 rubrics only).
        raw_responses: List of individual item scores (already numeric).
        total_score: Sum of raw_responses.
        level: Interpretation level assigned by the scorer, e.g. 'Nivel Alto'.
        interpretation: Full interpretation text from interpretaciones.xlsx.
    """

    email: str = ""
    matricula: str = ""
    group: str = ""
    name: str = ""
    skill_code: str = ""
    era: str = ""
    evaluator: str = ""
    raw_responses: list[int | float] = field(default_factory=list)
    total_score: float = 0.0
    level: Optional[str] = None
    interpretation: Optional[str] = None

    def compute_total(self) -> float:
        """Compute total_score as the sum of raw_responses.

        Returns:
            The computed total score.
        """
        self.total_score = sum(self.raw_responses)
        return self.total_score
