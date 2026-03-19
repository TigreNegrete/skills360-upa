"""
forms_response_reader.py — Reader for 2025-3 single-file Forms responses.

Handles skills whose 2025-3 data is a single Google Forms response file:
  - Resiliencia y Gestión de Emociones (SK01)
  - Gestión del Tiempo (SK03)
  - Empatía y relaciones humanas (SK04)

These files have:
  Row 1: Headers → Timestamp | email | nombre | grupo | score1 | score2 | ...
  Row 2+: Responses with NUMERIC Likert values (already converted, not text)

Also handles the special Creatividad e Innovación format:
  - Multi-sheet workbook (one sheet per group)
  - Row 6: Headers → # | Matrícula | Nombre | Creatividad | Innovación | PROM_C | PROM_I
  - Row 7+: Data rows

### 💡 Mentor's Note:
Unlike the legacy format, the 2025-3 Forms responses already contain
numeric scores (1-5) instead of text. This simplifies parsing but means
we need a separate reader that skips the Likert text→numeric conversion.
"""
from __future__ import annotations

import logging
from pathlib import Path

import openpyxl
import pandas as pd

from models.student_record import StudentRecord
from services.readers.base_reader import BaseReader

logger = logging.getLogger(__name__)


class FormsResponseReader(BaseReader):
    """Reader for 2025-3 single-file Google Forms response .xlsx files.

    Detects whether the file is a standard Forms response (SK01/SK03/SK04)
    or a Creatividad e Innovación workbook.
    """

    def read(self, folder_path: Path, skill_code: str) -> list[StudentRecord]:
        """Read student records from a 2025-3 forms response folder.

        Args:
            folder_path: Path to a 2025-3 skill subfolder containing one .xlsx.
            skill_code: The SK code being read (may be a list key like 'SK01').

        Returns:
            List of StudentRecord.
        """
        records: list[StudentRecord] = []

        if not folder_path.exists() or not folder_path.is_dir():
            logger.warning("Forms response folder not found: %s", folder_path)
            return records

        xlsx_files = [
            f for f in folder_path.iterdir()
            if f.suffix.lower() == ".xlsx" and not f.name.startswith("~$")
        ]

        if not xlsx_files:
            logger.warning("No .xlsx files in forms folder: %s", folder_path)
            return records

        filepath = xlsx_files[0]

        # Detect format: Creatividad e Innovación has specific multi-sheet layout
        if "creatividad" in folder_path.name.lower():
            return self._read_creatividad_innovacion(filepath)
        else:
            return self._read_standard_forms(filepath, skill_code)

    def can_handle(self, folder_path: Path) -> bool:
        """Check if folder contains a single Forms response .xlsx.

        Args:
            folder_path: Path to inspect.

        Returns:
            True if folder contains exactly one .xlsx that looks like Forms output.
        """
        if not folder_path.exists() or not folder_path.is_dir():
            return False
        xlsx_files = [
            f for f in folder_path.iterdir()
            if f.suffix.lower() == ".xlsx" and not f.name.startswith("~$")
        ]
        # Single-file folders with Forms responses
        return len(xlsx_files) == 1

    # ------------------------------------------------------------------
    # Standard Forms responses (SK01, SK03, SK04)
    # ------------------------------------------------------------------
    def _read_standard_forms(
        self,
        filepath: Path,
        skill_code: str,
    ) -> list[StudentRecord]:
        """Parse a standard Google Forms response .xlsx.

        Layout:
          Row 1: Headers → Timestamp | email | nombre | grupo | q1 | q2 | ...
          Row 2+: Responses with numeric Likert scores (1–5)

        Args:
            filepath: Path to the Forms response file.
            skill_code: SK code to assign.

        Returns:
            List of StudentRecord.
        """
        df = pd.read_excel(filepath, header=0, dtype=str)

        if df.empty:
            logger.debug("Empty forms file: %s", filepath.name)
            return []

        records: list[StudentRecord] = []
        columns = list(df.columns)

        # Find the group column (usually column index 3, header contains "grupo")
        group_col_idx = None
        name_col_idx = None
        email_col_idx = None
        first_score_col_idx = None

        for idx, col in enumerate(columns):
            col_lower = str(col).lower()
            if "correo" in col_lower or "email" in col_lower or "@" in col_lower:
                email_col_idx = idx
            elif "nombre" in col_lower or "escribe" in col_lower:
                name_col_idx = idx
            elif "grupo" in col_lower or "elige" in col_lower:
                group_col_idx = idx

        # Score columns: everything after the metadata columns
        # Typically column index 4+ (after timestamp, email, name, grupo)
        meta_end = max(
            filter(lambda x: x is not None, [email_col_idx, name_col_idx, group_col_idx]),
            default=2,
        ) + 1
        score_columns = columns[meta_end:]

        for _, row in df.iterrows():
            email = _safe_str(row.iloc[email_col_idx]) if email_col_idx is not None else ""
            name = _safe_str(row.iloc[name_col_idx]) if name_col_idx is not None else ""
            group = _safe_str(row.iloc[group_col_idx]) if group_col_idx is not None else ""

            if not name:
                continue

            raw_responses: list[float] = []
            for col in score_columns:
                val = _safe_str(row.get(col, ""))
                try:
                    raw_responses.append(float(val))
                except (ValueError, TypeError):
                    if val:
                        raw_responses.append(0)

            record = StudentRecord(
                email=email,
                group=group,
                name=name,
                skill_code=skill_code,
                era="2025-3",
                raw_responses=raw_responses,
            )
            record.compute_total()
            records.append(record)

        logger.info(
            "FormsResponseReader: %s → %d records from %s",
            skill_code,
            len(records),
            filepath.name,
        )
        return records

    # ------------------------------------------------------------------
    # Creatividad e Innovación (multi-sheet, one per group)
    # ------------------------------------------------------------------
    def _read_creatividad_innovacion(
        self,
        filepath: Path,
    ) -> list[StudentRecord]:
        """Parse the Creatividad e Innovación multi-sheet workbook.

        Each sheet is a group. Layout per sheet:
          Row 6: Headers → # | Matrícula | Nombre | Creatividad | Innovación |
                            PROMEDIO CREATIVIDAD | PROMEDIO INNOVACION
          Row 7+: Student data

        Returns TWO records per student: one for SK11, one for SK12.

        Args:
            filepath: Path to the workbook.

        Returns:
            List of StudentRecord (SK11 and SK12).
        """
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        records: list[StudentRecord] = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            group = sheet_name.strip()

            # Read Row 5 to get professor name
            row5 = list(ws.iter_rows(min_row=5, max_row=5, values_only=True))
            professor = ""
            if row5 and len(row5[0]) > 2 and row5[0][2]:
                professor = str(row5[0][2]).strip()

            # Read Row 6 headers to detect column positions dynamically
            row6 = list(ws.iter_rows(min_row=6, max_row=6, values_only=True))
            hdrs_raw = row6[0] if row6 else []
            hdrs = [
                str(h).strip().lower().replace(" ", "").replace(".", "").replace("_", "")
                if h is not None else ""
                for h in hdrs_raw
            ]

            matricula_col = 1          # fallback
            name_col_indices: list[int] = []
            crea_raw_col: int | None = None
            innov_raw_col: int | None = None
            crea_prom_col: int | None = None
            innov_prom_col: int | None = None

            for i, h in enumerate(hdrs):
                if any(k in h for k in ("matricula", "clave", "nocontrol", "matr")):
                    matricula_col = i
                elif any(k in h for k in ("appat", "paterno")):
                    name_col_indices.append(i)
                elif any(k in h for k in ("apmat", "materno")):
                    name_col_indices.append(i)
                elif h.startswith("nombre"):
                    name_col_indices.append(i)
                elif "creati" in h and "prom" in h:
                    crea_prom_col = i
                elif "innov" in h and "prom" in h:
                    innov_prom_col = i
                elif "creati" in h:
                    crea_raw_col = i
                elif "innov" in h:
                    innov_raw_col = i

            if not name_col_indices:
                name_col_indices = [2]          # fallback
            if crea_prom_col is None:
                crea_prom_col = 5               # fallback
            if innov_prom_col is None:
                innov_prom_col = 6              # fallback

            # Read data from Row 7+
            for row in ws.iter_rows(min_row=7, values_only=True):
                if not row or row[0] is None:
                    continue

                _mat = row[matricula_col] if matricula_col < len(row) else None
                matricula = str(_mat).strip() if _mat is not None else ""
                if matricula.lower() in ("nan", "none"):
                    matricula = ""
                name_parts = [
                    str(row[i]).strip()
                    for i in name_col_indices
                    if i < len(row) and row[i] is not None
                    and str(row[i]).strip()
                    and str(row[i]).strip().lower() != "nan"
                ]
                name = " ".join(name_parts)

                if not name:
                    continue

                creatividad_raw = (
                    _parse_numeric(row[crea_raw_col])
                    if crea_raw_col is not None and crea_raw_col < len(row)
                    else None
                )
                innovacion_raw = (
                    _parse_numeric(row[innov_raw_col])
                    if innov_raw_col is not None and innov_raw_col < len(row)
                    else None
                )
                creatividad_prom = (
                    _parse_numeric(row[crea_prom_col])
                    if crea_prom_col < len(row)
                    else None
                )
                innovacion_prom = (
                    _parse_numeric(row[innov_prom_col])
                    if innov_prom_col < len(row)
                    else None
                )

                # Use PROMEDIO if available, else raw score
                if creatividad_prom is not None:
                    records.append(StudentRecord(
                        email="",
                        matricula=matricula,
                        group=group,
                        name=name,
                        skill_code="SK11",
                        era="2025-3",
                        evaluator=professor,
                        raw_responses=[creatividad_raw] if creatividad_raw is not None else [],
                        total_score=creatividad_prom,
                    ))

                if innovacion_prom is not None:
                    records.append(StudentRecord(
                        email="",
                        matricula=matricula,
                        group=group,
                        name=name,
                        skill_code="SK12",
                        era="2025-3",
                        evaluator=professor,
                        raw_responses=[innovacion_raw] if innovacion_raw is not None else [],
                        total_score=innovacion_prom,
                    ))

        wb.close()
        logger.info(
            "FormsResponseReader: Creatividad/Innovación → %d records",
            len(records),
        )
        return records


def _safe_str(value: object) -> str:
    """Convert a value to a stripped string, or '' if None/NaN."""
    if value is None:
        return ""
    s = str(value).strip()
    if s.lower() == "nan":
        return ""
    return s


def _parse_numeric(value: object) -> float | None:
    """Try to parse a numeric value, return None if not possible."""
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None
