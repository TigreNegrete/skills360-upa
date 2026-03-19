"""
main.py -- Skills 360 application entry point.

Launches the Flet desktop app with routing between Home, Results, and Reports.
"""
from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

import flet as ft

# Add project root to path for absolute imports
sys.path.insert(0, str(Path(__file__).parent))

from controllers.app_controller import AppController
from views.home_view import build_home_view
from views.results_view import build_results_view
from views.report_view import build_report_view

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("skills360")


def main(page: ft.Page):
    """Flet application entry point."""
    page.title = "Skills 360 - UPA"
    page.window.width = 1000
    page.window.height = 700
    page.window.min_width = 800
    page.window.min_height = 600
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.BLUE)

    controller = AppController()

    def _build_views_for_route(route: str):
        page.views.clear()

        try:
            page.views.append(build_home_view(page, controller))

            if route == "/results":
                page.views.append(build_results_view(page, controller))
            elif route == "/reports":
                page.views.append(build_report_view(page, controller))

        except Exception as e:
            logger.error("Error building views: %s", e, exc_info=True)
            page.views.clear()
            page.views.append(
                ft.View(
                    route="/",
                    controls=[
                        ft.AppBar(title=ft.Text("Skills 360 - Error")),
                        ft.Container(
                            content=ft.Column([
                                ft.Icon(ft.Icons.ERROR, size=48, color=ft.Colors.RED),
                                ft.Text(
                                    f"Error al construir la interfaz:\n{e}",
                                    size=14,
                                    color=ft.Colors.RED,
                                    selectable=True,
                                ),
                                ft.Text(
                                    traceback.format_exc(),
                                    size=10,
                                    color=ft.Colors.GREY_600,
                                    selectable=True,
                                ),
                            ]),
                            padding=30,
                        ),
                    ],
                )
            )

        page.update()

    def route_change(e: ft.RouteChangeEvent):
        _build_views_for_route(page.route)

    def view_pop(e: ft.ViewPopEvent):
        page.views.pop()
        if page.views:
            page.go(page.views[-1].route)
        else:
            page.go("/")

    page.on_route_change = route_change
    page.on_view_pop = view_pop
    _build_views_for_route("/")


if __name__ == "__main__":
    ft.run(main)
