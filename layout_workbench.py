import html
import json
import math
import re
import shutil
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent
CANVAS_WIDTH = 1366
CANVAS_HEIGHT = 768
BACKGROUND_NAME = "FundoExecutivo.svg"
THEME_NAME = "TemaFabrica.json"


def default_pbip_path() -> Path:
    candidates = [PROJECT_ROOT / "Dash_Import.pbip"]
    candidates.extend(
        parent / "dash_imp" / "Dash_Import.pbip"
        for parent in PROJECT_ROOT.parents
    )
    return next((path for path in candidates if path.is_file()), candidates[0])


PALETTES: dict[str, dict[str, Any]] = {
    "cyberpunk_neon": {
        "label": "Cyberpunk Neon",
        "accent": "#00F5FF",
        "colors": ["#00F5FF", "#FF2BD6", "#A855F7", "#39FF14", "#FFE600", "#FF6B00"],
        "background": "#090B14",
        "surface": "#151A2D",
        "foreground": "#F4F7FF",
        "muted": "#69718C",
        "header": "#090B14",
        "secondary": "#1C1033",
    },
    "azul_executivo": {
        "label": "Azul executivo",
        "accent": "#2563EB",
        "colors": ["#2563EB", "#0EA5E9", "#10B981", "#F59E0B", "#6366F1", "#64748B"],
        "background": "#E9EEF5",
        "surface": "#FFFFFF",
        "foreground": "#0F172A",
        "muted": "#64748B",
        "header": "#0B1120",
        "secondary": "#1E293B",
    },
    "verde_industrial": {
        "label": "Verde industrial",
        "accent": "#16805D",
        "colors": ["#16805D", "#2BAA83", "#A3C644", "#E6A23C", "#4682B4", "#64748B"],
        "background": "#EAF1EE",
        "surface": "#FFFFFF",
        "foreground": "#18352B",
        "muted": "#587166",
        "header": "#102D25",
        "secondary": "#20493B",
    },
    "ambar_logistico": {
        "label": "Âmbar logístico",
        "accent": "#C66A16",
        "colors": ["#C66A16", "#E79A32", "#315B78", "#458B85", "#A84444", "#64748B"],
        "background": "#F4EFE7",
        "surface": "#FFFFFF",
        "foreground": "#322719",
        "muted": "#786A56",
        "header": "#302516",
        "secondary": "#59432A",
    },
    "grafite_escuro": {
        "label": "Grafite",
        "accent": "#38BDF8",
        "colors": ["#38BDF8", "#34D399", "#FBBF24", "#A78BFA", "#FB7185", "#94A3B8"],
        "background": "#18212B",
        "surface": "#263442",
        "foreground": "#F1F5F9",
        "muted": "#B6C2D0",
        "header": "#101820",
        "secondary": "#202D39",
    },
}

LAYOUTS = {
    "executivo": "Executivo equilibrado",
    "compacto": "Compacto (3 colunas)",
    "duas_colunas": "Duas colunas",
}

PATTERNS = {
    "faixa_executiva": "Faixa executiva",
    "limpo": "Limpo",
    "grade_sutil": "Grade sutil",
    "neon_grid": "Grade neon",
    "holografico": "Holográfico",
}


