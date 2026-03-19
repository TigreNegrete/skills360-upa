# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the App

```bash
python main.py
```

Install dependencies:
```bash
pip install flet pandas openpyxl fpdf2
```

There are no automated tests currently. The `tests/` directory exists but is empty.

## Architecture Overview

**Skills 360** is a Flet-based desktop app for UPA (Universidad Politécnica de Aguascalientes) that consolidates soft-skills evaluation data from Excel files, scores students against interpretation rules, and generates PDF reports.

### MVC + Service Layer

```
main.py (Flet app init + logging)
    └── AppController (controllers/app_controller.py)
            ├── Views: home_view, results_view, report_view
            └── Services: consolidator → scorer → pdf_generator
```

- **AppController** owns all shared state (`root_dir`, the consolidated DataFrame, interpretaciones). It runs consolidation and PDF generation on background daemon threads and updates the UI via callbacks.
- **Views** are pure UI — they call controller methods and receive callbacks; no data logic.
- **Services** are stateless functions/classes; they receive inputs, return outputs.

### Data Ingestion Pipeline

`consolidator.py` iterates over every `(skill_code, era)` pair. For each pair it asks `reader_factory.py` for the appropriate reader and data path, then calls `reader.read()` which returns a list of `StudentRecord` objects. All records are assembled into a single pandas DataFrame.

**Reader selection logic** (in `reader_factory.py`):
- Era `2024-3` (legacy, folder `BASES DE DATOS/`):
  - SK01–SK04: `LegacyFormsReader` (Likert text → numeric via `LIKERT_MAP` in `config.py`)
  - SK05, SK06, SK10–SK12: `LegacyFormsReader` (already numeric)
  - SK07/SK08/SK09: `RubricReader` (all three skills live in the SK07 folder)
- Era `2025-3` (folder `SOFT SKILLS 360 2025-3/`):
  - SK01, SK03–SK05: `FormsResponseReader`
  - SK02, SK07–SK10: `RubricReader`
  - SK11–SK12: `FormsResponseReader` (special multi-sheet Creatividad e Innovación workbook)

### Scoring

`scorer.py` loads `interpretaciones.xlsx` (parsed by `interpretaciones.py`) and maps each row's `total_score` to one of 5 levels (Nivel Bajo → Nivel Alto) per skill. Out-of-range scores fall back to an estimation; unmatched records are logged.

### Key Configuration (`config.py`)

All magic values live here: SK code lists, Likert text-to-number map, folder/filename patterns, Excel sheet names and row offsets. When adding a new skill or era, start here.

### Adding a New Reader Format

1. Create a subclass of `BaseReader` in `services/readers/`.
2. Register it in `reader_factory.py`'s routing table.
3. Add any new config keys to `config.py`.
