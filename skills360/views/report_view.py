"""
report_view.py — Flet Report View for Skills 360.

FilePicker in Flet 0.80+ is a Service:
  - Declared locally, placed in ft.View(services=[...])
  - get_directory_path() is async → button handler must be async def
"""
from __future__ import annotations

from pathlib import Path

import flet as ft


def build_report_view(page: ft.Page, controller) -> ft.View:
    """Build the Report view with PDF generation controls."""

    progress_bar = ft.Ref[ft.ProgressBar]()
    status_text = ft.Ref[ft.Text]()
    generate_btn = ft.Ref[ft.ElevatedButton]()
    output_path_text = ft.Ref[ft.Text]()

    # --- FilePicker (Service — lives in View.services, not controls) ---
    output_folder_picker = ft.FilePicker()

    async def on_pick_output_folder(e):
        """Open the directory picker and update UI with the chosen path."""
        path = await output_folder_picker.get_directory_path(
            dialog_title="Carpeta de salida para PDFs",
        )
        if path:
            output_path_text.current.value = path
        page.update()

    def on_progress(current: int, total: int, message: str):
        progress_bar.current.value = current / max(total, 1)
        status_text.current.value = message
        page.update()

    def on_complete(df, message: str):
        status_text.current.value = f"✅ {message}"
        progress_bar.current.value = 1.0
        generate_btn.current.disabled = False
        page.snack_bar = ft.SnackBar(
            content=ft.Text(message), bgcolor=ft.Colors.GREEN_700
        )
        page.snack_bar.open = True
        page.update()

    def on_error(error_msg: str):
        status_text.current.value = f"❌ {error_msg}"
        generate_btn.current.disabled = False
        page.update()

    def on_generate(e):
        output_dir_str = output_path_text.current.value
        if not output_dir_str or output_dir_str == "Selecciona carpeta de salida":
            if controller.root_dir:
                output_dir = controller.root_dir / "skills360_output"
            else:
                page.snack_bar = ft.SnackBar(
                    content=ft.Text("Primero selecciona una carpeta de salida"),
                    bgcolor=ft.Colors.ORANGE_700,
                )
                page.snack_bar.open = True
                page.update()
                return
        else:
            output_dir = Path(output_dir_str)

        generate_btn.current.disabled = True
        progress_bar.current.value = 0
        status_text.current.value = "Generando reportes PDF..."
        page.update()

        controller.generate_pdfs(
            output_dir=output_dir,
            progress_callback=on_progress,
            completion_callback=on_complete,
            error_callback=on_error,
        )

    has_data = controller.df is not None and not controller.df.empty
    record_info = (
        f"{len(controller.df)} alumnos con datos consolidados"
        if has_data else ""
    )

    return ft.View(
        route="/reports",
        # FilePicker registered as a Service — never inside controls
        services=[output_folder_picker],
        controls=[
            ft.AppBar(
                leading=ft.IconButton(
                    icon=ft.Icons.ARROW_BACK,
                    on_click=lambda _: page.go("/"),
                    icon_color=ft.Colors.WHITE,
                ),
                title=ft.Text("Generar Reportes PDF", weight=ft.FontWeight.BOLD),
                center_title=True,
                bgcolor=ft.Colors.BLUE_900,
                color=ft.Colors.WHITE,
            ),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Card(
                            content=ft.Container(
                                content=ft.Row(
                                    [
                                        ft.Icon(ft.Icons.INFO_OUTLINE, color=ft.Colors.BLUE_400),
                                        ft.Text(
                                            record_info if has_data
                                            else "⚠️ No hay datos consolidados. Vuelve al inicio y ejecuta la consolidación.",
                                            size=14,
                                            color=ft.Colors.BLUE_800 if has_data else ft.Colors.ORANGE_800,
                                        ),
                                    ],
                                    spacing=10,
                                ),
                                padding=15,
                            ),
                            elevation=1,
                        ),
                        ft.Card(
                            content=ft.Container(
                                content=ft.Column(
                                    [
                                        ft.Text(
                                            "Carpeta de salida",
                                            size=16,
                                            weight=ft.FontWeight.W_600,
                                        ),
                                        ft.Row(
                                            [
                                                ft.ElevatedButton(
                                                    "Seleccionar carpeta",
                                                    icon=ft.Icons.FOLDER_OPEN,
                                                    on_click=on_pick_output_folder,
                                                ),
                                                ft.Text(
                                                    "Selecciona carpeta de salida",
                                                    ref=output_path_text,
                                                    size=12,
                                                    color=ft.Colors.GREY_500,
                                                    expand=True,
                                                    overflow=ft.TextOverflow.ELLIPSIS,
                                                ),
                                            ],
                                            spacing=15,
                                        ),
                                    ],
                                    spacing=10,
                                ),
                                padding=20,
                            ),
                            elevation=2,
                        ),
                        ft.Card(
                            content=ft.Container(
                                content=ft.Column(
                                    [
                                        ft.ElevatedButton(
                                            "Generar todos los PDFs",
                                            ref=generate_btn,
                                            icon=ft.Icons.PICTURE_AS_PDF,
                                            on_click=on_generate,
                                            disabled=not has_data,
                                            style=ft.ButtonStyle(
                                                bgcolor=ft.Colors.RED_700,
                                                color=ft.Colors.WHITE,
                                            ),
                                            width=250,
                                        ),
                                        ft.ProgressBar(
                                            ref=progress_bar,
                                            value=0,
                                            bar_height=6,
                                            color=ft.Colors.RED_400,
                                            bgcolor=ft.Colors.GREY_300,
                                        ),
                                        ft.Text(
                                            "",
                                            ref=status_text,
                                            size=12,
                                            color=ft.Colors.GREY_600,
                                            italic=True,
                                        ),
                                    ],
                                    spacing=10,
                                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                padding=20,
                            ),
                            elevation=2,
                        ),
                    ],
                    spacing=15,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    scroll=ft.ScrollMode.AUTO,
                ),
                padding=ft.padding.symmetric(horizontal=30, vertical=10),
                expand=True,
            ),
        ],
    )
