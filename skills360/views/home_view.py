"""
home_view.py — Flet Home View for Skills 360.

FilePicker in Flet 0.80+ is a Service, not a visual control:
  - Declared locally, placed in ft.View(services=[...])
  - get_directory_path() is async → button handler must be async def
  - Result comes back as return value, no on_result callback
"""
from __future__ import annotations

import flet as ft


def build_home_view(page: ft.Page, controller) -> ft.View:
    """Build the Home view."""

    # --- State refs ---
    selected_path = ft.Ref[ft.Text]()
    progress_bar = ft.Ref[ft.ProgressBar]()
    status_text = ft.Ref[ft.Text]()
    consolidate_btn = ft.Ref[ft.ElevatedButton]()

    # --- FilePicker (Service — lives in View.services, not controls) ---
    folder_picker = ft.FilePicker()

    async def on_pick_folder(e):
        """Open the directory picker and update UI with the chosen path."""
        path = await folder_picker.get_directory_path(
            dialog_title="Selecciona la carpeta Skills 360 UPA ACADEMIA",
        )
        if path:
            selected_path.current.value = path
            controller.set_root_dir(path)
            consolidate_btn.current.disabled = False
        else:
            selected_path.current.value = "Ninguna carpeta seleccionada"
            consolidate_btn.current.disabled = True
        page.update()

    # --- Consolidation callbacks (called from background thread) ---
    def on_progress(current: int, total: int, message: str):
        progress_bar.current.value = current / max(total, 1)
        status_text.current.value = message
        page.update()

    def on_complete(df, message: str):
        status_text.current.value = f"✅ {message}"
        progress_bar.current.value = 1.0
        consolidate_btn.current.disabled = False
        consolidate_btn.current.text = "Reconsolidar"
        page.snack_bar = ft.SnackBar(
            content=ft.Text(message), bgcolor=ft.Colors.GREEN_700
        )
        page.snack_bar.open = True
        page.update()

    def on_error(error_msg: str):
        status_text.current.value = f"❌ {error_msg}"
        consolidate_btn.current.disabled = False
        page.snack_bar = ft.SnackBar(
            content=ft.Text(error_msg), bgcolor=ft.Colors.RED_700
        )
        page.snack_bar.open = True
        page.update()

    def on_consolidate(e):
        if not controller.root_dir:
            return
        consolidate_btn.current.disabled = True
        progress_bar.current.value = 0
        status_text.current.value = "Iniciando consolidación..."
        page.update()
        controller.run_consolidation(
            progress_callback=on_progress,
            completion_callback=on_complete,
            error_callback=on_error,
        )

    return ft.View(
        route="/",
        # FilePicker registered as a Service — never inside controls
        services=[folder_picker],
        controls=[
            ft.AppBar(
                title=ft.Text("Skills 360", weight=ft.FontWeight.BOLD),
                center_title=True,
                bgcolor=ft.Colors.BLUE_900,
                color=ft.Colors.WHITE,
                actions=[
                    ft.IconButton(
                        icon=ft.Icons.TABLE_CHART,
                        tooltip="Ver Resultados",
                        on_click=lambda _: page.go("/results"),
                        icon_color=ft.Colors.WHITE,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.PICTURE_AS_PDF,
                        tooltip="Generar Reportes",
                        on_click=lambda _: page.go("/reports"),
                        icon_color=ft.Colors.WHITE,
                    ),
                ],
            ),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Container(
                            content=ft.Column(
                                [
                                    ft.Icon(ft.Icons.ASSESSMENT, size=64, color=ft.Colors.BLUE_400),
                                    ft.Text(
                                        "Sistema de Evaluación de Competencias",
                                        size=24,
                                        weight=ft.FontWeight.BOLD,
                                        text_align=ft.TextAlign.CENTER,
                                    ),
                                    ft.Text(
                                        "Universidad Politécnica de Aguascalientes",
                                        size=14,
                                        color=ft.Colors.GREY_500,
                                        text_align=ft.TextAlign.CENTER,
                                    ),
                                ],
                                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                spacing=5,
                            ),
                            padding=ft.padding.only(top=20, bottom=20),
                        ),
                        ft.Card(
                            content=ft.Container(
                                content=ft.Column(
                                    [
                                        ft.Text(
                                            "1. Selecciona la carpeta de datos",
                                            size=16,
                                            weight=ft.FontWeight.W_600,
                                        ),
                                        ft.Row(
                                            [
                                                ft.ElevatedButton(
                                                    "Seleccionar carpeta",
                                                    icon=ft.Icons.FOLDER_OPEN,
                                                    on_click=on_pick_folder,
                                                    style=ft.ButtonStyle(
                                                        bgcolor=ft.Colors.BLUE_700,
                                                        color=ft.Colors.WHITE,
                                                    ),
                                                ),
                                                ft.Text(
                                                    "Ninguna carpeta seleccionada",
                                                    ref=selected_path,
                                                    size=12,
                                                    color=ft.Colors.GREY_500,
                                                    expand=True,
                                                    overflow=ft.TextOverflow.ELLIPSIS,
                                                ),
                                            ],
                                            alignment=ft.MainAxisAlignment.START,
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
                                        ft.Text(
                                            "2. Consolidar datos",
                                            size=16,
                                            weight=ft.FontWeight.W_600,
                                        ),
                                        ft.ElevatedButton(
                                            "Consolidar",
                                            ref=consolidate_btn,
                                            icon=ft.Icons.PLAY_ARROW,
                                            on_click=on_consolidate,
                                            disabled=True,
                                            style=ft.ButtonStyle(
                                                bgcolor=ft.Colors.GREEN_700,
                                                color=ft.Colors.WHITE,
                                            ),
                                            width=200,
                                        ),
                                        ft.ProgressBar(
                                            ref=progress_bar,
                                            value=0,
                                            bar_height=6,
                                            color=ft.Colors.BLUE_400,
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
                                ),
                                padding=20,
                            ),
                            elevation=2,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=15,
                    scroll=ft.ScrollMode.AUTO,
                ),
                padding=ft.padding.symmetric(horizontal=30, vertical=10),
                expand=True,
            ),
        ],
    )
