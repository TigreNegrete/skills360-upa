"""
rubric_reader.py — Reader for 2025-3 per-evaluator rubric/observation files.

Handles two sub-formats:

1. **Comunicación Efectiva** style:
   - Per-evaluator files: DV_2025-3_SOFT_SKILL_{GROUP}_{EVALUATOR}.xlsx
   - Layout: Row 2=title, Row 4=group, Row 5=evaluator+criteria headers
   - First sheet is named with group code (e.g. 'AER00A')
   - Has 'RESULTADO' column with pre-computed total

2. **Trabajo en Equipo / Adaptabilidad** style:
   - Per-evaluator files: SK07{GROUP}.xlsx or SK10TA{ACTIVITY}.xlsx
   - Layout: Row 2=subject, Row 4=group+evaluator, Row 5=skill section headers
   - Row 6=criteria column headers, Row 7+=student data
   - Columns: ÍTEM | MATRÍCULA | 4 name cols | criteria scores...
   - For Trabajo en equipo: 21 criteria split into 3 skill sections (7 each):
     SK09=Resolución de problemas, SK07=Trabajo en equipo, SK08=Pensamiento crítico

### 💡 Mentor's Note:
This reader is the most complex because it handles the widest variety of
physical layouts. We use a "detect and dispatch" approach: inspect the file
structure to determine which sub-format it is, then parse accordingly.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

import openpyxl
import pandas as pd

from config import EVALUATOR_FILE_REGEX, SK_NAMES
from models.student_record import StudentRecord
from services.readers.base_reader import BaseReader

logger = logging.getLogger(__name__)


def _ascii_upper(text: str) -> str:
    """Return an accent-stripped, uppercased version of *text*.

    NFKD decomposition separates base letters from combining accents;
    filtering out combining characters gives the ASCII equivalent.
    Examples: 'MATRÍCULA' → 'MATRICULA', 'Número' → 'Numero'.
    """
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).upper()


# Text-level → numeric score fallback for DV files where RESULTADO is absent.
# Scale comes from the DV rubric description:
#   5=Excelente, 4=Muy bueno, 3=Bueno, 2=Satisfactorio, 1=Necesita mejorar
_DV_NIVEL_MAP: dict[str, float] = {
    "excelente":        5.0,
    "muy bueno":        4.0,
    "muybuen":          4.0,
    "bueno":            3.0,
    "satisfactorio":    2.0,
    "necesita mejorar": 1.0,
    "necesitamejorar":  1.0,
}

# Number of metadata columns before rubric criteria begin (for SK07-style)
_SK07_META_COLS = 6  # ÍTEM, MATRÍCULA, AP_PATERNO, AP_MATERNO, NOMBRE, NOMBRE2

# Number of criteria per skill in the combined SK07/SK08/SK09 rubric
_CRITERIA_PER_SKILL_SK07 = 7

# Mapping from the section header text (Row 5) to SK codes in the combined rubric
_SECTION_TO_SK: dict[str, str] = {
    "resolucion de problemas": "SK09",
    "resolución de problemas": "SK09",
    "trabajo en equipo": "SK07",
    "pensamiento critico": "SK08",
    "pensamiento crítico": "SK08",
}


class RubricReader(BaseReader):
    """Reader for rubric/observation-guide files (both 2024-3 and 2025-3).

    Detects whether files are DV_2025-3 style (Comunicacion Efectiva)
    or SK07/SK10 style and dispatches accordingly.
    """

    def __init__(self):
        # Era is set dynamically when read() is called, based on folder context
        self._current_era: str = "2025-3"

    def read(self, folder_path: Path, skill_code: str) -> list[StudentRecord]:
        """Read all rubric files from a skill folder.

        Args:
            folder_path: Path to a skill subfolder (BASES DE DATOS or 2025-3).
            skill_code: The primary SK code for this skill.

        Returns:
            List of StudentRecord with scores populated.
        """
        # Auto-detect era from folder path
        if "BASES DE DATOS" in str(folder_path):
            self._current_era = "2024-3"
        else:
            self._current_era = "2025-3"
        records: list[StudentRecord] = []

        if not folder_path.exists() or not folder_path.is_dir():
            logger.warning("Rubric folder not found: %s", folder_path)
            return records

        xlsx_files = sorted([
            f for f in folder_path.iterdir()
            if f.suffix.lower() == ".xlsx"
            and not f.name.startswith("~$")
            and not f.name.startswith(".")
        ])

        if not xlsx_files:
            logger.warning("No .xlsx files in rubric folder: %s", folder_path)
            return records

        # Detect sub-format by scanning ALL files (not just the first)
        has_dv = any(EVALUATOR_FILE_REGEX.match(f.name) for f in xlsx_files)
        has_sk07 = any(f.name.upper().startswith("SK07") for f in xlsx_files)
        has_sk10 = any("SK10" in f.name.upper() for f in xlsx_files)

        if has_dv:
            # DV_2025-3 style (Comunicacion Efectiva)
            for f in xlsx_files:
                if not EVALUATOR_FILE_REGEX.match(f.name):
                    continue  # Skip non-matching files in same folder
                try:
                    records.extend(self._read_dv_file(f, skill_code))
                except Exception as e:
                    logger.error("Error reading DV file %s: %s", f.name, e)
        elif has_sk07:
            # Combined SK07/SK08/SK09 rubric
            for f in xlsx_files:
                if not f.name.upper().startswith("SK07"):
                    continue
                try:
                    records.extend(self._read_combined_sk07_file(f))
                except Exception as e:
                    logger.error("Error reading SK07 file %s: %s", f.name, e)
        elif has_sk10:
            # Adaptabilidad rubric (handles "Copia", "Copy of" prefixed files)
            for f in xlsx_files:
                if "SK10" not in f.name.upper():
                    continue
                try:
                    records.extend(self._read_adaptabilidad_file(f))
                except Exception as e:
                    logger.error("Error reading SK10 file %s: %s", f.name, e)
        else:
            logger.warning(
                "Unknown rubric file pattern in %s: %s",
                folder_path,
                [f.name for f in xlsx_files[:3]],
            )

        logger.info(
            "RubricReader: %s → %d records from %s",
            skill_code,
            len(records),
            folder_path.name,
        )
        return records

    def can_handle(self, folder_path: Path) -> bool:
        """Check if folder contains rubric-style xlsx files.

        Args:
            folder_path: Path to inspect.

        Returns:
            True if folder contains DV_2025-3, SK07, or SK10 files.
        """
        if not folder_path.exists() or not folder_path.is_dir():
            return False
        for f in folder_path.iterdir():
            if f.suffix.lower() != ".xlsx":
                continue
            if EVALUATOR_FILE_REGEX.match(f.name):
                return True
            if f.name.upper().startswith(("SK07", "SK10")):
                return True
        return False

    # ------------------------------------------------------------------
    # DV_2025-3 style (Comunicación Efectiva)
    # ------------------------------------------------------------------
    def _read_dv_file(
        self,
        filepath: Path,
        skill_code: str,
    ) -> list[StudentRecord]:
        """Parse a DV_2025-3_SOFT_SKILL_{GROUP}_{EVALUATOR}.xlsx file.

        Layout (first sheet, named with group code):
          Row 2: Title line (e.g. "DESARROLLO VOCACIONAL 2025-3")
          Row 4: Group code
          Row 5: Evaluator name + criteria section headers
          Row 6: Criteria column headers (sub-items)
          Row 7: Score range descriptors
          Row 8+: Student data rows

        The 'RESULTADO' column contains the pre-computed total score.

        Args:
            filepath: Path to a DV file.
            skill_code: The SK code.

        Returns:
            List of StudentRecord.
        """
        match = EVALUATOR_FILE_REGEX.match(filepath.name)
        group = match.group("group") if match else ""
        evaluator = match.group("evaluator") if match else ""

        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        # First sheet is the group sheet
        ws = wb[wb.sheetnames[0]]

        # Find the RESULTADO column and data rows
        records: list[StudentRecord] = []
        header_row_idx = None
        resultado_col_idx = None

        # Scan rows 1-10: accent-agnostic via _ascii_upper() so that accented
        # headers like 'MATRÍCULA' and 'Número' match our ASCII keywords.
        name_col_indices: list[int] = []
        matricula_col_idx: int | None = None
        nivel_col_idx: int | None = None

        for row in ws.iter_rows(min_row=1, max_row=10, values_only=False):
            for cell in row:
                val = str(cell.value).strip() if cell.value else ""
                if not val:
                    continue
                val_ascii = _ascii_upper(val).replace(" ", "").replace(".", "").replace("_", "")
                col_0 = cell.column - 1  # 0-indexed

                if _ascii_upper(val).strip() == "RESULTADO":
                    resultado_col_idx = col_0
                    header_row_idx = cell.row
                elif val_ascii == "NIVEL":
                    # 'NIVEL' holds a text level ('Satisfactorio', etc.) used as
                    # a last-resort score fallback when RESULTADO is absent.
                    if nivel_col_idx is None:
                        nivel_col_idx = col_0
                        if header_row_idx is None:
                            header_row_idx = cell.row
                elif any(k in val_ascii for k in ("APPAT", "PATERNO")):
                    if col_0 not in name_col_indices:
                        name_col_indices.append(col_0)
                    if header_row_idx is None:
                        header_row_idx = cell.row
                elif any(k in val_ascii for k in ("APMAT", "MATERNO")):
                    if col_0 not in name_col_indices:
                        name_col_indices.append(col_0)
                elif val_ascii.startswith("NOMBRE"):
                    if col_0 not in name_col_indices:
                        name_col_indices.append(col_0)
                elif any(k in val_ascii for k in ("MATRICULA", "MATR", "NOCONTROL", "CLAVE")):
                    if matricula_col_idx is None:
                        matricula_col_idx = col_0
                        if header_row_idx is None:
                            header_row_idx = cell.row

        name_col_indices.sort()

        if resultado_col_idx is None:
            logger.info(
                "No RESULTADO column in %s — totals will be summed from criteria scores",
                filepath.name,
            )

        # Read data rows (rows after the header)
        all_rows = list(ws.iter_rows(
            min_row=(header_row_idx or 6) + 1,
            values_only=True,
        ))

        for row_data in all_rows:
            if not row_data or all(v is None for v in row_data):
                continue

            name_parts = []
            score_values: list[float] = []
            resultado = None

            # Extract matrícula value from detected column
            _mat_raw = (
                row_data[matricula_col_idx]
                if matricula_col_idx is not None and matricula_col_idx < len(row_data)
                else None
            )
            dv_matricula = str(_mat_raw).strip() if _mat_raw is not None else ""
            if dv_matricula.lower() in ("nan", "none", "0"):
                dv_matricula = ""

            # Extract NIVEL text as last-resort score fallback
            # (used when RESULTADO column is absent — e.g. some DV formats
            #  only have 'NIVEL' containing text like 'Satisfactorio')
            nivel_score: float | None = None
            if nivel_col_idx is not None and nivel_col_idx < len(row_data):
                _nv = row_data[nivel_col_idx]
                if isinstance(_nv, str):
                    nivel_score = _DV_NIVEL_MAP.get(_nv.strip().lower())
                elif isinstance(_nv, (int, float)):
                    nivel_score = float(_nv)

            # Columns to skip when collecting criteria scores
            _skip_cols = {c for c in (matricula_col_idx, nivel_col_idx) if c is not None}

            if name_col_indices:
                # Use only explicitly detected name columns
                name_parts = [
                    str(row_data[i]).strip()
                    for i in name_col_indices
                    if i < len(row_data)
                    and row_data[i] is not None
                    and str(row_data[i]).strip()
                    and str(row_data[i]).strip().lower() != "nan"
                ]
                # Still collect scores and resultado from the full row
                for col_idx, val in enumerate(row_data):
                    if val is None:
                        continue
                    if col_idx == resultado_col_idx:
                        try:
                            resultado = float(val)
                        except (ValueError, TypeError):
                            pass
                    elif col_idx not in name_col_indices and col_idx not in _skip_cols:
                        if isinstance(val, (int, float)):
                            score_values.append(float(val))
                        elif isinstance(val, str) and val.strip():
                            try:
                                score_values.append(float(val))
                            except ValueError:
                                pass
            else:
                # Fallback: all non-numeric strings become name parts,
                # but skip matrícula and nivel columns to avoid bleed
                for col_idx, val in enumerate(row_data):
                    if val is None:
                        continue
                    if col_idx == resultado_col_idx:
                        try:
                            resultado = float(val)
                        except (ValueError, TypeError):
                            pass
                    elif col_idx in _skip_cols:
                        pass  # skip matrícula and nivel
                    elif isinstance(val, (int, float)):
                        score_values.append(float(val))
                    elif isinstance(val, str) and val.strip():
                        try:
                            score_values.append(float(val))
                        except ValueError:
                            name_parts.append(val.strip())

            student_name = " ".join(name_parts) if name_parts else ""
            if not student_name:
                continue

            # Total priority: pre-computed RESULTADO > sum of criteria > NIVEL text > skip
            if resultado is not None:
                total = resultado
            elif score_values:
                total = sum(score_values)
            elif nivel_score is not None:
                total = nivel_score
            else:
                continue

            record = StudentRecord(
                email="",
                matricula=dv_matricula,
                group=group,
                name=student_name,
                skill_code=skill_code,
                era="2025-3",
                evaluator=evaluator,
                raw_responses=[int(v) for v in score_values],
                total_score=total,
            )
            records.append(record)

        wb.close()
        return records

    # ------------------------------------------------------------------
    # Combined SK07/SK08/SK09 rubric
    # ------------------------------------------------------------------
    def _read_combined_sk07_file(
        self,
        filepath: Path,
    ) -> list[StudentRecord]:
        """Parse an SK07{GROUP}.xlsx file with combined 3-skill rubric.

        Layout:
          Row 2: Subject name
          Row 4: Group + evaluator name
          Row 5: Skill section headers (col G+): "Resolución de problemas" |
                 "Trabajo en equipo" | "Pensamiento crítico"
          Row 6: Criteria sub-headers (21 total: 7 per skill)
          Row 7+: Student data with ÍTEM, MATRÍCULA, 4 name cols, 21 scores

        Returns 3 StudentRecords per student (one for SK07, SK08, SK09).

        Args:
            filepath: Path to an SK07 file.

        Returns:
            List of StudentRecord (3 per student).
        """
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]

        # Extract group from Row 4
        row4 = list(ws.iter_rows(min_row=4, max_row=4, values_only=True))[0]
        group_evaluator = str(row4[0]).strip() if row4[0] else ""
        # Group code is usually the first token (e.g. "AER00A SANCHEZ CONTRERAS...")
        group = group_evaluator.split()[0] if group_evaluator else ""
        evaluator = " ".join(group_evaluator.split()[1:]) if group_evaluator else ""

        # Parse Row 5 to find skill section boundaries
        row5 = list(ws.iter_rows(min_row=5, max_row=5, values_only=True))[0]
        section_starts: list[tuple[int, str]] = []  # (col_idx, sk_code)
        for col_idx, val in enumerate(row5):
            if val is None:
                continue
            text = str(val).strip().lower()
            for key, sk_code in _SECTION_TO_SK.items():
                if key in text:
                    section_starts.append((col_idx, sk_code))
                    break

        if not section_starts:
            logger.warning("No skill sections found in row 5 of %s", filepath.name)
            wb.close()
            return []

        records: list[StudentRecord] = []

        # Read data rows (Row 7+)
        for row in ws.iter_rows(min_row=7, values_only=True):
            if not row or row[0] is None:
                continue

            # Build student name from cols 2–5 (AP_PAT, AP_MAT, NOMBRE, NOMBRE2)
            name_parts = [
                str(row[i]).strip()
                for i in range(2, min(6, len(row)))
                if row[i] is not None and str(row[i]).strip()
                and str(row[i]).strip().lower() != "nan"
            ]
            name = " ".join(name_parts)
            if not name:
                continue

            _mat_raw = row[1] if len(row) > 1 else None
            matricula = str(_mat_raw).strip() if _mat_raw is not None and _mat_raw != 0 else ""
            if matricula.lower() in ("nan", "none"):
                matricula = ""

            # Extract scores for each skill section
            for section_idx, (start_col, sk_code) in enumerate(section_starts):
                criteria_scores: list[float] = []
                # Determine end column: next section start or end of row
                end_col = (
                    section_starts[section_idx + 1][0]
                    if section_idx + 1 < len(section_starts)
                    else len(row)
                )

                for col_idx in range(start_col, end_col):
                    if col_idx < len(row) and row[col_idx] is not None:
                        try:
                            criteria_scores.append(float(row[col_idx]))
                        except (ValueError, TypeError):
                            pass

                if not criteria_scores:
                    continue

                record = StudentRecord(
                    email="",
                    matricula=matricula,
                    group=group,
                    name=name,
                    skill_code=sk_code,
                    era=self._current_era,
                    evaluator=evaluator,
                    raw_responses=criteria_scores,
                )
                record.compute_total()
                records.append(record)

        wb.close()
        return records

    # ------------------------------------------------------------------
    # Adaptabilidad (SK10) rubric
    # ------------------------------------------------------------------
    def _read_adaptabilidad_file(
        self,
        filepath: Path,
    ) -> list[StudentRecord]:
        """Parse an SK10TA{ACTIVITY}.xlsx file with adaptability rubric.

        Similar to SK07 layout but single-skill with 9 criteria.
        May have multiple sheets (one per turno: matutino/vespertino).

        Args:
            filepath: Path to an SK10 file.

        Returns:
            List of StudentRecord for SK10.
        """
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        records: list[StudentRecord] = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            # Skip helper/placeholder sheets
            if sheet_name.lower().startswith("hoja"):
                continue

            try:
                sheet_records = self._parse_rubric_sheet(
                    ws,
                    skill_code="SK10",
                    source_name=f"{filepath.name}/{sheet_name}",
                )
                records.extend(sheet_records)
            except Exception as e:
                logger.error(
                    "Error parsing sheet %s in %s: %s",
                    sheet_name,
                    filepath.name,
                    e,
                )

        wb.close()
        return records

    def _parse_rubric_sheet(
        self,
        ws,
        skill_code: str,
        source_name: str,
    ) -> list[StudentRecord]:
        """Parse a single rubric sheet with standard layout.

        Layout:
          Row 4: Group/evaluator info
          Row 5: Criteria section headers
          Row 6: Column headers (ÍTEM, MATRÍCULA, names, criteria...)
          Row 7+: Data

        Args:
            ws: An openpyxl worksheet.
            skill_code: SK code to assign.
            source_name: For logging.

        Returns:
            List of StudentRecord.
        """
        records: list[StudentRecord] = []

        # Extract group from Row 4
        row4 = list(ws.iter_rows(min_row=4, max_row=4, values_only=True))
        if not row4:
            return records
        row4 = row4[0]
        group_text = str(row4[0]).strip() if row4[0] else ""
        group = group_text.split()[0] if group_text else ""
        evaluator = " ".join(group_text.split()[1:]) if group_text else ""

        # Read data rows
        for row in ws.iter_rows(min_row=7, values_only=True):
            if not row or row[0] is None:
                continue

            name_parts = [
                str(row[i]).strip()
                for i in range(2, min(6, len(row)))
                if row[i] is not None and str(row[i]).strip()
                and str(row[i]).strip().lower() != "nan"
            ]
            name = " ".join(name_parts)
            if not name:
                continue

            _mat_raw = row[1] if len(row) > 1 else None
            matricula = str(_mat_raw).strip() if _mat_raw is not None and _mat_raw != 0 else ""
            if matricula.lower() in ("nan", "none"):
                matricula = ""

            # Criteria scores from col 6 onward
            criteria_scores: list[float] = []
            for col_idx in range(_SK07_META_COLS, len(row)):
                val = row[col_idx]
                if val is not None:
                    try:
                        criteria_scores.append(float(val))
                    except (ValueError, TypeError):
                        pass

            if not criteria_scores:
                continue

            record = StudentRecord(
                email="",
                matricula=matricula,
                group=group,
                name=name,
                skill_code=skill_code,
                era=self._current_era,
                evaluator=evaluator,
                raw_responses=criteria_scores,
            )
            record.compute_total()
            records.append(record)

        return records
