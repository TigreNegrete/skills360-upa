"""
results_view.py — Flet Results View for Skills 360.

Displays the wide-format consolidated DataFrame (one row per student)
in a scrollable DataTable with filter dropdowns, CSV export, group
statistics, and a student analytics dialog with per-skill bar charts.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import flet as ft

from config import SK_CODES


def build_results_view(page: ft.Page, controller) -> ft.View:
    """Build the Results view."""

    # --- Refs ---
    group_filter = ft.Ref[ft.Dropdown]()
    level_filter = ft.Ref[ft.Dropdown]()
    data_table = ft.Ref[ft.DataTable]()
    record_count_text = ft.Ref[ft.Text]()
    group_stats_text = ft.Ref[ft.Text]()

    # Helper: skill columns that are actually present in the DataFrame
    def _sk_cols_present(df) -> list[str]:
        if df is None or df.empty:
            return []
        return [sk for sk in SK_CODES if sk in df.columns]

    # ------------------------------------------------------------------ #
    # Filtering helpers
    # ------------------------------------------------------------------ #
    def _get_filtered_df():
        df = controller.df
        if df is None or df.empty:
            return df
        filtered = df.copy()

        gv = group_filter.current.value if group_filter.current else None
        if gv and gv != "Todos":
            filtered = filtered[filtered["group"] == gv]

        lv = level_filter.current.value if level_filter.current else None
        if lv and lv != "Todos":
            # Keep rows where at least one skill's level matches
            level_cols = [
                f"{sk}_level" for sk in SK_CODES
                if f"{sk}_level" in filtered.columns
            ]
            if level_cols:
                mask = filtered[level_cols].eq(lv).any(axis=1)
                filtered = filtered[mask]

        return filtered

    def _build_table_rows(df) -> list[ft.DataRow]:
        if df is None or df.empty:
            return []
        sk_cols = _sk_cols_present(df)
        rows = []
        for _, row in df.head(200).iterrows():
            cells = [
                ft.DataCell(ft.Text(
                    str(row.get("display_name", ""))[:30], size=11,
                )),
                ft.DataCell(ft.Text(str(row.get("group", "")), size=11)),
            ]
            for sk in sk_cols:
                score = row.get(sk)
                level = row.get(f"{sk}_level", "")
                color = _level_to_color(str(level)) if isinstance(level, str) else ft.Colors.GREY_600
                if score is None or (isinstance(score, float) and pd.isna(score)):
                    score_text = "-"
                else:
                    score_text = f"{score:.0f}"
                cells.append(ft.DataCell(ft.Text(
                    score_text, size=10, color=color, weight=ft.FontWeight.BOLD,
                )))
            rows.append(ft.DataRow(cells=cells))
        return rows

    def _compute_group_stats() -> str:
        filtered = _get_filtered_df()
        if filtered is None or filtered.empty:
            return ""
        sk_cols = _sk_cols_present(filtered)
        if not sk_cols:
            return ""
        # Overall average across all skill score columns
        all_scores = pd.to_numeric(
            filtered[sk_cols].stack(), errors="coerce"
        ).dropna()
        avg = float(all_scores.mean()) if not all_scores.empty else 0.0
        # Most frequent level across all skill-level columns
        level_cols = [
            f"{sk}_level" for sk in SK_CODES if f"{sk}_level" in filtered.columns
        ]
        if level_cols:
            all_levels = pd.concat(
                [filtered[c] for c in level_cols], ignore_index=True
            ).dropna()
            mode_level = all_levels.mode().iloc[0] if not all_levels.empty else "N/A"
        else:
            mode_level = "N/A"
        return f"Promedio General: {avg:.1f}  |  Nivel mas frecuente: {mode_level}"

    def on_filter_change(e):
        filtered = _get_filtered_df()
        df_for_cols = controller.df
        data_table.current.rows = _build_table_rows(filtered)
        count = len(filtered) if filtered is not None and not filtered.empty else 0
        record_count_text.current.value = (
            f"Mostrando {min(count, 200)} de {count} alumnos"
        )
        group_stats_text.current.value = _compute_group_stats()
        page.update()

    def on_export_csv(e):
        output_dir = (
            controller.root_dir / "skills360_output"
            if controller.root_dir
            else Path("skills360_output")
        )
        csv_path = controller.export_csv(output_dir)
        page.snack_bar = ft.SnackBar(
            content=ft.Text(
                f"CSV exportado: {csv_path}" if csv_path else "No hay datos para exportar"
            ),
            bgcolor=ft.Colors.GREEN_700 if csv_path else ft.Colors.ORANGE_700,
        )
        page.snack_bar.open = True
        page.update()

    # ------------------------------------------------------------------ #
    # Analytics dialog
    # ------------------------------------------------------------------ #
    def show_student_chart(e):
        filtered = _get_filtered_df()
        if filtered is None or filtered.empty:
            page.snack_bar = ft.SnackBar(
                content=ft.Text("No hay datos para graficar"),
                bgcolor=ft.Colors.ORANGE_700,
            )
            page.snack_bar.open = True
            page.update()
            return

        students = sorted(filtered["display_name"].dropna().unique().tolist())
        if not students:
            return

        sk_cols = _sk_cols_present(filtered)
        max_vals = [filtered[sk].max() for sk in sk_cols if sk in filtered.columns]
        max_score = max(max((v for v in max_vals if not pd.isna(v)), default=1), 1)
        chart_area = ft.Ref[ft.Column]()

        def _build_bars(student_name: str) -> list[ft.Control]:
            s_rows = filtered[filtered["display_name"] == student_name]
            if s_rows.empty:
                return []
            s_row = s_rows.iloc[0]
            group_val = s_row.get("group", None)
            group_df = (
                filtered[filtered["group"] == group_val]
                if group_val
                else filtered
            )
            rows = []
            bar_max = 170  # px
            for sk in SK_CODES:
                if sk not in filtered.columns:
                    continue
                raw = s_row.get(sk)
                s_score = float(raw) if (raw is not None and not pd.isna(raw)) else 0.0
                g_raw = group_df[sk].mean() if sk in group_df.columns else 0
                g_avg = float(g_raw) if not pd.isna(g_raw) else 0.0
                level = s_row.get(f"{sk}_level", "")
                color = _level_to_color(str(level)) if isinstance(level, str) else ft.Colors.GREY_600
                s_w = max(2, int(s_score / max_score * bar_max))
                g_w = max(2, int(g_avg / max_score * bar_max))
                rows.append(ft.Row([
                    ft.Text(sk, size=10, width=38, weight=ft.FontWeight.BOLD),
                    ft.Column([
                        ft.Row([
                            ft.Container(width=s_w, height=10, bgcolor=color, border_radius=2),
                            ft.Text(f"{s_score:.0f}", size=9, color=color),
                        ], spacing=3),
                        ft.Row([
                            ft.Container(width=g_w, height=6, bgcolor=ft.Colors.GREY_400, border_radius=2),
                            ft.Text(f"avg {g_avg:.0f}", size=8, color=ft.Colors.GREY_500),
                        ], spacing=3),
                    ], spacing=2, expand=True),
                ], spacing=6))
            return rows

        def on_student_select(ev):
            chart_area.current.controls = _build_bars(ev.control.value)
            page.update()

        dialog = ft.AlertDialog(
            title=ft.Text(
                "Alumno vs Promedio de Grupo",
                size=13,
                weight=ft.FontWeight.BOLD,
            ),
            content=ft.Container(
                width=460,
                content=ft.Column(
                    [
                        ft.Dropdown(
                            options=[ft.dropdown.Option(s) for s in students],
                            value=students[0],
                            on_select=on_student_select,
                            label="Seleccionar alumno",
                            width=420,
                        ),
                        ft.Divider(height=6),
                        ft.Row([
                            ft.Container(width=12, height=12, bgcolor=ft.Colors.BLUE_400, border_radius=2),
                            ft.Text("Alumno", size=9),
                            ft.Container(width=12, height=8, bgcolor=ft.Colors.GREY_400, border_radius=2),
                            ft.Text("Promedio grupo", size=9),
                        ], spacing=5),
                        ft.Column(
                            ref=chart_area,
                            controls=_build_bars(students[0]),
                            spacing=5,
                            scroll=ft.ScrollMode.AUTO,
                            height=320,
                        ),
                    ],
                    spacing=8,
                    tight=True,
                ),
            ),
            actions=[
                ft.TextButton("Cerrar", on_click=lambda _: page.pop_dialog()),
            ],
        )
        page.show_dialog(dialog)

    # ------------------------------------------------------------------ #
    # Build filter options from wide-format DataFrame
    # ------------------------------------------------------------------ #
    df = controller.df
    groups = (
        ["Todos"] + sorted(df["group"].dropna().unique().tolist())
        if df is not None and not df.empty and "group" in df.columns else ["Todos"]
    )

    # Collect all distinct level values across all SK_level columns
    all_levels: list[str] = []
    if df is not None and not df.empty:
        level_cols = [f"{sk}_level" for sk in SK_CODES if f"{sk}_level" in df.columns]
        if level_cols:
            merged = pd.concat([df[c] for c in level_cols], ignore_index=True).dropna()
            all_levels = sorted(merged.unique().tolist())
    levels = ["Todos"] + all_levels

    # DataTable columns: Nombre + Grupo + one column per skill present
    sk_present = _sk_cols_present(df)
    table_columns = [
        ft.DataColumn(ft.Text("Nombre", size=12, weight=ft.FontWeight.BOLD)),
        ft.DataColumn(ft.Text("Grupo", size=12, weight=ft.FontWeight.BOLD)),
    ] + [
        ft.DataColumn(ft.Text(sk, size=11, weight=ft.FontWeight.BOLD), numeric=True)
        for sk in sk_present
    ]

    initial_rows = _build_table_rows(df)
    initial_count = len(df) if df is not None and not df.empty else 0
    initial_stats = _compute_group_stats()

    # ------------------------------------------------------------------ #
    # Dropdowns — on_select assigned after construction (Flet 0.82)
    # ------------------------------------------------------------------ #
    dd_group = ft.Dropdown(
        ref=group_filter,
        label="Grupo",
        options=[ft.dropdown.Option(g) for g in groups],
        value="Todos",
        width=150,
        text_size=12,
    )
    dd_group.on_select = on_filter_change

    dd_level = ft.Dropdown(
        ref=level_filter,
        label="Nivel",
        options=[ft.dropdown.Option(lv) for lv in levels],
        value="Todos",
        width=180,
        text_size=12,
    )
    dd_level.on_select = on_filter_change

    return ft.View(
        route="/results",
        controls=[
            ft.AppBar(
                leading=ft.IconButton(
                    icon=ft.Icons.ARROW_BACK,
                    on_click=lambda _: page.go("/"),
                    icon_color=ft.Colors.WHITE,
                ),
                title=ft.Text("Resultados", weight=ft.FontWeight.BOLD),
                center_title=True,
                bgcolor=ft.Colors.BLUE_900,
                color=ft.Colors.WHITE,
            ),
            ft.Container(
                content=ft.Column(
                    [
                        # --- Filters + actions ---
                        ft.Card(
                            content=ft.Container(
                                content=ft.Row(
                                    [
                                        dd_group,
                                        dd_level,
                                        ft.ElevatedButton(
                                            "Exportar CSV",
                                            icon=ft.Icons.DOWNLOAD,
                                            on_click=on_export_csv,
                                            style=ft.ButtonStyle(
                                                bgcolor=ft.Colors.TEAL_700,
                                                color=ft.Colors.WHITE,
                                            ),
                                        ),
                                        ft.ElevatedButton(
                                            "Ver Grafica",
                                            icon=ft.Icons.BAR_CHART,
                                            on_click=show_student_chart,
                                            style=ft.ButtonStyle(
                                                bgcolor=ft.Colors.INDIGO_600,
                                                color=ft.Colors.WHITE,
                                            ),
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.START,
                                    spacing=10,
                                    wrap=True,
                                ),
                                padding=15,
                            ),
                            elevation=2,
                        ),

                        # --- Group stats ---
                        ft.Text(
                            initial_stats,
                            ref=group_stats_text,
                            size=12,
                            color=ft.Colors.BLUE_GREY_600,
                            italic=True,
                        ),

                        # --- Record count ---
                        ft.Text(
                            f"Mostrando {min(initial_count, 200)} de {initial_count} alumnos",
                            ref=record_count_text,
                            size=12,
                            color=ft.Colors.GREY_500,
                        ),

                        # --- Data table ---
                        ft.Container(
                            content=ft.DataTable(
                                ref=data_table,
                                columns=table_columns,
                                rows=initial_rows,
                                border=ft.border.all(1, ft.Colors.GREY_300),
                                heading_row_color=ft.Colors.BLUE_GREY_50,
                                heading_row_height=40,
                                data_row_min_height=35,
                                data_row_max_height=45,
                                column_spacing=12,
                                horizontal_margin=10,
                            ),
                            expand=True,
                        ),
                    ],
                    spacing=10,
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                ),
                padding=ft.padding.symmetric(horizontal=20, vertical=10),
                expand=True,
            ),
        ],
    )


def _level_to_color(level: str) -> str:
    mapping = {
        "Nivel Bajo": ft.Colors.RED_600,
        "Medio-Bajo": ft.Colors.ORANGE_600,
        "Nivel Medio": ft.Colors.AMBER_700,
        "Nivel Medio Alto": ft.Colors.GREEN_600,
        "Nivel Alto": ft.Colors.BLUE_600,
    }
    return mapping.get(level, ft.Colors.GREY_600)
