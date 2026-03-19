"""
nomenclatura.py — Load and parse 'Nomenclatura de archivos.xlsx'.

This module reads the file-naming map that links group codes (e.g. AER00A)
to their corresponding SK data file names (e.g. SK01AER00A).

The Nomenclatura sheet has:
  - Row 3: Headers → GRUPO | SK01 | SK02 | ... | SK12
  - Rows 4–30: One row per group, each cell = the filename stem for that SK

Usage:
    mapping = load_nomenclatura(Path("...Nomenclatura de archivos.xlsx"))
    # mapping["AER00A"]["SK01"] == "SK01AER00A"
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import openpyxl

from config import (
    NOMENCLATURA_SHEET,
    NOMENCLATURA_HEADER_ROW,
    NOMENCLATURA_DATA_START_ROW,
    SK_CODES,
)

logger = logging.getLogger(__name__)

# Type alias: { group_code: { sk_code: filename_stem } }
NomenclaturaMap = dict[str, dict[str, str]]


def load_nomenclatura(filepath: Path) -> NomenclaturaMap:
    """Load the Nomenclatura de archivos mapping from an Excel file.

    Args:
        filepath: Absolute path to 'Nomenclatura de archivos.xlsx'.

    Returns:
        A nested dict mapping group_code → { sk_code → filename_stem }.
        Example: {"AER00A": {"SK01": "SK01AER00A", "SK02": "SK02AER00A", ...}}

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the expected sheet or header row is missing.
    """
    if not filepath.exists():
        raise FileNotFoundError(f"Nomenclatura file not found: {filepath}")

    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)

    if NOMENCLATURA_SHEET not in wb.sheetnames:
        wb.close()
        raise ValueError(
            f"Expected sheet '{NOMENCLATURA_SHEET}' not found in {filepath}. "
            f"Available sheets: {wb.sheetnames}"
        )

    ws = wb[NOMENCLATURA_SHEET]

    # --- Parse header row to build column-index → SK code mapping ----------
    header_row = list(ws.iter_rows(
        min_row=NOMENCLATURA_HEADER_ROW,
        max_row=NOMENCLATURA_HEADER_ROW,
        values_only=True,
    ))[0]

    col_to_sk: dict[int, str] = {}
    for col_idx, cell_value in enumerate(header_row):
        if cell_value is None:
            continue
        val = str(cell_value).strip().upper()
        if val in SK_CODES:
            col_to_sk[col_idx] = val

    if not col_to_sk:
        wb.close()
        raise ValueError(
            f"Could not find any SK code headers in row {NOMENCLATURA_HEADER_ROW}. "
            f"Header values: {header_row}"
        )

    logger.info(
        "Nomenclatura: found %d SK columns: %s",
        len(col_to_sk),
        list(col_to_sk.values()),
    )

    # --- Parse data rows ---------------------------------------------------
    result: NomenclaturaMap = {}

    for row in ws.iter_rows(
        min_row=NOMENCLATURA_DATA_START_ROW,
        values_only=True,
    ):
        # Column A (index 0) is empty, Column B (index 1) is GRUPO
        group_code = _safe_str(row[1] if len(row) > 1 else None)
        if not group_code:
            continue  # Skip empty rows

        sk_map: dict[str, str] = {}
        for col_idx, sk_code in col_to_sk.items():
            if col_idx < len(row) and row[col_idx] is not None:
                filename_stem = str(row[col_idx]).strip()
                if filename_stem:
                    sk_map[sk_code] = filename_stem

        if sk_map:
            result[group_code] = sk_map
            logger.debug("  Group %s → %d SK mappings", group_code, len(sk_map))

    wb.close()
    logger.info("Nomenclatura: loaded %d groups", len(result))
    return result


def get_groups(nomenclatura: NomenclaturaMap) -> list[str]:
    """Return all group codes from the nomenclatura mapping.

    Args:
        nomenclatura: The loaded NomenclaturaMap.

    Returns:
        Sorted list of group codes, e.g. ['AER00A', 'AER00B', 'ARQ00A', ...].
    """
    return sorted(nomenclatura.keys())


def get_filename_for_group_skill(
    nomenclatura: NomenclaturaMap,
    group: str,
    skill_code: str,
) -> Optional[str]:
    """Look up the filename stem for a group × skill combination.

    Args:
        nomenclatura: The loaded NomenclaturaMap.
        group: Group code, e.g. 'AER00A'.
        skill_code: SK code, e.g. 'SK01'.

    Returns:
        The filename stem (e.g. 'SK01AER00A') or None if not found.
    """
    return nomenclatura.get(group, {}).get(skill_code)


def _safe_str(value: object) -> str:
    """Convert a cell value to a stripped string, or return '' if None."""
    if value is None:
        return ""
    return str(value).strip()
