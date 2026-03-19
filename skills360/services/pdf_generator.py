"""
pdf_generator.py — Generate per-student PDF reports using FPDF2.

Each report contains:
  - Student header (name, group, era)
  - Skills summary table with color-coded levels
  - Visual score bar chart (colored rectangles, one per skill)
  - Detailed interpretation texts
"""
from __future__ import annotations

import logging
import unicodedata
from pathlib import Path
from typing import Optional

from fpdf import FPDF

from config import SK_CODES, SK_NAMES, PDF_OUTPUT_SUBDIR

logger = logging.getLogger(__name__)

# Color scheme for interpretation levels (R, G, B)
_LEVEL_COLORS: dict[str, tuple[int, int, int]] = {
    "Nivel Bajo": (220, 53, 69),
    "Medio-Bajo": (255, 152, 0),
    "Nivel Medio": (255, 193, 7),
    "Nivel Medio Alto": (76, 175, 80),
    "Nivel Alto": (33, 150, 243),
}
_DEFAULT_COLOR: tuple[int, int, int] = (158, 158, 158)


# ---------------------------------------------------------------------------
# Unicode → Latin-1 sanitizer
# ---------------------------------------------------------------------------

def _safe_text(text: str) -> str:
    """Sanitize a string for FPDF built-in fonts (Latin-1 encoding).

    FPDF's built-in fonts (Helvetica, Times, Courier) are limited to
    Latin-1 (ISO-8859-1). This function:
    1. Replaces common Unicode punctuation with ASCII equivalents.
    2. Decomposes accented characters (é → e + combining accent) and
       keeps the base letter.
    3. Replaces anything still unrepresentable with "?".
    """
    if not text:
        return ""

    # Step 1: replace known problematic codepoints
    _REPLACEMENTS = {
        "\u2014": "-",   # em-dash
        "\u2013": "-",   # en-dash
        "\u2018": "'",   # left single quotation mark
        "\u2019": "'",   # right single quotation mark
        "\u201c": '"',   # left double quotation mark
        "\u201d": '"',   # right double quotation mark
        "\u2026": "...", # horizontal ellipsis
        "\u00b7": ".",   # middle dot
        "\u2022": "-",   # bullet
    }
    for src, dst in _REPLACEMENTS.items():
        text = text.replace(src, dst)

    # Step 2: decompose remaining non-Latin-1 chars
    result: list[str] = []
    for ch in text:
        try:
            ch.encode("latin-1")
            result.append(ch)
        except UnicodeEncodeError:
            # Decompose (e.g. "é" → "e" + combining accent)
            decomposed = unicodedata.normalize("NFKD", ch)
            added = False
            for base_ch in decomposed:
                try:
                    base_ch.encode("latin-1")
                    result.append(base_ch)
                    added = True
                    break
                except UnicodeEncodeError:
                    continue
            if not added:
                result.append("?")

    return "".join(result)


# ---------------------------------------------------------------------------
# FPDF subclass
# ---------------------------------------------------------------------------

class SkillsPDFReport(FPDF):
    """Custom FPDF subclass for Skills 360 reports."""

    def header(self):
        self.set_font("Helvetica", "B", 14)
        self.set_text_color(33, 37, 41)
        self.cell(
            0, 10,
            _safe_text("Skills 360 - Reporte de Evaluacion"),
            align="C", new_x="LMARGIN", new_y="NEXT",
        )
        self.set_font("Helvetica", "", 8)
        self.set_text_color(108, 117, 125)
        self.cell(
            0, 5,
            _safe_text("Universidad Politecnica de Aguascalientes"),
            align="C", new_x="LMARGIN", new_y="NEXT",
        )
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(108, 117, 125)
        self.cell(0, 10, f"Pagina {self.page_no()}/{{nb}}", align="C")


# ---------------------------------------------------------------------------
# Visual bar chart helpers
# ---------------------------------------------------------------------------

