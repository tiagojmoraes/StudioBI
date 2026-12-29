"""Construtor de interações por bookmark (aparece/desaparece).

O Power BI não anima: botão aplica bookmark, bookmark mostra e
esconde objeto na hora. Este módulo gera tudo atrás da interface
simples — botões de ação, bookmarks mostrar/esconder com dados
desligados (não reseta filtro) e estado inicial oculto — e marca
o que gerou com annotations, para listar, editar/regenerar e
excluir sem apagar os objetos da pessoa.

Tipos: menu abre/fecha, abas, acordeão, janela por cima e
passo a passo (Anterior/Próximo). Painel pode ser qualquer objeto
ou grupo da página; grupo esconde os filhos junto.
"""

from __future__ import annotations

import copy
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from objects_workbench import (
    _literal,
    _literal_text,
    _literal_color,
    _new_id,
    _read_json,
    _safe_name,
    _schema_of,
    _set_props,
    _visual_path,
    _write_json,
    inventory,
)

INTERACTION_KINDS = {
    "menu": "Menu abre e fecha (☰ / ✕)",
    "abas": "Abas (clica na aba, troca o painel)",
    "acordeao": "Acordeão (título abre e fecha o conteúdo)",
    "janela": "Janela por cima (botão abre, ✕ fecha)",
    "passos": "Passo a passo (Anterior / Próximo)",
}

_ANNOTATION = "studiobi:interacao"
_BUTTON_ANNOTATION = "studiobi:interacao-botao"


def _annotation_value(document: dict[str, Any], name: str) -> str | None:
    for item in document.get("annotations") or []:
        if isinstance(item, dict) and item.get("name") == name:
            value = item.get("value")
            return value if isinstance(value, str) else None
    return None


def _set_annotation(document: dict[str, Any], name: str, value: str) -> None:
    annotations = [
        item for item in document.get("annotations") or []
        if not (isinstance(item, dict) and item.get("name") == name)
    ]
    annotations.append({"name": name, "value": value})
    document["annotations"] = annotations


def list_interactions(report_dir: Path) -> list[dict[str, Any]]:
    """Interações geradas, lidas das annotations dos bookmarks."""
    data = inventory(report_dir)
    labels: dict[str, str] = {}
    for page in data["pages"]:
        for obj in page["objects"]:
            labels[obj["id"]] = obj["label"]
    found: dict[str, dict[str, Any]] = {}
    for bookmark in data["bookmarks"]:
        document = bookmark.get("document") or {}
        raw = _annotation_value(document, _ANNOTATION)
        if not raw:
            continue
        try:
            spec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(spec, dict) or not spec.get("id"):
            continue
        spec = copy.deepcopy(spec)
        spec["panel_labels"] = [
            labels.get(panel, panel) for panel in spec.get("panels") or []
        ]
        spec["button_labels"] = [
            trigger.get("label", "")
            for trigger in spec.get("triggers") or []
        ]
        found[spec["id"]] = spec
    return sorted(found.values(), key=lambda item: item.get("name") or "")


