"""
reader_factory.py — Factory to select the correct reader per skill x era.

Uses the Strategy pattern: given a skill code and era, return the
appropriate BaseReader subclass(es) that know how to parse that data format.

Returns a LIST of (reader, path) pairs so that skills whose 2024-3 data
spans multiple directories (e.g. SK10 activity folders) are all covered.
"""
from __future__ import annotations

import logging
from pathlib import Path

from config import (
    SK_ALIASES,
    SK_TO_2025_FOLDER,
    get_bases_de_datos_path,
    get_2025_path,
)
from services.readers.base_reader import BaseReader
from services.readers.legacy_forms_reader import LegacyFormsReader
from services.readers.rubric_reader import RubricReader
from services.readers.forms_response_reader import FormsResponseReader

logger = logging.getLogger(__name__)

# Singleton reader instances (stateless, safe to reuse)
_legacy_reader = LegacyFormsReader()
_rubric_reader = RubricReader()
_forms_reader = FormsResponseReader()

# ---------------------------------------------------------------------------
# 2024-3 (Legacy / BASES DE DATOS) routing
# ---------------------------------------------------------------------------
# SK07 files in BASES DE DATOS use the combined rubric format (NOT Likert).
# SK08/SK09 also map to SK07's folder for reading.
_RUBRIC_SKILLS_LEGACY = {"SK07", "SK08", "SK09"}

# SK01-SK04 use Likert text Forms (legacy reader handles text->numeric).
# SK05/SK06 use numeric Forms (legacy reader auto-detects numeric values).
# SK11/SK12 use numeric Forms in 2024-3.
# SK10 is special: its main folder may use forms AND activity sub-folders
# (SK10TA*) use rubric format — handled separately below.
_FORMS_SKILLS_LEGACY = {"SK01", "SK02", "SK03", "SK04", "SK05", "SK06", "SK10", "SK11", "SK12"}

# ---------------------------------------------------------------------------
# 2025-3 routing
# ---------------------------------------------------------------------------
# Skills that use the rubric reader in 2025-3
_RUBRIC_SKILLS_2025 = {"SK02", "SK07", "SK08", "SK09", "SK10"}

# Skills that use forms responses in 2025-3
_FORMS_SKILLS_2025 = {"SK01", "SK03", "SK04", "SK05", "SK06"}

# Skills with the special Creatividad/Innovacion format
_CREATIVIDAD_SKILLS = {"SK11", "SK12"}


def get_reader_and_path(
    skill_code: str,
    era: str,
) -> list[tuple[BaseReader, Path]]:
    """Select all (reader, folder_path) pairs for a skill x era combination.

    Returning a list allows skills whose data spans multiple directories
    (e.g. SK10 activity folders in 2024-3) to be fully covered without
    any hardcoded single-path assumptions.

    Args:
        skill_code: SK code, e.g. 'SK01', 'SK08'.
        era: '2024-3' or '2025-3'.

    Returns:
        A list of (reader_instance, folder_path) tuples.
        Empty list if no reader is available for this combination.
    """
    if era == "2024-3":
        return _get_legacy_reader_paths(skill_code)
    elif era == "2025-3":
        return _get_2025_reader_paths(skill_code)
    else:
        logger.warning("Unknown era: %s", era)
        return []


def _get_legacy_reader_paths(
    skill_code: str,
) -> list[tuple[BaseReader, Path]]:
    """Get all reader/path pairs for legacy (2024-3) data.

    SK10 is handled specially: the main SK10/ folder uses LegacyFormsReader
    while any SK10TA* activity sub-folders use RubricReader (rubric format).
    SK07/SK08/SK09 always route to RubricReader via the SK07 folder.
    All other skills use LegacyFormsReader on their own folder.

    Args:
        skill_code: SK code.

    Returns:
        List of (BaseReader, folder_path) tuples, possibly empty.
    """
    bases = get_bases_de_datos_path()

    # --- SK10: may have BOTH a forms folder AND multiple rubric activity folders ---
    if skill_code == "SK10":
        results: list[tuple[BaseReader, Path]] = []
        try:
            for candidate in sorted(bases.iterdir()):
                if not candidate.is_dir():
                    continue
                name_upper = candidate.name.upper()
                if not name_upper.startswith("SK10"):
                    continue
                if name_upper == "SK10":
                    # Main SK10 folder: may contain legacy forms files
                    xlsx = [f for f in candidate.iterdir()
                            if f.suffix.lower() == ".xlsx" and not f.name.startswith("~$")]
                    if xlsx:
                        results.append((_legacy_reader, candidate))
                else:
                    # SK10TA* folders: rubric/observation format
                    xlsx = [f for f in candidate.iterdir()
                            if f.suffix.lower() == ".xlsx" and not f.name.startswith("~$")]
                    if xlsx:
                        results.append((_rubric_reader, candidate))
        except OSError as e:
            logger.error("Error scanning SK10 folders in %s: %s", bases, e)
        return results

    # --- All other skills ---
    resolved_code = SK_ALIASES.get(skill_code, skill_code)
    folder = bases / resolved_code

    if not folder.exists():
        logger.debug("Legacy folder not found: %s", folder)
        return []

    if skill_code in _RUBRIC_SKILLS_LEGACY:
        return [(_rubric_reader, folder)]
    else:
        return [(_legacy_reader, folder)]


def _get_2025_reader_paths(
    skill_code: str,
) -> list[tuple[BaseReader, Path]]:
    """Get reader/path pair for 2025-3 data.

    Args:
        skill_code: SK code.

    Returns:
        List with at most one (BaseReader, folder_path) tuple.
    """
    folder_name = SK_TO_2025_FOLDER.get(skill_code)
    if not folder_name:
        logger.debug("No 2025-3 folder mapping for %s", skill_code)
        return []

    folder = get_2025_path() / folder_name

    if not folder.exists():
        logger.debug("2025-3 folder not found: %s", folder)
        return []

    # Check if folder is empty
    xlsx_files = [f for f in folder.iterdir() if f.suffix.lower() == ".xlsx"]
    if not xlsx_files:
        logger.info("2025-3 folder is empty: %s (skill %s)", folder.name, skill_code)
        return []

    # Select reader based on skill type
    if skill_code in _RUBRIC_SKILLS_2025:
        reader: BaseReader = _rubric_reader
    elif skill_code in _FORMS_SKILLS_2025:
        reader = _forms_reader
    elif skill_code in _CREATIVIDAD_SKILLS:
        reader = _forms_reader  # FormsResponseReader handles this special case
    else:
        logger.warning("No reader registered for %s in 2025-3", skill_code)
        return []

    return [(reader, folder)]