def _draw_score_bars(pdf: FPDF, skill_scores: dict[str, dict]) -> None:
    """Draw a horizontal bar chart — one colored bar per skill.

    Uses FPDF's rect() to draw filled rectangles proportional to
    each skill's total_score relative to the maximum in the report.
    """
    # Determine normalization ceiling
    raw_scores = [
        d.get("total_score", 0)
        for d in skill_scores.values()
        if isinstance(d.get("total_score"), (int, float))
    ]
    max_score = max(max(raw_scores), 1) if raw_scores else 1

    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(33, 37, 41)
    pdf.cell(0, 8, "Perfil Visual de Habilidades", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    label_w = 52   # mm — skill label column
    bar_max_w = 85  # mm — max bar width
    score_w = 18   # mm — score text column
    row_h = 7      # mm — row height

    for sk_code in SK_CODES:
        data = skill_scores.get(sk_code, {})
        score = data.get("total_score", 0)
        level = data.get("level", "")
        sk_name = SK_NAMES.get(sk_code, sk_code)

        if not isinstance(score, (int, float)):
            score = 0

        color = _LEVEL_COLORS.get(level, _DEFAULT_COLOR)
        bar_w = max(1.0, (score / max_score) * bar_max_w)

        x = pdf.get_x()
        y = pdf.get_y()

        # Label: "SK01: Resiliencia..."
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(33, 37, 41)
        label = _safe_text(f"{sk_code}: {sk_name[:22]}")
        pdf.cell(label_w, row_h, label, border=0)

        # Filled bar rectangle
        pdf.set_fill_color(*color)
        bar_y = y + (row_h - 5) / 2
        pdf.rect(x + label_w, bar_y, bar_w, 5, style="F")

        # Score text
        pdf.set_xy(x + label_w + bar_max_w + 2, y)
        pdf.set_text_color(*color)
        pdf.set_font("Helvetica", "B", 7)
        pdf.cell(score_w, row_h, f"{score:.0f}", border=0)

        pdf.set_xy(x, y + row_h)

    pdf.ln(5)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_student_pdf(
    student_name: str,
    group: str,
    era: str,
    skill_scores: dict[str, dict],
    output_dir: Path,
    matricula: str = "",
) -> Optional[Path]:
    """Generate a single-student PDF report.

    Args:
        student_name: Full student name.
        group: Group code.
        era: Evaluation era.
        skill_scores: SK code → {total_score, level, interpretation}.
        output_dir: Directory to write the PDF into.
        matricula: Student matrícula / ID (optional, shown in header if present).

    Returns:
        Path to the generated PDF, or None on error.
    """
    try:
        pdf = SkillsPDFReport()
        pdf.alias_nb_pages()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=20)

        # --- Student info ---
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(33, 37, 41)
        pdf.cell(
            0, 8, _safe_text(f"Alumno: {student_name}"),
            new_x="LMARGIN", new_y="NEXT",
        )
        pdf.set_font("Helvetica", "", 10)
        # Build info line: include matrícula only when available
        info_parts = []
        if matricula:
            info_parts.append(f"Matricula: {matricula}")
        info_parts.append(f"Grupo: {group}")
        info_parts.append(f"Periodo: {era}")
        pdf.cell(
            0, 6, _safe_text("  |  ".join(info_parts)),
            new_x="LMARGIN", new_y="NEXT",
        )
        pdf.ln(8)

        # --- Summary table ---
        col_widths = [15, 90, 25, 60]
        headers = ["SK", "Habilidad", "Puntaje", "Nivel"]

        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(52, 58, 64)
        pdf.set_text_color(255, 255, 255)
        for header, width in zip(headers, col_widths):
            pdf.cell(width, 8, _safe_text(header), border=1, fill=True, align="C")
        pdf.ln()

        pdf.set_font("Helvetica", "", 8)
        for i, sk_code in enumerate(SK_CODES):
            sk_name = SK_NAMES.get(sk_code, sk_code)
            data = skill_scores.get(sk_code, {})
            score = data.get("total_score", "-")
            level = data.get("level", "-")

            color = _LEVEL_COLORS.get(level, _DEFAULT_COLOR) if isinstance(level, str) else _DEFAULT_COLOR

            pdf.set_text_color(33, 37, 41)
            pdf.set_fill_color(248, 249, 250) if i % 2 == 0 else pdf.set_fill_color(255, 255, 255)

            pdf.cell(col_widths[0], 8, sk_code, border=1, fill=True, align="C")
            pdf.cell(col_widths[1], 8, _safe_text(sk_name[:45]), border=1, fill=True)

            score_str = f"{score:.1f}" if isinstance(score, (int, float)) else str(score)
            pdf.cell(col_widths[2], 8, score_str, border=1, fill=True, align="C")

            pdf.set_text_color(*color)
            pdf.set_font("Helvetica", "B", 8)
            pdf.cell(col_widths[3], 8, _safe_text(str(level)), border=1, fill=True, align="C")

            pdf.ln()
            pdf.set_font("Helvetica", "", 8)

        # --- Visual bar chart ---
        pdf.ln(8)
        _draw_score_bars(pdf, skill_scores)

        # --- Detailed interpretations ---
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(33, 37, 41)
        pdf.cell(0, 8, "Interpretaciones Detalladas", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

        for sk_code in SK_CODES:
            data = skill_scores.get(sk_code, {})
            interpretation = data.get("interpretation", "")
            level = data.get("level", "")
            if not interpretation:
                continue

            sk_name = SK_NAMES.get(sk_code, sk_code)
            color = _LEVEL_COLORS.get(level, _DEFAULT_COLOR) if isinstance(level, str) else _DEFAULT_COLOR

            pdf.set_font("Helvetica", "B", 9)
            pdf.set_text_color(*color)
            header_line = _safe_text(f"{sk_code} - {sk_name} ({level})")
            pdf.cell(0, 6, header_line, new_x="LMARGIN", new_y="NEXT")

            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(73, 80, 87)
            pdf.multi_cell(0, 5, _safe_text(interpretation))
            pdf.ln(3)

        # --- Save ---
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_name = "".join(
            c if c.isalnum() or c in " _-" else "_" for c in student_name
        )
        # Include matrícula in filename when available for unique identification
        if matricula:
            output_path = output_dir / f"Skills360_{safe_name}_{matricula}_{group}.pdf"
        else:
            output_path = output_dir / f"Skills360_{safe_name}_{group}.pdf"
        pdf.output(str(output_path))
        logger.info("Generated PDF: %s", output_path)
        return output_path

    except Exception as exc:
        logger.error("Error generating PDF for %s: %s", student_name, exc)
        return None


def generate_batch_pdfs(
    df,
    output_dir: Path,
    progress_callback=None,
) -> list[Path]:
    """Generate PDF reports for every student in the wide-format DataFrame.

    Args:
        df: Wide-format DataFrame (one row per student). Expected columns:
            display_name, normalized_name, group, eras,
            SK01..SK12 (scores), SK01_level..SK12_level,
            SK01_interpretation..SK12_interpretation.
        output_dir: Root output directory; PDFs go in a sub-folder.
        progress_callback: Optional (current, total, message) callback.

    Returns:
        List of paths to generated PDFs.
    """
    import re as _re
    import pandas as _pd

    pdf_dir = output_dir / PDF_OUTPUT_SUBDIR
    generated: list[Path] = []
    total = len(df)
    # Pattern: matrícula-like identity_key (letters + 4+ digits, e.g. 'UP240687')
    _mat_pattern = _re.compile(r"^[A-Z]{1,4}\d{4,}", _re.IGNORECASE)

    for current, (_, row) in enumerate(df.iterrows(), start=1):
        name = str(row.get("display_name") or row.get("normalized_name") or "")
        group = str(row.get("group", ""))
        era = str(row.get("eras", ""))
        # identity_key is the matrícula for ID-bearing students
        identity_key = str(row.get("identity_key", ""))
        # Only show as matrícula if it looks like one (not a fallback name)
        matricula = identity_key if _mat_pattern.match(identity_key) else ""

        if progress_callback:
            progress_callback(current, total, f"Generando PDF: {name}")

        # Build skill_scores dict by reading wide-format columns dynamically
        skill_scores: dict[str, dict] = {}
        for sk in SK_CODES:
            raw_score = row.get(sk)
            if raw_score is None or (isinstance(raw_score, float) and _pd.isna(raw_score)):
                continue
            level = row.get(f"{sk}_level", "")
            interp = row.get(f"{sk}_interpretation", "")
            skill_scores[sk] = {
                "total_score": float(raw_score),
                "level": level if isinstance(level, str) else "",
                "interpretation": _safe_text(interp) if isinstance(interp, str) else "",
            }

        path = generate_student_pdf(
            name, group, era, skill_scores, pdf_dir, matricula=matricula,
        )
        if path:
            generated.append(path)

    logger.info("Generated %d/%d PDFs in %s", len(generated), total, pdf_dir)
    return generated
