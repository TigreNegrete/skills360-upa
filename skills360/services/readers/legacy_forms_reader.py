"""
legacy_forms_reader.py — Reader for 2024-3 SKxx Forms-based files.

Reads files like:
    BASES DE DATOS/SK01/SK01AER00A.xlsx

Handles TWO sub-formats within the legacy era:

1. **Likert text** (SK01, SK03, SK04):
   Row 1: Headers -> email | grupo | nombre | Likert q1 | Likert q2 | ...
   Row 2+: Likert text responses ("Casi siempre", "A veces", etc.)

2. **Numeric Forms** (SK05, SK06, SK10, SK11, SK12):
   Row 1: Headers -> Marca temporal | email | matricula | nombre | grupo | q1 | ... | Total
   Row 2+: Numeric scores (1-5) + pre-computed Total column

The reader auto-detects: if a response cell is in LIKERT_MAP, it maps text
to numbers. Otherwise, it tries to parse as a float directly.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import re

from config import LIKERT_MAP
from models.student_record import StudentRecord
from services.readers.base_reader import BaseReader

logger = logging.getLogger(__name__)


class LegacyFormsReader(BaseReader):
    """Reader for the 2024-3 Forms-based .xlsx files.

    Each file is one group x one skill, stored at:
        BASES DE DATOS/{SK_CODE}/{SK_CODE}{GROUP}.xlsx

    ### Mentor's Note:
    This reader now auto-detects whether cells are Likert text or
    already numeric, making it work for both SK01-style (text) and
    SK05-style (numeric) Forms responses.
    """

    def read(self, folder_path: Path, skill_code: str) -> list[StudentRecord]:
        """Read all .xlsx files from a legacy SKxx folder.

        Args:
            folder_path: Path to e.g. 'BASES DE DATOS/SK01/'.
            skill_code: e.g. 'SK01'.

        Returns:
            List of StudentRecord with raw_responses and total_score populated.
        """
        records: list[StudentRecord] = []

        if not folder_path.exists() or not folder_path.is_dir():
            logger.warning("Legacy folder not found: %s", folder_path)
            return records

        xlsx_files = sorted([
            f for f in folder_path.glob("*.xlsx")
            if not f.name.startswith("~$") and not f.name.startswith(".")
        ])
        if not xlsx_files:
            logger.warning("No .xlsx files in legacy folder: %s", folder_path)
            return records

        logger.info(
            "LegacyFormsReader: reading %d files from %s",
            len(xlsx_files),
            folder_path,
        )

        for xlsx_path in xlsx_files:
            try:
                file_records = self._read_single_file(xlsx_path, skill_code)
                records.extend(file_records)
            except Exception as e:
                logger.error(
                    "Error reading legacy file %s: %s",
                    xlsx_path.name,
                    e,
                )

        logger.info(
            "LegacyFormsReader: %s -> %d records total",
            skill_code,
            len(records),
        )
        return records

    def can_handle(self, folder_path: Path) -> bool:
        """Check if folder contains legacy SKxx*.xlsx files."""
        if not folder_path.exists() or not folder_path.is_dir():
            return False
        return any(folder_path.glob("SK*.xlsx"))

    def _read_single_file(
        self,
        filepath: Path,
        skill_code: str,
    ) -> list[StudentRecord]:
        """Parse a single legacy .xlsx file into StudentRecords.

        Auto-detects the column layout by inspecting header names:
        - Finds the group column (contains "grupo" or "elige" or "selecciona")
        - Finds the name column (contains "nombre" or "escribe")
        - Finds the email column (contains "correo" or "usuario")
        - Everything after the last metadata column = score columns
        - Excludes a "Total" column if present (we compute our own)

        Args:
            filepath: Path to e.g. 'SK01AER00A.xlsx'.
            skill_code: e.g. 'SK01'.

        Returns:
            List of StudentRecord for all students in this file.
        """
        df = pd.read_excel(filepath, header=0, dtype=str)

        if df.empty:
            logger.debug("Empty file: %s", filepath.name)
            return []

        columns = list(df.columns)

        # --- Detect column roles from headers ---
        # Strategy: Identify metadata columns by header keywords. Metadata
        # columns are always the FIRST few columns (never more than 5).
        # After all metadata columns, the rest are score/Likert columns.
        email_col_idx = None
        name_col_idx = None
        group_col_idx = None
        matricula_col_idx = None
        last_meta_idx = -1

        # Only scan the first 6 columns for metadata detection.
        # This prevents matching Likert question headers that contain
        # keywords like "elige" in "Lee cada afirmacion y elige..."
        max_meta_scan = min(6, len(columns))

        for idx in range(max_meta_scan):
            col_lower = str(columns[idx]).lower()

            if email_col_idx is None and any(k in col_lower for k in ["correo", "usuario", "email"]):
                email_col_idx = idx
                last_meta_idx = max(last_meta_idx, idx)
            elif name_col_idx is None and any(k in col_lower for k in ["nombre", "escribe"]):
                name_col_idx = idx
                last_meta_idx = max(last_meta_idx, idx)
            elif group_col_idx is None and any(k in col_lower for k in ["grupo", "selecciona"]):
                group_col_idx = idx
                last_meta_idx = max(last_meta_idx, idx)
            elif group_col_idx is None and col_lower.startswith("elige"):
                group_col_idx = idx
                last_meta_idx = max(last_meta_idx, idx)
            elif "marca temporal" in col_lower or "timestamp" in col_lower:
                last_meta_idx = max(last_meta_idx, idx)
            elif any(k in col_lower for k in ["matr"]):
                matricula_col_idx = idx
                last_meta_idx = max(last_meta_idx, idx)

        # Fallback: if we couldn't detect headers, use positional defaults
        # (original format: email=0, grupo=1, nombre=2).
        # IMPORTANT: never let a fallback overlap with an already-detected
        # column — that causes matrícula→group swaps in numeric forms layouts.
        _claimed = {email_col_idx, name_col_idx, group_col_idx, matricula_col_idx} - {None}
        if name_col_idx is None:
            name_col_idx = min(2, len(columns) - 1)
            _claimed.add(name_col_idx)
        if group_col_idx is None:
            # Try column 1 first (classic Likert layout), but skip if claimed
            for _candidate in (1, 3, 4):
                if _candidate < len(columns) and _candidate not in _claimed:
                    group_col_idx = _candidate
                    _claimed.add(group_col_idx)
                    break
            if group_col_idx is None:
                group_col_idx = min(1, len(columns) - 1)
        if email_col_idx is None:
            email_col_idx = 0

        # Ensure last_meta_idx includes all detected metadata columns
        last_meta_idx = max(last_meta_idx, email_col_idx, name_col_idx, group_col_idx)

        # Score columns: everything after the last metadata column
        score_columns = columns[last_meta_idx + 1:]

        # Exclude "Total" column if present (we compute our own sum)
        score_columns = [
            col for col in score_columns
            if str(col).strip().lower() != "total"
        ]

        if not score_columns:
            logger.warning("No score columns found in %s", filepath.name)
            return []

        # --- Parse rows ---
        records: list[StudentRecord] = []

        for _, row in df.iterrows():
            email = _safe_str(row.iloc[email_col_idx]) if email_col_idx is not None else ""
            matricula = _safe_str(row.iloc[matricula_col_idx]) if matricula_col_idx is not None else ""
            group = _safe_str(row.iloc[group_col_idx]) if group_col_idx is not None else ""
            name = _safe_str(row.iloc[name_col_idx]) if name_col_idx is not None else ""

            if not name:
                continue  # Skip rows without a student name

            # Convert cell values to numeric (handles both Likert text and numbers)
            raw_responses: list[float] = []
            for col in score_columns:
                cell_val = _safe_str(row.get(col, ""))
                numeric = _cell_to_numeric(cell_val)
                raw_responses.append(numeric)

            record = StudentRecord(
                email=email,
                matricula=matricula,
                group=group,
                name=name,
                skill_code=skill_code,
                era="2024-3",
                raw_responses=raw_responses,
            )
            record.compute_total()
            records.append(record)

        return records


def _cell_to_numeric(cell_val: str) -> float:
    """Convert a cell value to a numeric score.

    Handles six response formats (tried in order):
    1. Likert text ("Casi siempre") -> mapped via LIKERT_MAP
    2. Numeric string ("4.0", "5") -> parsed as float
    3. Leading-digit + text ("4 Frecuentemente") -> extract leading number
    4. Text + parenthetical number ("Frecuentemente (4)") -> extract from parens
    5. Multiple-choice option ("b) A menudo...") -> letter to ordinal
    6. Empty or unparseable -> 0

    Args:
        cell_val: The string value from the cell.

    Returns:
        The numeric score.
    """
    if not cell_val:
        return 0.0

    # 1. Try Likert text map first (exact match)
    likert_val = LIKERT_MAP.get(cell_val)
    if likert_val is not None:
        return float(likert_val)

    # 2. Try direct numeric parse
    try:
        return float(cell_val)
    except (ValueError, TypeError):
        pass

    stripped = cell_val.strip()

    # 3. Leading-digit + text: "4 Frecuentemente", "5 Casi siempre"
    leading_match = re.match(r'^(\d+)\s+\w', stripped)
    if leading_match:
        return float(leading_match.group(1))

    # 4. Text + parenthetical number: "Frecuentemente (4)", "Casi siempre (5)"
    paren_match = re.search(r'\((\d+)\)\s*$', stripped)
    if paren_match:
        return float(paren_match.group(1))

    # 5. Multiple-choice option letter: "a) ...", "b) ...", "c) ..."
    if len(stripped) >= 2 and stripped[0].lower() in "abcde" and stripped[1] in ").-":
        letter = stripped[0].lower()
        option_map = {"a": 4, "b": 3, "c": 2, "d": 1, "e": 0}
        return float(option_map.get(letter, 0))

    # 6. Fallback
    return 0.0


def _safe_str(value: object) -> str:
    """Convert a value to a stripped string, or return '' if None/NaN."""
    if value is None:
        return ""
    s = str(value).strip()
    if s.lower() == "nan":
        return ""
    return s
