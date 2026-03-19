"""
interpretaciones.py — Load and parse 'interpretaciones.xlsx'.

This module reads the scoring rules (interpretation levels) for all 12 skills.
Each skill has 5 levels (Bajo → Alto), each with a score range and description.

The interpretaciones sheet has:
  - Rows 4–15: One row per skill (SK01 → SK12)
  - Column A: SK code
  - Column B: Skill name
  - Columns C–G: 5 interpretation cells, each containing:
    "(min a max puntos)\nDescriptive text..."

Usage:
    interpretations = load_interpretaciones(Path("...interpretaciones.xlsx"))
    sk01 = interpretations["SK01"]
    level = sk01.get_level_for_score(55)
    print(level.level_name, level.description)
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import openpyxl

from config import (
    INTERPRETACIONES_SHEET,
    INTERPRETACIONES_DATA_START_ROW,
    INTERPRETACIONES_DATA_END_ROW,
    INTERPRETATION_LEVELS,
    SCORE_RANGE_REGEX,
)
from models.skill_interpretation import (
    InterpretationLevel,
    ScoreRange,
    SkillInterpretation,
)

logger = logging.getLogger(__name__)

# Type alias: { sk_code: SkillInterpretation }
InterpretacionesMap = dict[str, SkillInterpretation]


def load_interpretaciones(filepath: Path) -> InterpretacionesMap:
    """Load all skill interpretation rules from the interpretaciones.xlsx file.

    Args:
        filepath: Absolute path to 'interpretaciones.xlsx'.

    Returns:
        Dict mapping SK code → SkillInterpretation with all 5 levels.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the expected sheet is missing or score ranges can't be parsed.
    """
    if not filepath.exists():
        raise FileNotFoundError(f"Interpretaciones file not found: {filepath}")

    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)

    if INTERPRETACIONES_SHEET not in wb.sheetnames:
        wb.close()
        raise ValueError(
            f"Expected sheet '{INTERPRETACIONES_SHEET}' not found in {filepath}. "
            f"Available sheets: {wb.sheetnames}"
        )

    ws = wb[INTERPRETACIONES_SHEET]
    result: InterpretacionesMap = {}

    for row in ws.iter_rows(
        min_row=INTERPRETACIONES_DATA_START_ROW,
        max_row=INTERPRETACIONES_DATA_END_ROW,
        values_only=True,
    ):
        # Column A (index 0) = SK code, Column B (index 1) = skill name
        sk_code = _safe_str(row[0]).upper() if row[0] else None
        skill_name = _safe_str(row[1]) if len(row) > 1 else ""

        if not sk_code or not sk_code.startswith("SK"):
            continue

        # Columns C–G (indices 2–6) = the 5 interpretation levels
        levels: list[InterpretationLevel] = []

        for level_idx, level_name in enumerate(INTERPRETATION_LEVELS):
            col_idx = 2 + level_idx  # C=2, D=3, E=4, F=5, G=6
            cell_text = _safe_str(row[col_idx]) if col_idx < len(row) else ""

            if not cell_text:
                logger.warning(
                    "Empty interpretation cell: %s, level '%s'",
                    sk_code,
                    level_name,
                )
                continue

            # Parse score range from the parenthetical expression
            score_range = _parse_score_range(cell_text, sk_code, level_name)

            # The description is everything after the score range line
            description = _extract_description(cell_text)

            levels.append(InterpretationLevel(
                level_name=level_name,
                score_range=score_range,
                description=description,
            ))

        if levels:
            result[sk_code] = SkillInterpretation(
                skill_code=sk_code,
                skill_name=skill_name,
                levels=levels,
            )
            logger.info(
                "Loaded %s (%s): %d levels",
                sk_code,
                skill_name,
                len(levels),
            )

    wb.close()
    logger.info("Interpretaciones: loaded %d skills", len(result))
    return result


def _parse_score_range(
    cell_text: str,
    sk_code: str,
    level_name: str,
) -> ScoreRange:
    """Extract the numeric score range from interpretation cell text.

    Matches patterns like:
      - '(18 a 42 puntos)'
      - '(0 - 2 puntos)'
      - '(2.1 - 4 puntos)'

    Args:
        cell_text: The full cell text containing the range.
        sk_code: The SK code (for logging).
        level_name: The level name (for logging).

    Returns:
        A ScoreRange with min_score and max_score.

    Raises:
        ValueError: If no valid range pattern is found.
    """
    match = SCORE_RANGE_REGEX.search(cell_text)
    if not match:
        raise ValueError(
            f"Could not parse score range for {sk_code} / {level_name}. "
            f"Cell begins with: {cell_text[:80]!r}"
        )

    min_score = float(match.group(1))
    max_score = float(match.group(2))
    return ScoreRange(min_score=min_score, max_score=max_score)


def _extract_description(cell_text: str) -> str:
    """Extract the descriptive text from an interpretation cell.

    The cell format is typically:
      '(range)\nDescriptive paragraph...'

    We strip the range prefix and return only the description.

    Args:
        cell_text: The full cell text.

    Returns:
        The descriptive text with the range removed.
    """
    # Remove the parenthetical range expression
    cleaned = SCORE_RANGE_REGEX.sub("", cell_text, count=1).strip()
    # Remove any leading newlines or whitespace
    cleaned = cleaned.lstrip("\n\r ")
    return cleaned


def _safe_str(value: object) -> str:
    """Convert a cell value to a stripped string, or return '' if None."""
    if value is None:
        return ""
    return str(value).strip()
