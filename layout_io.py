import json
import math
from collections.abc import Mapping
from typing import Any


LAYOUT_FORMAT = "layout-bi-studio"
LAYOUT_VERSION = 1
POSITION_FIELDS = ("x", "y", "width", "height")


def build_layout_document(
    pages: list[dict[str, Any]],
    positions_by_page: Mapping[str, Mapping[str, Mapping[str, int | float]]],
    report_name: str,
) -> dict[str, Any]:
    page_ids = {page["id"] for page in pages}
    if page_ids != set(positions_by_page):
        raise ValueError("O rascunho não contém exatamente todas as páginas.")

    exported_pages = []
    for page in pages:
        page_id = page["id"]
        positions = positions_by_page[page_id]
        visuals = page["visuals"]
        visual_ids = {visual["id"] for visual in visuals}
        if visual_ids != set(positions):
            raise ValueError(f"O rascunho de {page['name']} não contém todos os visuais.")

        exported_visuals = []
        for visual in visuals:
            position = _validated_position(
                positions[visual["id"]],
                visual["id"],
                page["width"],
                page["height"],
            )
            exported_visuals.append(
                {
                    "id": visual["id"],
                    "label": visual["label"],
                    "type": visual["type"],
                    "category": visual["category"],
                    "position": position,
                }
            )
        exported_pages.append(
            {
                "id": page_id,
                "name": page["name"],
                "width": page["width"],
                "height": page["height"],
                "visuals": exported_visuals,
            }
        )

    return {
        "format": LAYOUT_FORMAT,
        "version": LAYOUT_VERSION,
        "coordinate_unit": "px",
        "report": report_name,
        "instructions": (
            "Edite somente x, y, width e height em cada visual.position. "
            "Mantenha os IDs, todas as páginas e todos os visuais."
        ),
        "pages": exported_pages,
    }


def parse_layout_document(
    content: bytes,
    pages: list[dict[str, Any]],
    baseline_by_page: Mapping[str, Mapping[str, Mapping[str, int | float]]],
) -> dict[str, dict[str, dict[str, int | float]]]:
    try:
        document = json.loads(content.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ValueError("O arquivo deve estar codificado em UTF-8.") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"O arquivo não contém JSON válido: {error}") from error

    if not isinstance(document, dict):
        raise ValueError("O JSON deve conter um objeto.")
    if document.get("format") != LAYOUT_FORMAT:
        raise ValueError("Este arquivo não é um layout exportado pelo Layout BI Studio.")
    version = document.get("version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != LAYOUT_VERSION
    ):
        raise ValueError(f"Versão de layout não suportada: {version}.")
    if document.get("coordinate_unit") != "px":
        raise ValueError("As coordenadas do layout devem estar em pixels (px).")

    incoming_pages = document.get("pages")
    if not isinstance(incoming_pages, list):
        raise ValueError("O JSON deve conter a lista de páginas.")
    expected_page_ids = {page["id"] for page in pages}
    if set(baseline_by_page) != expected_page_ids:
        raise ValueError("O mapa base não corresponde às páginas do relatório.")
    actual_page_ids = [
        item.get("id") for item in incoming_pages if isinstance(item, dict)
    ]
    if (
        len(actual_page_ids) != len(incoming_pages)
        or any(not isinstance(page_id, str) for page_id in actual_page_ids)
        or len(set(actual_page_ids)) != len(actual_page_ids)
        or set(actual_page_ids) != expected_page_ids
    ):
        raise ValueError("O arquivo precisa conter cada página do relatório exatamente uma vez.")

    page_by_id = {page["id"]: page for page in pages}
    imported: dict[str, dict[str, dict[str, int | float]]] = {}
    for incoming_page in incoming_pages:
        page_id = incoming_page["id"]
        page = page_by_id[page_id]
        if (
            incoming_page.get("width") != page["width"]
            or incoming_page.get("height") != page["height"]
        ):
            raise ValueError(
                f"As dimensões da página {page['name']} não correspondem ao relatório."
            )

        incoming_visuals = incoming_page.get("visuals")
        if not isinstance(incoming_visuals, list):
            raise ValueError(f"A página {page['name']} não contém uma lista de visuais.")
        expected_visual_ids = {visual["id"] for visual in page["visuals"]}
        actual_visual_ids = [
            item.get("id") for item in incoming_visuals if isinstance(item, dict)
        ]
        if (
            len(actual_visual_ids) != len(incoming_visuals)
            or any(not isinstance(visual_id, str) for visual_id in actual_visual_ids)
            or len(set(actual_visual_ids)) != len(actual_visual_ids)
            or set(actual_visual_ids) != expected_visual_ids
        ):
            raise ValueError(
                f"A página {page['name']} precisa conter cada visual exatamente uma vez."
            )
        if set(baseline_by_page[page_id]) != expected_visual_ids:
            raise ValueError(
                f"O mapa base de visuais da página {page['name']} é inconsistente."
            )

        page_positions: dict[str, dict[str, int | float]] = {}
        for incoming_visual in incoming_visuals:
            visual_id = incoming_visual["id"]
            position = _validated_position(
                incoming_visual.get("position"),
                visual_id,
                page["width"],
                page["height"],
            )
            page_positions[visual_id] = position
        imported[page_id] = page_positions

    return imported


def _validated_position(
    position: Any,
    visual_id: str,
    page_width: int,
    page_height: int,
) -> dict[str, int | float]:
    if not isinstance(position, Mapping):
        raise ValueError(f"A posição do visual {visual_id} deve ser um objeto.")
    values: dict[str, int | float] = {}
    for field in POSITION_FIELDS:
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
        or values["x"] + values["width"] > page_width
        or values["y"] + values["height"] > page_height
    ):
        raise ValueError(f"O visual {visual_id} precisa ficar dentro dos limites da página.")
    return values
