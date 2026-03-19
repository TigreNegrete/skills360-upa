"""
app_controller.py — Orchestrates services ↔ views.

The controller is the central nervous system: it calls the consolidator,
scorer, and PDF generator in response to UI actions, and pushes results
back to the views.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

import config
from services.interpretaciones import load_interpretaciones, InterpretacionesMap
from services.consolidator import consolidate_all, pivot_to_wide
from services.scorer import apply_scores
from services.pdf_generator import generate_batch_pdfs

logger = logging.getLogger(__name__)

# Callback signatures
ProgressCallback = Optional[Callable[[int, int, str], None]]
CompletionCallback = Optional[Callable[[pd.DataFrame, str], None]]
ErrorCallback = Optional[Callable[[str], None]]


class AppController:
    """Main application controller for Skills 360.

    Manages the workflow: load config → consolidate → score → export/PDF.
    Runs processing on a background thread to keep the UI responsive.
    """

    def __init__(self):
        self.df: Optional[pd.DataFrame] = None
        self.interpretaciones: Optional[InterpretacionesMap] = None
        self._root_dir: Optional[Path] = None

    @property
    def root_dir(self) -> Optional[Path]:
        return self._root_dir

    def set_root_dir(self, path: str | Path) -> None:
        """Set the root data directory and update config.

        Args:
            path: Path to the 'Skills 360 UPA ACADEMIA' folder.
        """
        self._root_dir = Path(path)
        config.ROOT_DATA_DIR = self._root_dir
        logger.info("Root data directory set to: %s", self._root_dir)

    def run_consolidation(
        self,
        progress_callback: ProgressCallback = None,
        completion_callback: CompletionCallback = None,
        error_callback: ErrorCallback = None,
    ) -> None:
        """Run the full consolidation + scoring pipeline in a background thread.

        Args:
            progress_callback: (current, total, message) for progress updates.
            completion_callback: (df, message) called on success.
            error_callback: (error_message) called on failure.
        """
        def _worker():
            try:
                # Step 1: Load interpretaciones
                if progress_callback:
                    progress_callback(0, 100, "Cargando interpretaciones...")

                interp_path = config.get_interpretaciones_path()
                self.interpretaciones = load_interpretaciones(interp_path)

                # Step 2: Consolidate all data
                if progress_callback:
                    progress_callback(5, 100, "Consolidando datos...")

                def _consolidation_progress(current, total, msg):
                    # Map consolidation progress to 5-80% range
                    pct = 5 + int((current / max(total, 1)) * 75)
                    if progress_callback:
                        progress_callback(pct, 100, msg)

                self.df = consolidate_all(
                    progress_callback=_consolidation_progress,
                )

                # Step 3: Apply scores
                if progress_callback:
                    progress_callback(80, 100, "Aplicando interpretaciones...")

                if not self.df.empty and self.interpretaciones:
                    self.df = apply_scores(self.df, self.interpretaciones)

                # Step 4: Pivot to wide format (one row per student)
                if progress_callback:
                    progress_callback(90, 100, "Consolidando por alumno...")

                if not self.df.empty:
                    self.df = pivot_to_wide(self.df)

                # Step 5: Done
                if progress_callback:
                    progress_callback(100, 100, "¡Consolidación completa!")

                student_count = len(self.df) if self.df is not None else 0
                msg = f"Se consolidaron {student_count} alumnos exitosamente."

                if completion_callback:
                    completion_callback(self.df, msg)

            except Exception as e:
                logger.error("Consolidation error: %s", e, exc_info=True)
                if error_callback:
                    error_callback(f"Error en la consolidación: {e}")

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def export_csv(self, output_dir: Path) -> Optional[Path]:
        """Export the consolidated DataFrame to CSV.

        Args:
            output_dir: Directory to save the CSV.

        Returns:
            Path to the CSV file, or None if no data.
        """
        if self.df is None or self.df.empty:
            logger.warning("No data to export.")
            return None

        output_dir.mkdir(parents=True, exist_ok=True)
        csv_path = output_dir / config.CSV_FILENAME
        self.df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        logger.info("CSV exported: %s", csv_path)
        return csv_path

    def generate_pdfs(
        self,
        output_dir: Path,
        progress_callback: ProgressCallback = None,
        completion_callback: CompletionCallback = None,
        error_callback: ErrorCallback = None,
    ) -> None:
        """Generate PDF reports in a background thread.

        Args:
            output_dir: Root output directory.
            progress_callback: (current, total, message) callback.
            completion_callback: (df, message) called on success.
            error_callback: (error_message) called on failure.
        """
        def _worker():
            try:
                if self.df is None or self.df.empty:
                    if error_callback:
                        error_callback("No hay datos para generar reportes.")
                    return

                paths = generate_batch_pdfs(
                    self.df,
                    output_dir,
                    progress_callback=progress_callback,
                )

                msg = f"Se generaron {len(paths)} reportes PDF."
                if completion_callback:
                    completion_callback(self.df, msg)

            except Exception as e:
                logger.error("PDF generation error: %s", e, exc_info=True)
                if error_callback:
                    error_callback(f"Error generando PDFs: {e}")

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