def _plan(
    kind: str,
    name: str,
    panels: list[dict[str, Any]],
    labels: list[str],
    page: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Estados e botões de cada tipo. Estado = painéis visíveis."""
    page_w = float(page.get("width") or 1920)
    page_h = float(page.get("height") or 1080)

    def pos(obj: dict[str, Any]) -> dict[str, float]:
        raw = obj.get("position") or {}
        return {
            key: float(raw.get(key) or 0)
            for key in ("x", "y", "width", "height")
        }

    def trigger(label, x, y, width, height, target, visible_states):
        return {
            "label": label, "x": x, "y": y, "width": width,
            "height": height, "target": target,
            "visible_states": visible_states,
        }

    if kind in ("menu", "acordeao", "janela"):
        if len(panels) != 1:
            raise ValueError("Escolha 1 objeto/grupo para essa interação.")
        panel = pos(panels[0])
        if kind == "menu":
            triggers = [
                trigger("☰", 24, 24, 64, 64, 1, [0]),
                trigger("✕", max(panel["x"] + panel["width"] - 72, 24),
                        max(panel["y"] + 8, 8), 56, 56, 0, [1]),
            ]
        elif kind == "acordeao":
            title = labels[0] if labels else name
            top = max(panel["y"] - 64, 8)
            width = min(max(panel["width"], 320), 720)
            triggers = [
                trigger(f"▸ {title}", panel["x"], top, width, 56, 1, [0]),
                trigger(f"▾ {title}", panel["x"], top, width, 56, 0, [1]),
            ]
        else:
            triggers = [
                trigger(labels[0] if labels else name, 24, 24, 240, 56, 1, [0]),
                trigger("✕", max(panel["x"] + panel["width"] - 72, 24),
                        max(panel["y"] + 8, 8), 56, 56, 0, [1]),
            ]
        states = [
            {"label": f"{name} · fechado", "visible_panels": []},
            {"label": f"{name} · aberto", "visible_panels": [0]},
        ]
        return states, triggers

    if kind in ("abas", "passos"):
        if len(panels) < 2:
            raise ValueError("Escolha pelo menos 2 painéis, na ordem.")
        names = [
            labels[index] if index < len(labels) and labels[index]
            else panels[index]["label"]
            for index in range(len(panels))
        ]
        states = [
            {"label": f"{name} · {names[index]}", "visible_panels": [index]}
            for index in range(len(panels))
        ]
        triggers = []
        if kind == "abas":
            for index, label in enumerate(names):
                triggers.append(trigger(
                    label, 24 + index * 196, 24, 188, 52, index,
                    list(range(len(panels))),
                ))
        else:
            bottom = max(page_h - 84, 24)
            for index in range(len(panels)):
                if index > 0:
                    triggers.append(trigger(
                        "← Anterior", 24, bottom, 200, 56, index - 1, [index],
                    ))
                if index < len(panels) - 1:
                    triggers.append(trigger(
                        "Próximo →", min(240, page_w - 224), bottom,
                        200, 56, index + 1, [index],
                    ))
        return states, triggers

    raise ValueError(f"Tipo de interação desconhecido: {kind}")


def _write_button(
    report_dir: Path,
    page_id: str,
    interaction_id: str,
    bookmark_id: str,
    spec_trigger: dict[str, Any],
    z: int,
    initially_hidden: bool,
) -> str:
    object_id = _new_id(report_dir, "studiobi")
    objects: dict[str, Any] = {}
    _set_props(objects, "shape", {"tileShape": _literal("'rectangle'")})
    _set_props(objects, "fill", {
        "show": _literal("true"),
        "fillColor": _literal_color("#101E4A"),
    })
    _set_props(objects, "text", {
        "show": _literal("true"),
        "text": _literal_text(str(spec_trigger["label"])),
        "fontColor": _literal_color("#FFFFFF"),
        "fontSize": _literal("14D"),
    })
    _set_props(objects, "outline", {
        "show": _literal("true"),
        "lineColor": _literal_color("#2F6BFF"),
        "weight": _literal("1D"),
    })
    document: dict[str, Any] = {
        "$schema": _schema_of(report_dir),
        "name": object_id,
        "position": {
            "x": spec_trigger["x"], "y": spec_trigger["y"], "z": z,
            "width": spec_trigger["width"], "height": spec_trigger["height"],
            "tabOrder": z,
        },
        "annotations": [{"name": _BUTTON_ANNOTATION, "value": interaction_id}],
        "visual": {
            "visualType": "actionButton",
            "objects": objects,
            "visualContainerObjects": {
                "title": [{"properties": {"show": _literal("false")}}],
                "visualHeader": [{"properties": {"show": _literal("false")}}],
                "visualLink": [{"properties": {
                    "show": _literal("true"),
                    "type": _literal("'Bookmark'"),
                    "bookmark": _literal_text(bookmark_id),
                }}],
            },
        },
    }
    if initially_hidden:
        document["isHidden"] = True
    _write_json(_visual_path(report_dir, page_id, object_id), document)
    return object_id


def _set_initial_hidden(
    report_dir: Path, page_id: str, object_id: str, hidden: bool
) -> None:
    path = _visual_path(report_dir, page_id, object_id)
    document = _read_json(path)
    if hidden:
        document["isHidden"] = True
    else:
        document.pop("isHidden", None)
    _write_json(path, document)


def create_interaction(
    report_dir: Path,
    page_id: str,
    kind: str,
    name: str,
    panel_ids: list[str],
    labels: list[str] | None = None,
    *,
    interaction_id: str | None = None,
) -> dict[str, Any]:
    """Gera botões + bookmarks da interação e devolve a ficha dela."""
    if kind not in INTERACTION_KINDS:
        raise ValueError(f"Tipo de interação desconhecido: {kind}")
    report_dir = report_dir.expanduser().resolve()
    data = inventory(report_dir)
    page = next((p for p in data["pages"] if p["id"] == page_id), None)
    if page is None:
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    if len(set(panel_ids)) != len(panel_ids):
        raise ValueError("O mesmo painel foi escolhido duas vezes.")
    # Meta de bookmarks legível antes de gravar qualquer coisa:
    # falhar no meio deixava botão criado e painel escondido.
    _meta_file = report_dir / "definition" / "bookmarks" / "bookmarks.json"
    if _meta_file.is_file():
        _read_json(_meta_file)
    by_id = {obj["id"]: obj for obj in page["objects"] if obj.get("document")}
    panels = []
    for panel_id in panel_ids:
        if panel_id not in by_id:
            raise ValueError(f"Objeto não está nesta página: {panel_id}")
        panels.append(by_id[panel_id])
    clean_labels = [str(label).strip() for label in labels or []]
    display_name = name.strip() or INTERACTION_KINDS[kind]
    states, triggers = _plan(kind, display_name, panels, clean_labels, page)

    interaction_id = interaction_id or f"interacao{uuid.uuid4().hex[:12]}"
    bookmark_ids = [_new_id(report_dir, "bookmark") for _ in states]
    max_z = max(
        [(obj.get("position") or {}).get("z") or 0 for obj in page["objects"]],
        default=0,
    )
    trigger_specs = []
    for index, spec_trigger in enumerate(triggers):
        button_id = _write_button(
            report_dir, page_id, interaction_id,
            bookmark_ids[spec_trigger["target"]], spec_trigger,
            int(max_z) + 2000 + index,
            initially_hidden=0 not in spec_trigger["visible_states"],
        )
        trigger_specs.append({**spec_trigger, "id": button_id})

    # Estado inicial da página = primeiro estado da interação.
    for index, panel in enumerate(panels):
        _set_initial_hidden(
            report_dir, page_id, panel["id"],
            hidden=index not in states[0]["visible_panels"],
        )

    spec = {
        "id": interaction_id,
        "kind": kind,
        "kind_label": INTERACTION_KINDS[kind],
        "name": display_name,
        "page_id": page_id,
        "panels": [panel["id"] for panel in panels],
        "panels_originally_hidden": [
            bool(panel.get("is_hidden")) for panel in panels
        ],
        "labels": clean_labels,
        "bookmarks": bookmark_ids,
        "triggers": trigger_specs,
        "states": [
            {
                "label": state["label"],
                "visible": {
                    **{
                        panels[index]["id"]: index in state["visible_panels"]
                        for index in range(len(panels))
                    },
                    **{
                        trigger["id"]: state_index in trigger["visible_states"]
                        for trigger in trigger_specs
                    },
                },
            }
            for state_index, state in enumerate(states)
        ],
    }

    folder = report_dir / "definition" / "bookmarks"
    folder.mkdir(parents=True, exist_ok=True)
    target_names = spec["panels"] + [t["id"] for t in trigger_specs]
    for state_index, state in enumerate(spec["states"]):
        visual_containers: dict[str, Any] = {}
        groups: dict[str, Any] = {}
        for object_id, visible in state["visible"].items():
            obj = by_id.get(object_id)
            if obj is not None and obj["type"] == "visualGroup":
                groups[object_id] = {"isHidden": not visible}
            elif visible:
                # Sem display.mode = visível normal (schema do bookmark).
                visual_containers[object_id] = {}
            else:
                visual_containers[object_id] = {
                    "singleVisual": {"display": {"mode": "hidden"}}
                }
        document = {
            "$schema": (
                "https://developer.microsoft.com/json-schemas/fabric/item/"
                "report/definition/bookmark/2.1.0/schema.json"
            ),
            "name": bookmark_ids[state_index],
            "displayName": state["label"],
            "options": {
                "suppressData": True,
                "applyOnlyToTargetVisuals": True,
                "targetVisualNames": target_names,
            },
            "explorationState": {
                "version": "1.0",
                "activeSection": page_id,
                "sections": {
                    page_id: {
                        "visualContainers": visual_containers,
                        "visualContainerGroups": groups,
                    }
                },
            },
            "annotations": [{
                "name": _ANNOTATION,
                "value": json.dumps(spec, ensure_ascii=False),
            }],
        }
        _write_json(folder / f"{bookmark_ids[state_index]}.bookmark.json", document)

    meta_file = folder / "bookmarks.json"
    meta = _read_json(meta_file) if meta_file.is_file() else {
        "$schema": (
            "https://developer.microsoft.com/json-schemas/fabric/item/report/"
            "definition/bookmarksMetadata/1.0.0/schema.json"
        ),
        "items": [],
    }
    listed = {
        item.get("name") for item in meta.get("items") or []
        if isinstance(item, dict)
    }
    for bookmark_id in bookmark_ids:
        if bookmark_id not in listed:
            meta.setdefault("items", []).append({"name": bookmark_id})
    _write_json(meta_file, meta)
    return spec


def delete_interaction(report_dir: Path, interaction_id: str) -> str:
    """Remove bookmarks e botões gerados; objetos da pessoa ficam."""
    report_dir = report_dir.expanduser().resolve()
    spec = next(
        (item for item in list_interactions(report_dir)
         if item["id"] == interaction_id),
        None,
    )
    if spec is None:
        raise FileNotFoundError(f"Interação não encontrada: {interaction_id}")
    folder = report_dir / "definition" / "bookmarks"
    for bookmark_id in spec.get("bookmarks") or []:
        path = folder / f"{_safe_name(bookmark_id, 'bookmark')}.bookmark.json"
        if path.is_file():
            path.unlink()
    meta_file = folder / "bookmarks.json"
    if meta_file.is_file():
        meta = _read_json(meta_file)
        removed = set(spec.get("bookmarks") or [])
        meta["items"] = [
            item for item in meta.get("items") or []
            if not (isinstance(item, dict) and item.get("name") in removed)
        ]
        _write_json(meta_file, meta)
    # Botões gerados somem; painel volta a aparecer.
    for trigger in spec.get("triggers") or []:
        button_folder = _visual_path(
            report_dir, spec["page_id"], trigger["id"]
        ).parent
        if button_folder.is_dir():
            shutil.rmtree(button_folder)
    _originally = spec.get("panels_originally_hidden") or []
    for _index, panel_id in enumerate(spec.get("panels") or []):
        if _visual_path(report_dir, spec["page_id"], panel_id).is_file():
            _set_initial_hidden(
                report_dir, spec["page_id"], panel_id,
                bool(_originally[_index]) if _index < len(_originally) else False,
            )
    return (
        f"Interação “{spec['name']}” excluída: bookmarks e botões "
        "gerados removidos, seus objetos ficaram."
    )


def update_interaction(
    report_dir: Path,
    interaction_id: str,
    name: str,
    panel_ids: list[str],
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Regenera a interação com a nova escolha, sem duplicar."""
    spec = next(
        (item for item in list_interactions(report_dir)
         if item["id"] == interaction_id),
        None,
    )
    if spec is None:
        raise FileNotFoundError(f"Interação não encontrada: {interaction_id}")
    # Valida a nova escolha ANTES de apagar a interação atual.
    if len(set(panel_ids)) != len(panel_ids):
        raise ValueError("O mesmo painel foi escolhido duas vezes.")
    _data = inventory(report_dir)
    _page = next((p for p in _data["pages"] if p["id"] == spec["page_id"]), None)
    if _page is None:
        raise FileNotFoundError(f"Página não encontrada: {spec['page_id']}")
    _by_id = {obj["id"]: obj for obj in _page["objects"] if obj.get("document")}
    _panels = []
    for _panel_id in panel_ids:
        if _panel_id not in _by_id:
            raise ValueError(f"Objeto não está nesta página: {_panel_id}")
        _panels.append(_by_id[_panel_id])
    _plan(spec["kind"], name.strip() or spec["name"], _panels,
          [str(label).strip() for label in labels or []], _page)
    delete_interaction(report_dir, interaction_id)
    return create_interaction(
        report_dir, spec["page_id"], spec["kind"], name, panel_ids,
        labels, interaction_id=interaction_id,
    )
