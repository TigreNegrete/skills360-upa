"""
config.py — Centralized configuration for Skills 360.

All paths, SK mappings, Likert scales, and file patterns are defined here.
NO magic numbers or hardcoded paths should exist outside this module.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Final

# ---------------------------------------------------------------------------
# Root Data Directory (set dynamically by the UI / controller)
# ---------------------------------------------------------------------------
# This will be overwritten at runtime when the user picks a folder via Flet.
ROOT_DATA_DIR: Path = Path(".")

# Paths relative to ROOT_DATA_DIR
REL_BASES_DE_DATOS: Final[str] = "BASES DE DATOS"
REL_2025_FOLDER: Final[str] = "SOFT SKILLS 360 2025-3"
REL_NOMENCLATURA: Final[str] = os.path.join(REL_BASES_DE_DATOS, "Nomenclatura de archivos.xlsx")
REL_INTERPRETACIONES: Final[str] = "interpretaciones.xlsx"


def get_bases_de_datos_path() -> Path:
    """Return the absolute path to the BASES DE DATOS directory."""
    return ROOT_DATA_DIR / REL_BASES_DE_DATOS


def get_2025_path() -> Path:
    """Return the absolute path to the SOFT SKILLS 360 2025-3 directory."""
    return ROOT_DATA_DIR / REL_2025_FOLDER


def get_nomenclatura_path() -> Path:
    """Return the absolute path to Nomenclatura de archivos.xlsx."""
    return ROOT_DATA_DIR / REL_NOMENCLATURA


def get_interpretaciones_path() -> Path:
    """Return the absolute path to interpretaciones.xlsx."""
    return ROOT_DATA_DIR / REL_INTERPRETACIONES


# ---------------------------------------------------------------------------
# SK Codes & Names
# ---------------------------------------------------------------------------
SK_CODES: Final[list[str]] = [
    "SK01", "SK02", "SK03", "SK04", "SK05", "SK06",
    "SK07", "SK08", "SK09", "SK10", "SK11", "SK12",
]

SK_NAMES: Final[dict[str, str]] = {
    "SK01": "Resiliencia y Gestión de Emociones",
    "SK02": "Comunicación Efectiva",
    "SK03": "Gestión del Tiempo",
    "SK04": "Empatía y Relaciones Humanas",
    "SK05": "Toma de Decisiones",
    "SK06": "Liderazgo",
    "SK07": "Trabajo en Equipo",
    "SK08": "Pensamiento Crítico",
    "SK09": "Resolución de Problemas",
    "SK10": "Adaptabilidad",
    "SK11": "Creatividad",
    "SK12": "Innovación",
}

# SK08 and SK09 do NOT have their own data folder.
# Their data lives inside the SK07 combined rubric.
SK_ALIASES: Final[dict[str, str]] = {
    "SK08": "SK07",
    "SK09": "SK07",
}

# ---------------------------------------------------------------------------
# Likert Scale Mapping (Forms-based SKxx files)
# ---------------------------------------------------------------------------
LIKERT_MAP: Final[dict[str, int]] = {
    "Casi siempre": 5,
    "Frecuentemente": 4,
    "A veces": 3,
    "Rara vez": 2,
    "Nunca": 1,
}

# ---------------------------------------------------------------------------
# 2025-3 Skill Folder Names → SK Code Mapping
# ---------------------------------------------------------------------------
# Maps the human-readable folder names under SOFT SKILLS 360 2025-3
# to their corresponding SK codes.
SKILL_2025_FOLDER_TO_SK: Final[dict[str, list[str]]] = {
    "Resiliencia y Gestión de Emociones": ["SK01"],
    "Comunicación Efectiva": ["SK02"],
    "Gestión del Tiempo": ["SK03"],
    "Empatía y relaciones humanas": ["SK04"],
    "Toma de decisiones": ["SK05"],
    "Liderazgo": ["SK06"],
    "Trabajo en equipo, Pensamiento Critico -Resolución de Problemas": ["SK07", "SK08", "SK09"],
    "Adaptabilidad": ["SK10"],
    "Creatividad e Innovación": ["SK11", "SK12"],
}

# Reverse lookup: SK code → 2025-3 folder name
SK_TO_2025_FOLDER: Final[dict[str, str]] = {}
for _folder, _codes in SKILL_2025_FOLDER_TO_SK.items():
    for _code in _codes:
        SK_TO_2025_FOLDER[_code] = _folder

# ---------------------------------------------------------------------------
# File Patterns (2025-3 per-evaluator rubric files)
# ---------------------------------------------------------------------------
# Pattern: DV_2025-3_SOFT_SKILL_{GROUP}_{EVALUATOR}.xlsx
EVALUATOR_FILE_REGEX: Final[re.Pattern[str]] = re.compile(
    r"^DV_2025-3_SOFT_SKILL_(?P<group>[A-Z]{2,4}\d{2}[A-Z]?)_(?P<evaluator>.+)\.xlsx$",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Nomenclatura Parser Config
# ---------------------------------------------------------------------------
NOMENCLATURA_SHEET: Final[str] = "Hoja2"
NOMENCLATURA_HEADER_ROW: Final[int] = 3   # Row with GRUPO | SK01 | SK02 ...
NOMENCLATURA_DATA_START_ROW: Final[int] = 4  # First group row

# ---------------------------------------------------------------------------
# Interpretaciones Parser Config
# ---------------------------------------------------------------------------
INTERPRETACIONES_SHEET: Final[str] = "Hoja2"
INTERPRETACIONES_DATA_START_ROW: Final[int] = 4  # First SK row (SK01)
INTERPRETACIONES_DATA_END_ROW: Final[int] = 15    # Last SK row (SK12)

# Interpretation level names (columns C through G in interpretaciones.xlsx)
INTERPRETATION_LEVELS: Final[list[str]] = [
    "Nivel Bajo",
    "Medio-Bajo",
    "Nivel Medio",
    "Nivel Medio Alto",
    "Nivel Alto",
]

# Regex to extract score range from interpretation cell text.
# Matches patterns like "(18 a 42 puntos)", "(0 - 2 puntos)", "(2.1 - 4 puntos)"
SCORE_RANGE_REGEX: Final[re.Pattern[str]] = re.compile(
    r"\((\d+(?:\.\d+)?)\s*(?:a|-)\s*(\d+(?:\.\d+)?)\s*puntos?\)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Output Defaults
# ---------------------------------------------------------------------------
DEFAULT_OUTPUT_DIR_NAME: Final[str] = "skills360_output"
CSV_FILENAME: Final[str] = "consolidado_skills360.csv"
PDF_OUTPUT_SUBDIR: Final[str] = "reportes_pdf"