def validate_title(title: str) -> str:
    value = title.strip()
    if not value or len(value) > 80:
        raise ValueError("O título deve ter entre 1 e 80 caracteres.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value):
        raise ValueError("O título contém caracteres de controle inválidos.")
    return value


def resolve_pbip_report(pbip_path: str | Path) -> Path:
    project_path = Path(pbip_path).expanduser().resolve()
    if project_path.suffix.casefold() != ".pbip" or not project_path.is_file():
        raise ValueError(f"Selecione um arquivo .pbip existente: {project_path}")
    try:
        project = json.loads(project_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ValueError(f"O arquivo PBIP não contém JSON válido: {error}") from error

    if not isinstance(project, dict):
        raise ValueError("O arquivo PBIP deve conter um objeto JSON.")
    artifacts = project.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise ValueError("O PBIP não contém uma lista válida de artefatos.")
    report_paths = [
        item.get("report", {}).get("path")
        for item in artifacts
        if isinstance(item, dict) and isinstance(item.get("report"), dict)
    ]
    report_paths = [value for value in report_paths if isinstance(value, str) and value]
    if len(report_paths) != 1:
        raise ValueError("O PBIP deve referenciar exatamente um relatório.")

    report_dir = (project_path.parent / report_paths[0]).resolve()
    if not (report_dir / "definition" / "pages").is_dir():
        raise FileNotFoundError(f"Não encontrei as páginas PBIR em: {report_dir}")
    return report_dir


def choose_pbip_file() -> str | None:
    import tkinter as tk
    from tkinter import filedialog

    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            selected = filedialog.askopenfilename(
                title="Abrir projeto Power BI",
                filetypes=(("Power BI Project", "*.pbip"),),
            )
        finally:
            root.destroy()
    except tk.TclError as error:
        raise RuntimeError("Não foi possível abrir o seletor de arquivos local.") from error
    return selected or None


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ValueError(f"JSON inválido em {path}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"Esperava um objeto JSON em {path}.")
    return data


def _visual_kind(folder_name: str, visual_type: str) -> str:
    name = folder_name.casefold()
    kind = visual_type.casefold()
    if "slicer" in name or "slicer" in kind:
        return "filter"
    if "card" in name or "card" in kind:
        return "card"
    return "chart"


def _visual_label(visual: dict[str, Any], fallback: str) -> str:
    labels: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            label = value.get("nativeQueryRef") or value.get("queryRef")
            if isinstance(label, str) and label and label not in labels:
                labels.append(label.removeprefix("Soma de "))
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(visual.get("query", {}))
    if labels:
        summary = " · ".join(labels[:2])
        if len(labels) > 2:
            summary += f" +{len(labels) - 2}"
        return summary
    return str(visual.get("visualType") or fallback)


def _load_pages(report_dir: Path) -> list[dict[str, Any]]:
    pages_root = report_dir / "definition" / "pages"
    if not pages_root.is_dir():
        raise FileNotFoundError(f"Não encontrei as páginas PBIR em: {pages_root}")

    pages: list[dict[str, Any]] = []
    for page_folder in sorted(path for path in pages_root.iterdir() if path.is_dir()):
        page_file = page_folder / "page.json"
        if not page_file.is_file():
            continue
        page = _read_json(page_file)
        try:
            width = int(page.get("width", CANVAS_WIDTH))
            height = int(page.get("height", CANVAS_HEIGHT))
        except (TypeError, ValueError) as error:
            raise ValueError(f"Dimensões inválidas em {page_file}.") from error
        if width <= 0 or height <= 0:
            raise ValueError(f"As dimensões da página devem ser positivas: {page_file}")

        visuals: list[dict[str, Any]] = []
        visuals_dir = page_folder / "visuals"
        if visuals_dir.is_dir():
            for visual_folder in sorted(path for path in visuals_dir.iterdir() if path.is_dir()):
                visual_file = visual_folder / "visual.json"
                if not visual_file.is_file():
                    continue
                visual = _read_json(visual_file)
                visual_object = visual.get("visual", {})
                position = visual.get("position", {})
                if not isinstance(visual_object, dict) or not isinstance(position, dict):
                    raise ValueError(f"Visual PBIR inválido em {visual_file}.")
                visual_type = str(visual_object.get("visualType", "Visual"))
                visuals.append(
                    {
                        "path": visual_file,
                        "folder": visual_folder.name,
                        "type": visual_type,
                        "label": _visual_label(visual_object, visual_type),
                        "kind": _visual_kind(visual_folder.name, visual_type),
                        "position": position,
                    }
                )

        pages.append(
            {
                "path": page_file,
                "folder": page_folder,
                "name": str(page.get("displayName", page_folder.name)),
                "width": width,
                "height": height,
                "visuals": visuals,
            }
        )
    if not pages:
        raise ValueError(f"Não encontrei páginas com page.json em: {pages_root}")
    return pages


def project_summary(report_dir: Path) -> list[dict[str, Any]]:
    pages = _load_pages(report_dir)
    return [
        {
            "name": page["name"],
            "id": page["folder"].name,
            "visual_count": len(page["visuals"]),
            "visual_types": sorted(
                {
                    visual["type"]
                    for visual in page["visuals"]
                    if visual["type"]
                }
            ),
            "visuals": [
                {
                    "id": visual["folder"],
                    "label": visual["label"],
                    "category": visual["kind"],
                    "type": visual["type"],
                    "position": {
                        key: visual["position"].get(key)
                        for key in ("x", "y", "width", "height")
                    },
                }
                for visual in page["visuals"]
            ],
            "width": page["width"],
            "height": page["height"],
        }
        for page in pages
    ]


def _target_positions(
    page: dict[str, Any],
    layout: str,
    pattern: str,
    margin: int,
    gap: int,
) -> dict[Path, dict[str, int]]:
    if layout not in LAYOUTS:
        raise ValueError(f"Layout não reconhecido: {layout}")
    if pattern not in PATTERNS:
        raise ValueError(f"Padrão não reconhecido: {pattern}")

    width = page["width"]
    height = page["height"]
    if margin < 0 or gap < 0 or margin * 2 >= min(width, height):
        raise ValueError("Margens e espaçamentos não cabem nas dimensões desta página.")
    visuals = page["visuals"]
    filters = [item for item in visuals if item["kind"] == "filter"]
    cards = [item for item in visuals if item["kind"] == "card"]
    charts = [item for item in visuals if item["kind"] == "chart"]
    positions: dict[Path, dict[str, int]] = {}

    header_height = (
        min(137, round(height * 0.19))
        if pattern == "faixa_executiva"
        else min(116, round(height * 0.19))
    )
    usable_width = max(width - 2 * margin, 1)

    if filters:
        filter_gap = min(
            gap,
            12,
            max((usable_width - 1) // max(len(filters) - 1, 1), 0),
        )
        filter_width = min(
            240,
            max((usable_width - filter_gap * (len(filters) - 1)) // len(filters), 1),
        )
        total_width = filter_width * len(filters) + filter_gap * (len(filters) - 1)
        start_x = max((width - total_width) // 2, margin)
        filter_y = 63 if pattern == "faixa_executiva" else round(height * 0.08)
        filter_height = 64 if pattern == "faixa_executiva" else 42
        for index, visual in enumerate(filters):
            positions[visual["path"]] = {
                "x": start_x + index * (filter_width + filter_gap),
                "y": filter_y,
                "width": filter_width,
                "height": filter_height,
            }

    filter_bottom = (
        max(item["y"] + item["height"] for item in positions.values()) + gap
        if filters
        else 0
    )
    cursor_y = max(header_height + 14, filter_bottom)
    if cards:
        card_height = 88 if layout == "executivo" else 72
        weights = []
        for visual in cards:
            content = _read_json(visual["path"])
            projections = (
                content.get("visual", {})
                .get("query", {})
                .get("queryState", {})
                .get("Values", {})
                .get("projections", [])
            )
            weights.append(max(len(projections), 1))
        total_weight = sum(weights)
        available_width = max(usable_width - gap * (len(cards) - 1), len(cards))
        cursor_x = margin
        used_width = 0
        for index, (visual, weight) in enumerate(zip(cards, weights)):
            card_width = (
                available_width - used_width
                if index == len(cards) - 1
                else max(round(available_width * weight / total_weight), 1)
            )
            positions[visual["path"]] = {
                "x": cursor_x,
                "y": cursor_y,
                "width": card_width,
                "height": card_height,
            }
            used_width += card_width
            cursor_x += card_width + gap
        cursor_y += card_height + gap

    chart_height = max(height - cursor_y - margin, 1)
    if charts:
        if layout == "compacto":
            column_count = min(3, len(charts))
        elif layout == "duas_colunas":
            column_count = min(2, len(charts))
        else:
            column_count = math.ceil(len(charts) / 2)
        row_count = math.ceil(len(charts) / column_count)
        row_height = max((chart_height - gap * (row_count - 1)) // row_count, 1)
        for index, visual in enumerate(charts):
            row, column = divmod(index, column_count)
            items_in_row = min(column_count, len(charts) - row * column_count)
            chart_width = max(
                (usable_width - gap * (items_in_row - 1)) // items_in_row,
                1,
            )
            positions[visual["path"]] = {
                "x": margin + column * (chart_width + gap),
                "y": cursor_y + row * (row_height + gap),
                "width": chart_width,
                "height": row_height,
            }

    return positions


def calculate_page_layout(
    report_dir: Path,
    page_id: str,
    layout: str,
    pattern: str,
    margin: int,
    gap: int,
) -> dict[str, dict[str, int]]:
    pages = _load_pages(report_dir)
    page = next((item for item in pages if item["folder"].name == page_id), None)
    if page is None:
        raise ValueError(f"Página não encontrada no relatório: {page_id}")
    target_positions = _target_positions(page, layout, pattern, margin, gap)
    return {
        visual["folder"]: target_positions.get(
            visual["path"],
            {
                key: int(visual["position"].get(key, 0))
                for key in ("x", "y", "width", "height")
            },
        )
        for visual in page["visuals"]
    }


ALIGNMENT_OPERATIONS = (
    "left",
    "center_h",
    "right",
    "top",
    "center_v",
    "bottom",
)


def align_visual_positions(
    positions: dict[str, dict[str, int | float]],
    selected_ids: list[str],
    operation: str,
    page_width: int,
    page_height: int,
) -> dict[str, dict[str, int | float]]:
    if operation not in ALIGNMENT_OPERATIONS:
        raise ValueError(f"Alinhamento não reconhecido: {operation}")
    selected = [visual_id for visual_id in selected_ids if visual_id in positions]
    if len(selected) < 2:
        raise ValueError("Selecione pelo menos dois objetos para alinhar.")

    aligned = {visual_id: dict(position) for visual_id, position in positions.items()}
    selected_positions = [aligned[visual_id] for visual_id in selected]
    if operation == "left":
        target = min(position["x"] for position in selected_positions)
        for visual_id in selected:
            aligned[visual_id]["x"] = target
    elif operation == "center_h":
        target = round(
            sum(position["x"] + position["width"] / 2 for position in selected_positions)
            / len(selected_positions)
        )
        for visual_id in selected:
            position = aligned[visual_id]
            position["x"] = round(target - position["width"] / 2)
    elif operation == "right":
        target = max(position["x"] + position["width"] for position in selected_positions)
        for visual_id in selected:
            aligned[visual_id]["x"] = round(target - aligned[visual_id]["width"])
    elif operation == "top":
        target = min(position["y"] for position in selected_positions)
        for visual_id in selected:
            aligned[visual_id]["y"] = target
    elif operation == "center_v":
        target = round(
            sum(position["y"] + position["height"] / 2 for position in selected_positions)
            / len(selected_positions)
        )
        for visual_id in selected:
            position = aligned[visual_id]
            position["y"] = round(target - position["height"] / 2)
    elif operation == "bottom":
        target = max(position["y"] + position["height"] for position in selected_positions)
        for visual_id in selected:
            aligned[visual_id]["y"] = round(target - aligned[visual_id]["height"])

    for visual_id in selected:
        position = aligned[visual_id]
        position["x"] = max(0, min(round(position["x"]), page_width - position["width"]))
        position["y"] = max(0, min(round(position["y"]), page_height - position["height"]))
    return aligned


def distribute_visual_positions(
    positions: dict[str, dict[str, int | float]],
    selected_ids: list[str],
    axis: str,
) -> dict[str, dict[str, int | float]]:
    if axis not in ("horizontal", "vertical"):
        raise ValueError(f"Eixo de distribuição não reconhecido: {axis}")
    selected = [visual_id for visual_id in selected_ids if visual_id in positions]
    if len(selected) < 3:
        raise ValueError("Selecione pelo menos três objetos para distribuir.")

    distributed = {visual_id: dict(position) for visual_id, position in positions.items()}
    ordered = sorted(
        selected,
        key=lambda visual_id: (
            distributed[visual_id]["x"] if axis == "horizontal" else distributed[visual_id]["y"]
        ),
    )
    first = distributed[ordered[0]]
    last = distributed[ordered[-1]]
    coordinate = "x" if axis == "horizontal" else "y"
    size = "width" if axis == "horizontal" else "height"
    first_end = first[coordinate] + first[size]
    last_start = last[coordinate]
    inner_ids = ordered[1:-1]
    inner_size = sum(distributed[visual_id][size] for visual_id in inner_ids)
    available = last_start - first_end - inner_size
    if available < 0:
        raise ValueError("Os objetos selecionados não cabem para distribuição uniforme.")
    gap = available / (len(ordered) - 1)
    cursor = first_end + gap
    for visual_id in inner_ids:
        distributed[visual_id][coordinate] = round(cursor)
        cursor += distributed[visual_id][size] + gap
    return distributed


def match_visual_sizes(
    positions: dict[str, dict[str, int | float]],
    selected_ids: list[str],
    mode: str,
) -> dict[str, dict[str, int | float]]:
    if mode not in ("width", "height", "both"):
        raise ValueError(f"Modo de dimensionamento não reconhecido: {mode}")
    selected = [visual_id for visual_id in selected_ids if visual_id in positions]
    if len(selected) < 2:
        raise ValueError("Selecione pelo menos dois objetos para uniformizar.")

    matched = {visual_id: dict(position) for visual_id, position in positions.items()}
    target_width = round(sum(matched[visual_id]["width"] for visual_id in selected) / len(selected))
    target_height = round(sum(matched[visual_id]["height"] for visual_id in selected) / len(selected))
    for visual_id in selected:
        if mode in ("width", "both"):
            matched[visual_id]["width"] = target_width
        if mode in ("height", "both"):
            matched[visual_id]["height"] = target_height
    return matched


def save_page_visual_positions(
    report_dir: Path,
    page_id: str,
    positions: Mapping[str, Mapping[str, int | float]],
) -> int:
    updated = save_pages_visual_positions(report_dir, {page_id: positions})
    return updated[page_id]


def save_pages_visual_positions(
    report_dir: Path,
    positions_by_page: Mapping[
        str, Mapping[str, Mapping[str, int | float]]
    ],
) -> dict[str, int]:
    pages = _load_pages(report_dir)
    if not isinstance(positions_by_page, Mapping):
        raise ValueError("As posições das páginas devem ser um mapa.")

    page_by_id = {page["folder"].name: page for page in pages}
    unknown_page_ids = set(positions_by_page) - set(page_by_id)
    if unknown_page_ids:
        raise ValueError("A lista contém páginas que não pertencem ao relatório.")

    updates: list[tuple[Path, str]] = []
    updated_counts: dict[str, int] = {}
    for page_id, positions in positions_by_page.items():
        page = page_by_id.get(page_id)
        if page is None:
            raise ValueError(f"Página não encontrada no relatório: {page_id}")
        if not isinstance(positions, Mapping):
            raise ValueError("As posições dos visuais devem ser um mapa.")

        visual_by_id = {visual["folder"]: visual for visual in page["visuals"]}
        unknown_ids = set(positions) - set(visual_by_id)
        if unknown_ids:
            raise ValueError("A lista contém visuais que não pertencem à página.")

        for visual_id, position in positions.items():
            if not isinstance(position, Mapping):
                raise ValueError(f"A posição do visual {visual_id} é inválida.")
            values: dict[str, int | float] = {}
            for field in ("x", "y", "width", "height"):
                value = position.get(field)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                ):
                    raise ValueError(f"O campo {field} do visual {visual_id} é inválido.")
                values[field] = value
            if (
                values["x"] < 0
                or values["y"] < 0
                or values["width"] <= 0
                or values["height"] <= 0
                or values["x"] + values["width"] > page["width"]
                or values["y"] + values["height"] > page["height"]
            ):
                raise ValueError(
                    f"O visual {visual_id} precisa ficar dentro dos limites da página."
                )

            visual_path = visual_by_id[visual_id]["path"]
            visual_data = _read_json(visual_path)
            current_position = visual_data.get("position")
            if not isinstance(current_position, dict):
                raise ValueError(f"Posição inválida em {visual_path}.")
            current_position.update(values)
            updates.append(
                (
                    visual_path,
                    json.dumps(visual_data, indent=2, ensure_ascii=False),
                )
            )
        updated_counts[page_id] = len(positions)

    for visual_path, content in updates:
        visual_path.write_text(content, encoding="utf-8")
    return updated_counts


def _make_svg(
    width: int,
    height: int,
    palette_key: str,
    pattern: str,
    title: str,
) -> str:
    title = validate_title(title)
    palette = PALETTES[palette_key]
    if pattern == "faixa_executiva":
        background_parts = (
            f'<rect width="{width}" height="{height}" fill="{palette["background"]}"/>'
            f'<rect width="{width}" height="56" fill="{palette["header"]}"/>'
            f'<rect y="56" width="{width}" height="78" fill="{palette["secondary"]}"/>'
            f'<rect y="134" width="{width}" height="3" fill="{palette["accent"]}"/>'
            f'<circle cx="32" cy="28" r="6" fill="{palette["colors"][1]}"/>'
            f'<text id="report-title" x="48" y="36" fill="#FFFFFF" font-family="Segoe UI,Arial,sans-serif" '
            f'font-size="16" font-weight="700">{html.escape(title)}</text>'
        )
    elif pattern == "neon_grid":
        background_parts = (
            f'<rect width="{width}" height="{height}" fill="{palette["background"]}"/>'
            '<defs><pattern id="neon-grid" width="32" height="32" '
            'patternUnits="userSpaceOnUse">'
            f'<path d="M 32 0 L 0 0 0 32" fill="none" stroke="{palette["accent"]}" '
            'stroke-opacity="0.16" stroke-width="1"/>'
            '</pattern></defs>'
            f'<rect width="{width}" height="{height}" fill="url(#neon-grid)"/>'
            f'<rect y="{height - 4}" width="{width}" height="4" fill="{palette["accent"]}"/>'
            f'<text id="report-title" x="24" y="36" fill="{palette["accent"]}" '
            'font-family="Segoe UI Semibold,Arial,sans-serif" font-size="18" '
            f'font-weight="700">{html.escape(title)}</text>'
        )
    elif pattern == "holografico":
        background_parts = (
            f'<rect width="{width}" height="{height}" fill="{palette["background"]}"/>'
            '<defs>'
            '<linearGradient id="holo" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{palette["accent"]}" stop-opacity="0.12"/>'
            f'<stop offset="0.5" stop-color="{palette["colors"][1]}" stop-opacity="0.06"/>'
            f'<stop offset="1" stop-color="{palette["colors"][2]}" stop-opacity="0.12"/>'
            '</linearGradient></defs>'
            f'<rect width="{width}" height="{height}" fill="url(#holo)"/>'
            f'<rect x="24" y="20" width="4" height="28" rx="2" fill="{palette["accent"]}"/>'
            f'<text id="report-title" x="40" y="42" fill="{palette["foreground"]}" '
            'font-family="Segoe UI Semibold,Arial,sans-serif" font-size="18" '
            f'font-weight="700">{html.escape(title)}</text>'
        )
    else:
        background_parts = (
            f'<rect width="{width}" height="{height}" fill="{palette["background"]}"/>'
        )
        if pattern == "grade_sutil":
            background_parts += (
                '<defs><pattern id="grid" width="24" height="24" '
                'patternUnits="userSpaceOnUse"><path d="M 24 0 L 0 0 0 24" '
                'fill="none" stroke="#64748B" stroke-opacity="0.10" '
                'stroke-width="1"/></pattern></defs>'
                f'<rect width="{width}" height="{height}" fill="url(#grid)"/>'
            )
        background_parts += (
            f'<text id="report-title" x="24" y="36" fill="{palette["foreground"]}" '
            f'font-family="Segoe UI,Arial,sans-serif" font-size="18" '
            f'font-weight="700">{html.escape(title)}</text>'
        )

    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'xmlns="http://www.w3.org/2000/svg">{background_parts}</svg>'
    )


def preview_svg(
    report_dir: Path,
    palette_key: str,
    layout: str,
    pattern: str,
    margin: int,
    gap: int,
    accent_color: str | None = None,
    title: str | None = None,
    page_index: int = 0,
) -> tuple[list[dict[str, Any]], str]:
    if palette_key not in PALETTES:
        raise ValueError(f"Paleta não reconhecida: {palette_key}")
    pages = _load_pages(report_dir)
    if not isinstance(page_index, int) or isinstance(page_index, bool):
        raise ValueError("O índice da página deve ser um número inteiro.")
    if not 0 <= page_index < len(pages):
        raise ValueError("A página selecionada não existe no relatório.")
    preview_page = pages[page_index]
    palette = PALETTES[palette_key]
    svg = _make_svg(
        preview_page["width"],
        preview_page["height"],
        palette_key,
        pattern,
        title or preview_page["name"],
    )
    parts: list[str] = []
    positions = _target_positions(preview_page, layout, pattern, margin, gap)
    for visual in preview_page["visuals"]:
        position = positions.get(visual["path"], visual["position"])
        x = float(position.get("x", 0))
        y = float(position.get("y", 0))
        visual_width = float(position.get("width", 0))
        visual_height = float(position.get("height", 0))
        label = {"filter": "Filtro", "card": "Indicador", "chart": "Gráfico"}[
            visual["kind"]
        ]
        fill = palette["surface"]
        text_color = palette["foreground"]
        if visual["kind"] == "filter" and pattern == "faixa_executiva":
            fill = palette["secondary"]
            text_color = "#FFFFFF"
        parts.append(
            f'<g><rect x="{x:g}" y="{y:g}" width="{visual_width:g}" '
            f'height="{visual_height:g}" rx="8" fill="{fill}" '
            f'stroke="{accent_color or palette["muted"]}" stroke-opacity="0.45"/>'
            f'<text x="{x + 12:g}" y="{y + 22:g}" fill="{text_color}" '
            f'font-family="Segoe UI,Arial,sans-serif" font-size="12">{label}</text>'
            f'<text x="{x + 12:g}" y="{y + 40:g}" fill="{text_color}" '
            f'font-family="Segoe UI,Arial,sans-serif" font-size="10">'
            f'{html.escape(visual["type"])}</text></g>'
        )
    svg = svg.replace("</svg>", "".join(parts) + "</svg>")
    return project_summary(report_dir), svg


def _update_theme(
    report_dir: Path,
    palette_key: str,
    accent_color: str,
) -> None:
    palette = PALETTES[palette_key]
    colors = [accent_color, *[color for color in palette["colors"] if color != palette["accent"]]]
    theme = {
        "name": "TemaFabrica",
        "dataColors": colors,
        "background": palette["surface"],
        "foreground": palette["foreground"],
        "tableAccent": accent_color,
        "visualStyles": {
            "*": {
                "*": {
                    "background": [
                        {"color": {"solid": {"color": palette["surface"]}}, "transparency": 0}
                    ],
                    "border": [
                        {
                            "show": True,
                            "color": {"solid": {"color": palette["muted"]}},
                            "radius": 8,
                        }
                    ],
                    "title": [
                        {
                            "fontColor": {"solid": {"color": palette["foreground"]}},
                            "fontSize": 11,
                            "fontFamily": "Segoe UI Semibold",
                        }
                    ],
                    "visualHeader": [{"show": False}],
                }
            },
            "cardVisual": {
                "*": {
                    "value": [
                        {
                            "fontSize": 18,
                            "fontFamily": "Segoe UI Bold",
                            "fontColor": {"solid": {"color": palette["foreground"]}},
                        }
                    ],
                    "label": [
                        {
                            "fontSize": 9,
                            "fontFamily": "Segoe UI Semibold",
                            "fontColor": {"solid": {"color": palette["muted"]}},
                        }
                    ],
                    "accentBar": [
                        {
                            "show": True,
                            "color": {"solid": {"color": accent_color}},
                            "position": "Top",
                            "width": 4,
                        }
                    ],
                }
            },
            "listSlicer": {
                "*": {
                    "background": [
                        {"color": {"solid": {"color": palette["surface"]}}, "transparency": 0}
                    ],
                    "border": [
                        {
                            "show": True,
                            "color": {"solid": {"color": palette["muted"]}},
                            "radius": 8,
                        }
                    ],
                    "header": [
                        {
                            "fontColor": {"solid": {"color": palette["foreground"]}},
                            "fontSize": 9,
                            "fontFamily": "Segoe UI Semibold",
                        }
                    ],
                    "items": [
                        {
                            "fontColor": {"solid": {"color": palette["foreground"]}},
                            "fontSize": 9,
                        }
                    ],
                }
            },
        },
    }

    resources_dir = report_dir / "StaticResources" / "RegisteredResources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    (resources_dir / THEME_NAME).write_text(
        json.dumps(theme, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    report_json_path = report_dir / "definition" / "report.json"
    if not report_json_path.is_file():
        raise FileNotFoundError(f"Não encontrei a definição do relatório: {report_json_path}")
    report = _read_json(report_json_path)
    version = {"page": "1.0.0", "report": "1.0.0", "visual": "1.0.0"}
    report["themeCollection"] = {
        "baseTheme": {
            "name": "CY24SU10",
            "reportVersionAtImport": version,
            "type": "SharedResources",
        },
        "customTheme": {
            "name": THEME_NAME,
            "reportVersionAtImport": version,
            "type": "RegisteredResources",
        },
    }
    packages = report.setdefault("resourcePackages", [])
    registered = next(
        (item for item in packages if item.get("name") == "RegisteredResources"),
        None,
    )
    if registered is None:
        registered = {
            "name": "RegisteredResources",
            "type": "RegisteredResources",
            "items": [],
        }
        packages.append(registered)
    items = registered.setdefault("items", [])
    for name, item_type in ((THEME_NAME, "CustomTheme"), (BACKGROUND_NAME, "Image")):
        item = next((entry for entry in items if entry.get("name") == name), None)
        if item is None:
            items.append({"name": name, "path": name, "type": item_type})
        else:
            item.update({"path": name, "type": item_type})
    report_json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _update_visual_positions(
    page: dict[str, Any],
    positions: dict[Path, dict[str, int]],
) -> None:
    for visual in page["visuals"]:
        target_position = positions.get(visual["path"])
        if target_position is None:
            continue
        data = _read_json(visual["path"])
        current_position = data.get("position")
        if not isinstance(current_position, dict):
            raise ValueError(f"Posição inválida em {visual['path']}.")
        current_position.update(target_position)
        visual["path"].write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def _write_appearance(
    report_dir: Path,
    pages: list[dict[str, Any]],
    palette_key: str,
    pattern: str,
    accent_color: str,
    title: str,
) -> None:
    resources_dir = report_dir / "StaticResources" / "RegisteredResources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    for page in pages:
        page_data = _read_json(page["path"])
        page_data.setdefault("width", CANVAS_WIDTH)
        page_data.setdefault("height", CANVAS_HEIGHT)
        page_data["displayOption"] = "FitToPage"
        page_data.setdefault("objects", {})["background"] = [
            {
                "properties": {
                    "image": {
                        "image": {
                            "name": {"expr": {"Literal": {"Value": f"'{BACKGROUND_NAME}'"}}},
                            "url": {
                                "expr": {
                                    "ResourcePackageItem": {
                                        "PackageName": "RegisteredResources",
                                        "PackageType": 1,
                                        "ItemName": BACKGROUND_NAME,
                                    }
                                }
                            },
                        }
                    },
                    "transparency": {"expr": {"Literal": {"Value": "0D"}}},
                }
            }
        ]
        page["path"].write_text(
            json.dumps(page_data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    first_page = pages[0]
    (resources_dir / BACKGROUND_NAME).write_text(
        _make_svg(
            first_page["width"],
            first_page["height"],
            palette_key,
            pattern,
            title,
        ),
        encoding="utf-8",
    )
    _update_theme(report_dir, palette_key, accent_color)


def apply_appearance(
    report_dir: Path,
    palette_key: str,
    pattern: str,
    accent_color: str | None = None,
    title: str | None = None,
) -> str:
    report_dir = report_dir.expanduser().resolve()
    if palette_key not in PALETTES or pattern not in PATTERNS:
        raise ValueError("Paleta ou padrão inválido.")
    if not (report_dir / "definition" / "report.json").is_file():
        raise FileNotFoundError(
            f"Não encontrei a definição do relatório: {report_dir / 'definition' / 'report.json'}"
        )
    _read_json(report_dir / "definition" / "report.json")

    resolved_accent = (
        PALETTES[palette_key]["accent"] if accent_color is None else accent_color
    )
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", resolved_accent):
        raise ValueError("A cor de destaque deve estar no formato hexadecimal #RRGGBB.")
    pages = _load_pages(report_dir)
    title_text = validate_title(title) if title is not None else validate_title(pages[0]["name"])
    _write_appearance(
        report_dir,
        pages,
        palette_key,
        pattern,
        resolved_accent,
        title_text,
    )
    return (
        f"Aparência aplicada: {PALETTES[palette_key]['label']} "
        f"e padrão {PATTERNS[pattern].lower()}."
    )


def apply_design(
    report_dir: Path,
    palette_key: str,
    layout: str,
    pattern: str,
    margin: int,
    gap: int,
    accent_color: str | None = None,
    title: str | None = None,
) -> str:
    report_dir = report_dir.expanduser().resolve()
    if palette_key not in PALETTES or layout not in LAYOUTS or pattern not in PATTERNS:
        raise ValueError("Paleta, layout ou padrão inválido.")
    if not 8 <= margin <= 80 or not 4 <= gap <= 40:
        raise ValueError("Margem ou espaçamento fora do intervalo permitido.")
    if not (report_dir / "definition" / "report.json").is_file():
        raise FileNotFoundError(
            f"Não encontrei a definição do relatório: {report_dir / 'definition' / 'report.json'}"
        )
    _read_json(report_dir / "definition" / "report.json")

    resolved_accent = (
        PALETTES[palette_key]["accent"] if accent_color is None else accent_color
    )
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", resolved_accent):
        raise ValueError("A cor de destaque deve estar no formato hexadecimal #RRGGBB.")
    pages = _load_pages(report_dir)
    title_text = validate_title(title) if title is not None else validate_title(pages[0]["name"])
    for page in pages:
        positions = _target_positions(page, layout, pattern, margin, gap)
        _update_visual_positions(page, positions)

    _write_appearance(
        report_dir,
        pages,
        palette_key,
        pattern,
        resolved_accent,
        title_text,
    )
    return (
        f"Design aplicado: {PALETTES[palette_key]['label']}, "
        f"{LAYOUTS[layout].lower()} e padrão {PATTERNS[pattern].lower()}."
    )


def update_report_title(report_dir: Path, title: str) -> str:
    title = validate_title(title)
    svg_path = report_dir / "StaticResources" / "RegisteredResources" / BACKGROUND_NAME
    if not svg_path.is_file():
        raise FileNotFoundError(f"Não encontrei o fundo do relatório: {svg_path}")
    svg = svg_path.read_text(encoding="utf-8")
    title_element = re.compile(
        r"(<text\b(?=[^>]*\bid=['\"]report-title['\"])[^>]*>).*?(</text>)",
        flags=re.DOTALL,
    )
    if not title_element.search(svg):
        title_element = re.compile(r"(<text\b[^>]*>).*?(</text>)", flags=re.DOTALL)
    updated_svg, replacements = title_element.subn(
        lambda match: (
            f"{match.group(1)}{html.escape(title, quote=False)}{match.group(2)}"
        ),
        svg,
        count=1,
    )
    if replacements != 1:
        raise ValueError("Não encontrei o texto do cabeçalho no SVG do relatório.")
    svg_path.write_text(updated_svg, encoding="utf-8")
    return f"Título atualizado para “{title}”."


def create_backup(report_dir: Path, backup_dir: Path | None = None) -> Path:
    report_dir = report_dir.expanduser().resolve()
    if not (report_dir / "definition" / "pages").is_dir():
        raise FileNotFoundError(f"Não encontrei as páginas PBIR em: {report_dir}")
    backup_dir = backup_dir or report_dir.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    archive_base = backup_dir / f"{report_dir.name}_{stamp}"
    archive = Path(
        shutil.make_archive(
            str(archive_base),
            "zip",
            root_dir=report_dir.parent,
            base_dir=report_dir.name,
        )
    )
    return archive
