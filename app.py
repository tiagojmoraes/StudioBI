import hashlib
import json
import math
from pathlib import Path
from typing import Any

import streamlit as st

from layout_canvas import layout_canvas
from layout_io import build_layout_document, parse_layout_document
from layout_workbench import (
    CANVAS_HEIGHT,
    CONCEPTS,
    CANVAS_WIDTH,
    LAYOUTS,
    PALETTES,
    PATTERNS,
    apply_appearance,
    align_visual_positions,
    calculate_page_layout,
    choose_pbip_file,
    create_backup,
    default_pbip_path,
    distribute_visual_positions,
    match_visual_sizes,
    project_summary,
    resolve_pbip_report,
    save_pages_visual_positions,
    save_page_visual_positions,
)


_POSITION_FIELDS = ("x", "y", "width", "height")
_PALETTE_OPTIONS = tuple(PALETTES)
_LAYOUT_OPTIONS = tuple(LAYOUTS)
_PATTERN_OPTIONS = tuple(PATTERNS)
_LAYOUT_UPLOAD_KEY = "layout_json_upload"
_VISUAL_TYPE_LABELS = {
    "card": "Cartão KPI",
    "slicer": "Filtro",
    "clusteredColumnChart": "Gráfico de colunas",
    "barChart": "Gráfico de barras",
    "lineChart": "Gráfico de linhas",
    "areaChart": "Gráfico de área",
    "donutChart": "Gráfico de rosca",
    "pieChart": "Gráfico de pizza",
    "tableEx": "Tabela",
    "pivotTable": "Matriz",
    "map": "Mapa",
    "filledMap": "Mapa preenchido",
    "gauge": "Medidor",
    "funnel": "Funil",
    "textbox": "Caixa de texto",
    "image": "Imagem",
    "shape": "Forma",
    "actionButton": "Botão",
}


def _visual_type_label(visual_type: str) -> str:
    return _VISUAL_TYPE_LABELS.get(visual_type, visual_type)


def _position_map(
    visuals: list[dict[str, Any]],
    page_width: int,
    page_height: int,
) -> dict[str, dict[str, int | float]]:
    positions: dict[str, dict[str, int | float]] = {}
    for visual in visuals:
        visual_id = visual["id"]
        position = visual["position"]
        values: dict[str, int | float] = {}
        for field in _POSITION_FIELDS:
            value = position.get(field)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"O campo {field} do visual {visual_id} é inválido.")
            values[field] = value
        if values["width"] <= 0 or values["height"] <= 0:
            raise ValueError(f"O visual {visual_id} tem dimensões inválidas.")
        if (
            values["x"] < 0
            or values["y"] < 0
            or values["x"] + values["width"] > page_width
            or values["y"] + values["height"] > page_height
        ):
            raise ValueError(
                f"O visual {visual_id} está fora dos limites da página."
            )
        positions[visual_id] = values
    return positions


def _signature(positions: dict[str, dict[str, int | float]]) -> str:
    encoded = json.dumps(positions, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _canvas_key_for_page(report_dir: Path, page_id: str) -> str:
    digest = hashlib.sha256(f"{report_dir}|{page_id}".encode("utf-8")).hexdigest()[:16]
    return f"layout_canvas_{digest}"


def _canvas_state(
    key: str,
    visuals: list[dict[str, Any]],
    baseline: dict[str, dict[str, int | float]],
) -> tuple[str | None, dict[str, dict[str, int | float]], bool]:
    state = st.session_state.get(key)
    if not isinstance(state, dict):
        state = {}
    current_signature = _signature(baseline)
    signature_key = f"{key}_baseline_signature"
    previous_signature = st.session_state.get(signature_key)
    previous_editor_state = state.get("editor_state")
    previous_positions = (
        previous_editor_state.get("positions")
        if isinstance(previous_editor_state, dict)
        else None
    )
    draft_matches_disk = (
        isinstance(previous_positions, dict)
        and len(previous_positions) == len(baseline)
        and all(
            isinstance(previous_positions.get(visual_id), dict)
            and all(
                previous_positions[visual_id].get(field) == position[field]
                for field in _POSITION_FIELDS
            )
            for visual_id, position in baseline.items()
        )
    )
    changed_on_disk = (
        previous_signature is not None
        and previous_signature != current_signature
        and not draft_matches_disk
    )
    if changed_on_disk or not isinstance(state.get("editor_state"), dict):
        selected_id = visuals[0]["id"] if visuals else None
        state["editor_state"] = {
            "selected_id": selected_id,
            "positions": baseline,
        }
    editor_state = state["editor_state"]
    selected_id = editor_state.get("selected_id")
    selected_ids = editor_state.get("selected_ids")
    if not isinstance(selected_ids, list):
        selected_ids = [selected_id] if selected_id in baseline else []
    selected_ids = [
        visual_id for visual_id in selected_ids
        if isinstance(visual_id, str) and visual_id in baseline
    ]
    if selected_id not in selected_ids and selected_id in baseline:
        selected_ids = [selected_id, *selected_ids]
    if selected_id not in baseline:
        selected_id = visuals[0]["id"] if visuals else None
        if selected_id is not None:
            selected_ids = [selected_id]
    saved_positions = editor_state.get("positions")
    positions = {visual_id: dict(position) for visual_id, position in baseline.items()}
    if isinstance(saved_positions, dict):
        for visual_id, saved in saved_positions.items():
            if visual_id in positions and isinstance(saved, dict):
                for field in _POSITION_FIELDS:
                    value = saved.get(field)
                    if (
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and math.isfinite(value)
                    ):
                        positions[visual_id][field] = value
    state["editor_state"] = {
        "selected_id": selected_id,
        "selected_ids": selected_ids,
        "positions": positions,
    }
    st.session_state[key] = state
    st.session_state[signature_key] = current_signature
    return selected_id, positions, changed_on_disk


def _position_widget_key(canvas_key: str, visual_id: str, field: str) -> str:
    return f"{canvas_key}_{visual_id}_{field}"


def _sync_inspector(
    canvas_key: str,
    selected_widget_key: str,
) -> None:
    state = st.session_state.get(canvas_key, {})
    if not isinstance(state, dict):
        return
    editor_state = state.get("editor_state", {})
    if not isinstance(editor_state, dict):
        return
    selected_id = editor_state.get("selected_id")
    positions = editor_state.get("positions", {})
    position = positions.get(selected_id) if isinstance(positions, dict) else None
    if not isinstance(position, dict):
        return
    st.session_state[selected_widget_key] = selected_id
    for field in _POSITION_FIELDS:
        st.session_state[_position_widget_key(canvas_key, selected_id, field)] = (
            position[field]
        )


def _set_editor_state(
    canvas_key: str,
    selected_widget_key: str,
    selected_id: str | None,
    positions: dict[str, dict[str, int | float]],
) -> None:
    st.session_state[canvas_key] = {
        "editor_state": {
            "selected_id": selected_id,
            "selected_ids": [selected_id] if selected_id is not None else [],
            "positions": positions,
        }
    }
    if selected_id is not None and selected_id in positions:
        st.session_state[selected_widget_key] = selected_id
        for field in _POSITION_FIELDS:
            st.session_state[_position_widget_key(canvas_key, selected_id, field)] = (
                positions[selected_id][field]
            )


def _select_visual(canvas_key: str, selected_widget_key: str) -> None:
    state = st.session_state.get(canvas_key, {})
    if not isinstance(state, dict):
        return
    editor_state = state.get("editor_state", {})
    if not isinstance(editor_state, dict):
        return
    selected_id = st.session_state.get(selected_widget_key)
    positions = editor_state.get("positions", {})
    if selected_id not in positions:
        return
    editor_state["selected_id"] = selected_id
    editor_state["selected_ids"] = [selected_id]
    state["editor_state"] = editor_state
    st.session_state[canvas_key] = state
    for field in _POSITION_FIELDS:
        st.session_state[_position_widget_key(canvas_key, selected_id, field)] = (
            positions[selected_id][field]
        )


def _set_multi_selection(canvas_key: str, selected_widget_key: str) -> None:
    state = st.session_state.get(canvas_key, {})
    if not isinstance(state, dict):
        return
    editor_state = state.get("editor_state", {})
    if not isinstance(editor_state, dict):
        return
    positions = editor_state.get("positions", {})
    widget_key = f"{canvas_key}_multi"
    selected_ids = [
        visual_id
        for visual_id in st.session_state.get(widget_key, [])
        if visual_id in positions
    ]
    selected_id = selected_ids[0] if selected_ids else editor_state.get("selected_id")
    if selected_id not in positions:
        selected_id = next(iter(positions), None)
    editor_state["selected_id"] = selected_id
    editor_state["selected_ids"] = selected_ids
    state["editor_state"] = editor_state
    st.session_state[canvas_key] = state


def _change_position(
    canvas_key: str,
    visual_id: str,
    field: str,
    widget_key: str,
) -> None:
    state = st.session_state.get(canvas_key, {})
    if not isinstance(state, dict):
        return
    editor_state = state.get("editor_state", {})
    if not isinstance(editor_state, dict):
        return
    positions = editor_state.get("positions", {})
    if visual_id not in positions or field not in _POSITION_FIELDS:
        return
    position = dict(positions[visual_id])
    position[field] = st.session_state[widget_key]
    positions = {key: dict(value) for key, value in positions.items()}
    positions[visual_id] = position
    _set_editor_state(
        canvas_key,
        f"{canvas_key}_selected",
        visual_id,
        positions,
    )


def _sync_palette_accent() -> None:
    palette_key = st.session_state["palette_choice"]
    st.session_state["accent_choice"] = PALETTES[palette_key]["accent"]


def _reset_page(
    canvas_key: str,
    selected_widget_key: str,
    first_visual_id: str | None,
    baseline: dict[str, dict[str, int | float]],
) -> None:
    _set_editor_state(
        canvas_key,
        selected_widget_key,
        first_visual_id,
        {visual_id: dict(position) for visual_id, position in baseline.items()},
    )


def _auto_arrange(
    report_dir: Path,
    page_id: str,
    canvas_key: str,
    selected_widget_key: str,
    first_visual_id: str | None,
    baseline: dict[str, dict[str, int | float]],
) -> None:
    try:
        positions = calculate_page_layout(
            report_dir,
            page_id,
            st.session_state["layout_choice"],
            st.session_state["pattern_choice"],
            st.session_state["margin_choice"],
            st.session_state["gap_choice"],
        )
    except (OSError, ValueError) as error:
        st.session_state["studio_action_error"] = str(error)
        return
    merged = {visual_id: dict(position) for visual_id, position in baseline.items()}
    merged.update(positions)
    _set_editor_state(
        canvas_key,
        selected_widget_key,
        first_visual_id,
        merged,
    )
    st.session_state.pop("studio_action_error", None)


def _apply_alignment(
    canvas_key: str,
    selected_widget_key: str,
    operation: str,
    page_width: int,
    page_height: int,
) -> None:
    state = st.session_state.get(canvas_key, {})
    editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
    positions = editor_state.get("positions", {}) if isinstance(editor_state, dict) else {}
    selected_ids = editor_state.get("selected_ids", []) if isinstance(editor_state, dict) else []
    try:
        aligned = align_visual_positions(
            positions,
            selected_ids,
            operation,
            page_width,
            page_height,
        )
    except (ValueError, KeyError) as error:
        st.session_state["studio_action_error"] = str(error)
        return
    selected_id = editor_state.get("selected_id")
    _set_editor_state(canvas_key, selected_widget_key, selected_id, aligned)
    state = st.session_state.get(canvas_key, {})
    if isinstance(state, dict) and isinstance(state.get("editor_state"), dict):
        state["editor_state"]["selected_ids"] = selected_ids
        st.session_state[canvas_key] = state
    st.session_state.pop("studio_action_error", None)


def _apply_distribution(
    canvas_key: str,
    selected_widget_key: str,
    axis: str,
) -> None:
    state = st.session_state.get(canvas_key, {})
    editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
    positions = editor_state.get("positions", {}) if isinstance(editor_state, dict) else {}
    selected_ids = editor_state.get("selected_ids", []) if isinstance(editor_state, dict) else []
    try:
        distributed = distribute_visual_positions(positions, selected_ids, axis)
    except (ValueError, KeyError) as error:
        st.session_state["studio_action_error"] = str(error)
        return
    selected_id = editor_state.get("selected_id")
    _set_editor_state(canvas_key, selected_widget_key, selected_id, distributed)
    state = st.session_state.get(canvas_key, {})
    if isinstance(state, dict) and isinstance(state.get("editor_state"), dict):
        state["editor_state"]["selected_ids"] = selected_ids
        st.session_state[canvas_key] = state
    st.session_state.pop("studio_action_error", None)


def _match_sizes(
    canvas_key: str,
    selected_widget_key: str,
    mode: str,
) -> None:
    state = st.session_state.get(canvas_key, {})
    editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
    positions = editor_state.get("positions", {}) if isinstance(editor_state, dict) else {}
    selected_ids = editor_state.get("selected_ids", []) if isinstance(editor_state, dict) else []
    try:
        matched = match_visual_sizes(positions, selected_ids, mode)
    except (ValueError, KeyError) as error:
        st.session_state["studio_action_error"] = str(error)
        return
    selected_id = editor_state.get("selected_id")
    _set_editor_state(canvas_key, selected_widget_key, selected_id, matched)
    state = st.session_state.get(canvas_key, {})
    if isinstance(state, dict) and isinstance(state.get("editor_state"), dict):
        state["editor_state"]["selected_ids"] = selected_ids
        st.session_state[canvas_key] = state
    st.session_state.pop("studio_action_error", None)


def _import_all_pages(
    report_dir: Path,
    pages: list[dict[str, Any]],
    baseline_by_page: dict[str, dict[str, dict[str, int | float]]],
    active_page_id: str,
    active_selected_key: str,
) -> None:
    uploaded_file = st.session_state.get(_LAYOUT_UPLOAD_KEY)
    if uploaded_file is None:
        st.session_state["layout_import_error"] = "Selecione um arquivo JSON para importar."
        return
    try:
        imported_positions = parse_layout_document(
            uploaded_file.getvalue(),
            pages,
            baseline_by_page,
        )
    except (OSError, ValueError) as error:
        st.session_state["layout_import_error"] = str(error)
        st.session_state.pop("layout_import_success", None)
        return

    for page in pages:
        page_id = page["id"]
        canvas_key = _canvas_key_for_page(report_dir, page_id)
        state = st.session_state.get(canvas_key, {})
        editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
        selected_id = (
            editor_state.get("selected_id")
            if isinstance(editor_state, dict)
            else None
        )
        if not isinstance(selected_id, str) or selected_id not in imported_positions[page_id]:
            selected_id = page["visuals"][0]["id"] if page["visuals"] else None
        st.session_state[canvas_key] = {
            "editor_state": {
                "selected_id": selected_id,
                "positions": imported_positions[page_id],
            }
        }
        st.session_state[f"{canvas_key}_baseline_signature"] = _signature(
            baseline_by_page[page_id]
        )

    active_canvas_key = _canvas_key_for_page(report_dir, active_page_id)
    _sync_inspector(active_canvas_key, active_selected_key)
    st.session_state["layout_import_success"] = (
        f"Layout importado como rascunho para {len(pages)} página(s). "
        "Revise e salve quando estiver pronto."
    )
    st.session_state.pop("layout_import_error", None)


def _font_stack(font_name: str) -> str:
    if "Georgia" in font_name:
        return "Georgia, 'Times New Roman', serif"
    return "'Segoe UI', system-ui, -apple-system, Arial, sans-serif"


def _esc(value: Any) -> str:
    import html as _html

    return _html.escape(str(value), quote=True)


def _concept_card_html(key: str, selected: bool) -> str:
    """Cartão pré-pronto do conceito: cor, letra, cartão e barras."""
    c = CONCEPTS[key]
    p, s, i = c["principal"], c["secundaria"], c["impacto"]
    title_font = _font_stack(c.get("title_font", "Segoe UI Semibold"))
    number_font = _font_stack(c.get("number_font", "Segoe UI Bold"))
    bars = "".join(
        f'<span style="flex:1;height:{h}%;background:{color};'
        f'border-radius:4px 4px 0 0"></span>'
        for h, color in zip((42, 68, 52, 88, 63), c["colors"])
    )
    rows = "".join(
        f'<div style="display:flex;align-items:center;gap:.5rem;'
        f'font-size:.78rem;color:{c["foreground"]}">'
        f'<span style="width:.85rem;height:.85rem;border-radius:.28rem;'
        f'background:{part["color"]};border:1px solid rgba(128,128,128,.45);'
        f'flex:none"></span>'
        f'<span style="flex:1;white-space:nowrap;overflow:hidden;'
        f'text-overflow:ellipsis">{_esc(part["name"])}</span>'
        f'<strong>{part["pct"]}%</strong></div>'
        for part in (p, s, i)
    )
    outline = f'3px solid {i["color"]}' if selected else "1px solid rgba(128,128,128,.35)"
    return f"""
    <div style="background:{p['color']};border:{outline};border-radius:18px;
      padding:1.05rem 1.1rem 1rem;min-height:356px;box-sizing:border-box;
      font-family:{_font_stack('Segoe UI')}">
      <div style="color:{i['color']};font-size:.68rem;font-weight:800;
        letter-spacing:.22em">CONCEITO · 60 30 10</div>
      <div style="color:{c['foreground']};font-family:{title_font};
        font-size:1.85rem;line-height:1.12;margin:.3rem 0 .25rem">{_esc(c['label'])}</div>
      <div style="color:{c['muted']};font-size:.82rem;line-height:1.35;
        min-height:2.2rem">{_esc(c['tagline'])}</div>
      <div style="display:flex;height:10px;border-radius:999px;overflow:hidden;
        margin:.65rem 0 .6rem">
        <span style="width:60%;background:{p['color']};box-shadow:inset 0 0 0 1px rgba(128,128,128,.4)"></span>
        <span style="width:30%;background:{s['color']}"></span>
        <span style="width:10%;background:{i['color']}"></span>
      </div>
      <div style="display:grid;gap:.32rem">{rows}</div>
      <div style="background:{c['surface']};border:1px solid {c['border_color']};
        border-radius:{c.get('radius', 14)}px;padding:.75rem .85rem .65rem;margin-top:.8rem">
        <div style="color:{c['card_muted']};font-size:.62rem;font-weight:700;
          letter-spacing:.2em">TOTAL MERCADORIA</div>
        <div style="display:flex;align-items:flex-end;gap:1rem">
          <div style="color:{c['card_foreground']};font-family:{number_font};
            font-size:1.28rem;font-weight:700;line-height:1.15;white-space:nowrap">R$ 4,82 mi</div>
          <div style="flex:1;display:flex;align-items:flex-end;gap:5px;height:38px">{bars}</div>
        </div>
        <div style="width:64px;height:5px;border-radius:999px;background:{i['color']};
          margin-top:.45rem"></div>
      </div>
    </div>
    """


def _mini_viz_html(concept: dict[str, Any], visual: dict[str, Any], index: int) -> str:
    """Prévia do elemento já calibrado, igual ao que é gravado.

    Filtro: item selecionado é pílula na cor de impacto. Cartão:
    número grande + rótulo + barrinha de impacto. Pizza: fatias nos
    dataColors com legenda. Barras/colunas: série na cor de impacto
    (1ª dataColor), eixo e grade discretos, rótulo de dados.
    """
    colors = concept["colors"]
    accent = concept["impacto"]["color"]
    vtype = str(visual.get("type", ""))
    if "Slicer" in vtype or visual.get("category") == "filter":
        # texto legível sobre o impacto, mesma regra do tema gravado
        r, g, b = (int(accent[i:i + 2], 16) / 255 for i in (1, 3, 5))
        on_accent = "#14181F" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 else "#FFFFFF"
        chips = (
            f'<span style="background:{accent};color:{on_accent};'
            f'border:1.5px solid {accent};border-radius:999px;'
            f'padding:.05rem .55rem;font-size:.64rem;font-weight:700;'
            f'line-height:1.5">Selecionado</span>'
        ) + "".join(
            f'<span style="border:1.5px solid {concept["border_color"]};'
            f'color:{concept["card_foreground"]};border-radius:999px;'
            f'padding:.05rem .5rem;font-size:.64rem;line-height:1.5">Opção</span>'
            for _ in range(2)
        )
        return (
            f'<div style="display:flex;gap:.35rem;flex-wrap:wrap;'
            f'margin-top:.35rem">{chips}</div>'
        )
    if "card" in vtype.lower() or visual.get("category") == "card":
        values = ("R$ 4,82 mi", "1.284", "92,4%", "R$ 312 mil")
        return (
            f'<div style="color:{concept["card_foreground"]};'
            f'font-family:{_font_stack(concept.get("number_font", "Segoe UI Bold"))};'
            f'font-size:clamp(.95rem,2vw,1.65rem);font-weight:700;margin-top:.3rem">'
            f'{values[index % len(values)]}</div>'
            f'<div style="color:{concept["card_muted"]};font-size:.62rem;'
            f'font-weight:700;letter-spacing:.18em;margin-top:.15rem">'
            f'VALOR DO PERÍODO</div>'
            f'<div style="width:64px;height:5px;border-radius:999px;'
            f'background:{accent};margin-top:.4rem"></div>'
        )
    if "pie" in vtype.lower() or "donut" in vtype.lower():
        stops = ", ".join(
            f"{colors[j % len(colors)]} {a}% {b}%"
            for j, (a, b) in enumerate(((0, 42), (42, 68), (68, 86), (86, 100)))
        )
        legend = "".join(
            f'<div style="display:flex;align-items:center;gap:.35rem;'
            f'font-size:.62rem;color:{concept["card_foreground"]}">'
            f'<span style="width:.55rem;height:.55rem;border-radius:.18rem;'
            f'background:{colors[j % len(colors)]};flex:none"></span>'
            f'Categoria {j + 1} · {pct}%</div>'
            for j, pct in enumerate((42, 26, 18, 14))
        )
        return (
            f'<div style="display:flex;align-items:center;gap:.8rem;'
            f'margin-top:.5rem">'
            f'<div style="width:min(42%,6.5rem);aspect-ratio:1;border-radius:50%;'
            f'flex:none;background:conic-gradient({stops});'
            f'-webkit-mask:radial-gradient(circle,transparent 54%,#000 55%);'
            f'mask:radial-gradient(circle,transparent 54%,#000 55%)"></div>'
            f'<div style="display:grid;gap:.28rem">{legend}</div></div>'
        )
    # Barras/colunas: série única na cor de impacto, como no Desktop
    # (dataColors[0]); grade e eixo discretos, rótulo no topo.
    heights = (42, 68, 52, 88, 63, 95)
    bars = "".join(
        f'<span style="flex:1;height:{h}%;background:{accent};'
        f'opacity:{0.55 + h / 220:.2f};border-radius:5px 5px 0 0"></span>'
        for h in heights
    )
    return (
        f'<div style="position:relative;height:62%;margin-top:.7rem;'
        f'padding:0 .2rem;border-bottom:1.5px solid {concept["card_muted"]};'
        f'background:repeating-linear-gradient(to top,transparent 0,'
        f'transparent 24%,{concept["card_muted"]}33 24%,'
        f'{concept["card_muted"]}33 calc(24% + 1px))">'
        f'<div style="display:flex;align-items:flex-end;gap:6px;'
        f'height:100%">{bars}</div></div>'
        f'<div style="display:flex;justify-content:space-between;'
        f'font-size:.58rem;color:{concept["card_muted"]};margin-top:.25rem">'
        f'<span>Jan</span><span>Mar</span><span>Mai</span><span>Jul</span></div>'
    )


def _concept_preview_html(
    key: str,
    page: dict[str, Any],
    visuals: list[dict[str, Any]],
    positions: dict[str, Any],
    page_width: float,
    page_height: float,
) -> str:
    """Prévia completa do conceito no layout aberto, antes de gravar."""
    c = CONCEPTS[key]
    title_font = _font_stack(c.get("title_font", "Segoe UI Semibold"))
    blocks = []
    card_index = 0
    for index, visual in enumerate(visuals):
        pos = positions.get(visual["id"]) or visual["position"]
        left = float(pos["x"]) / page_width * 100
        top = float(pos["y"]) / page_height * 100
        width = float(pos["width"]) / page_width * 100
        height = float(pos["height"]) / page_height * 100
        label = _esc(str(visual["label"]).upper())
        blocks.append(
            f'<div style="position:absolute;left:{left:.2f}%;top:{top:.2f}%;'
            f'width:{width:.2f}%;height:{height:.2f}%;box-sizing:border-box;'
            f'background:{c["surface"]};border:1.5px solid {c["border_color"]};'
            f'border-radius:{c.get("radius", 14)}px;padding:.65rem .8rem;'
            f'overflow:hidden">'
            f'<div style="color:{c["title_color"]};font-family:{title_font};'
            f'font-size:.68rem;font-weight:700;letter-spacing:.16em;'
            f'white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{label}</div>'
            f'{_mini_viz_html(c, visual, card_index if visual.get("category") == "card" else index)}</div>'
        )
        if visual.get("category") == "card":
            card_index += 1
    return f"""
    <div style="background:{c['principal']['color']};border-radius:20px;
      padding:1.4rem 1.6rem 1.2rem;font-family:{_font_stack('Segoe UI')};
      border:1px solid rgba(128,128,128,.35)">
      <div style="color:{c['impacto']['color']};font-size:.7rem;font-weight:800;
        letter-spacing:.24em">PRÉVIA · {_esc(c['label'].upper())} · 60 30 10</div>
      <div style="color:{c['foreground']};font-family:{title_font};
        font-size:2.3rem;line-height:1.12;margin:.35rem 0 .2rem">{_esc(page['name'])}</div>
      <div style="color:{c['muted']};font-size:.92rem;margin-bottom:1rem">
        {_esc(c['tagline'])} Valores de exemplo, só para ver a cara.</div>
      <div style="position:relative;width:100%;
        aspect-ratio:{page_width} / {page_height}">{''.join(blocks)}</div>
    </div>
    """


def _select_concept(key: str) -> None:
    st.session_state["concept_selected"] = key
    st.session_state["palette_choice"] = key
    st.session_state["accent_choice"] = CONCEPTS[key]["accent"]
    st.session_state["pattern_choice"] = (
        "neon_grid" if key == "cyberpunk_neon" else "limpo"
    )


def _apply_concept(
    report_dir: Path, key: str, backup_enabled: bool, title: str
) -> None:
    try:
        backup_path = create_backup(report_dir) if backup_enabled else None
        message = apply_appearance(
            report_dir,
            key,
            "neon_grid" if key == "cyberpunk_neon" else "limpo",
            CONCEPTS[key]["accent"],
            title,
        )
    except (OSError, ValueError) as error:
        st.session_state["studio_action_error"] = (
            f"Não foi possível aplicar o conceito: {error}"
        )
    else:
        st.session_state["concept_applied"] = (
            f"{message} Backup: {backup_path}" if backup_path else message
        )



st.set_page_config(page_title="Layout BI Studio", layout="wide")
st.markdown(
    """
    <style>
      .stApp {
        background:
          radial-gradient(circle at 12% -10%, rgba(255,43,214,.20), transparent 34rem),
          radial-gradient(circle at 92% 0%, rgba(0,245,255,.16), transparent 30rem),
          linear-gradient(160deg, #090B14 0%, #0D1020 55%, #120A24 100%);
      }
      .block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1500px; }
      [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #10142A 0%, #0B0E1D 100%);
        border-right: 1px solid rgba(0,245,255,.35);
      }
      [data-testid="stSidebar"] h2 { color: #00F5FF; letter-spacing: .02em; }
      h1, h2, h3 { letter-spacing: -.01em; }
      div[data-testid="stMetric"] {
        background: rgba(21,26,45,.85); border: 1px solid rgba(0,245,255,.35);
        border-radius: .8rem; padding: .55rem .8rem;
      }
      div[data-testid="stMetricValue"] { color: #00F5FF; }
      .stButton > button, .stDownloadButton > button {
        border-radius: .65rem; border: 1px solid rgba(0,245,255,.45);
        font-weight: 650; transition: box-shadow .15s ease, transform .15s ease;
      }
      .stButton > button:hover, .stDownloadButton > button:hover {
        box-shadow: 0 0 14px rgba(0,245,255,.45); transform: translateY(-1px);
      }
      .stButton > button[kind="primary"] {
        background: linear-gradient(90deg, #00C2FF, #FF2BD6); color: #FFFFFF; border: 0;
      }
      div[data-testid="stExpander"] {
        background: rgba(21,26,45,.55); border: 1px solid rgba(122,140,255,.28);
        border-radius: .8rem;
      }
      .studio-hero { margin-bottom: .4rem; }
      .studio-hero .kicker {
        color: #FF2BD6; font-size: .78rem; font-weight: 800;
        letter-spacing: .22em; text-transform: uppercase;
      }
      .studio-hero h1 {
        margin: .1rem 0 .25rem; font-size: 2.6rem; line-height: 1.05;
        background: linear-gradient(90deg, #F4F7FF 20%, #00F5FF 62%, #FF2BD6 100%);
        -webkit-background-clip: text; background-clip: text; color: transparent;
      }
      .studio-hero p { color: #B9C2E4; margin: 0; font-size: 1rem; }
      .studio-swatches { display: flex; gap: .45rem; align-items: center; margin: .35rem 0 .2rem; }
      .studio-swatches span {
        width: 1.55rem; height: 1.55rem; border-radius: .45rem;
        border: 1px solid rgba(255,255,255,.35); box-shadow: 0 0 10px rgba(0,245,255,.25);
      }
      .studio-swatches small { color: #9AA6CF; margin-left: .35rem; }
      .studio-selected {
        background: rgba(21,26,45,.9); border: 1px solid rgba(255,43,214,.55);
        border-left: 5px solid #FF2BD6; border-radius: .8rem;
        padding: .7rem .95rem; margin: .3rem 0 .8rem; color: #F4F7FF;
      }
      .studio-selected small { color: #9AA6CF; }
    </style>
    <div class="studio-hero">
      <div class="kicker">Power BI · PBIP / PBIR</div>
      <h1>Layout BI Studio</h1>
      <p>Arraste os quadros, ajuste cor e contorno, e salve somente quando estiver pronto.
      Nada é gravado no projeto antes de você clicar em salvar.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Projeto Power BI")
    default_pbip = default_pbip_path()
    if "pbip_path" not in st.session_state:
        st.session_state["pbip_path"] = str(default_pbip)
    st.text_input("Arquivo do projeto (.pbip)", key="pbip_path")
    st.button(
        "Procurar arquivo...",
        on_click=lambda: st.session_state.update(
            {"pbip_path": choose_pbip_file() or st.session_state["pbip_path"]}
        ),
    )
    backup_enabled = st.checkbox("Criar backup ZIP antes de gravar", value=True)
    st.caption("As alterações no canvas ficam em rascunho até você salvar.")
    st.divider()
    st.markdown("**Como funciona**")
    st.caption(
        "1. Abra o projeto .pbip  ·  2. Arraste os quadros  ·  "
        "3. Salve as posições ou aplique tema e fundo  ·  "
        "4. Reabra no Power BI Desktop para conferir."
    )

try:
    report_dir = resolve_pbip_report(st.session_state["pbip_path"])
    pages = project_summary(report_dir)
except (OSError, ValueError, json.JSONDecodeError) as error:
    st.error(f"Não foi possível abrir o projeto: {error}")
    st.stop()

page_by_id = {page["id"]: page for page in pages}
page_ids = list(page_by_id)
page_id = st.selectbox(
    "Página do relatório",
    options=page_ids,
    format_func=lambda value: (
        f"{page_by_id[value]['name']} · {page_by_id[value]['visual_count']} visuais"
    ),
)
page = page_by_id[page_id]
visuals = page["visuals"]
page_width = page.get("width", CANVAS_WIDTH)
page_height = page.get("height", CANVAS_HEIGHT)
try:
    baseline_by_page = {
        current_page["id"]: _position_map(
            current_page["visuals"],
            current_page["width"],
            current_page["height"],
        )
        for current_page in pages
    }
except (TypeError, ValueError) as error:
    st.error(f"Não foi possível ler as posições do relatório: {error}")
    st.stop()

canvas_key = _canvas_key_for_page(report_dir, page_id)
selected_widget_key = f"{canvas_key}_selected"
drafts_by_page: dict[str, dict[str, dict[str, int | float]]] = {}
selected_by_page: dict[str, str | None] = {}
changed_pages: list[str] = []
for current_page in pages:
    current_page_id = current_page["id"]
    current_canvas_key = _canvas_key_for_page(report_dir, current_page_id)
    selected_for_page, draft_for_page, changed_on_disk = _canvas_state(
        current_canvas_key,
        current_page["visuals"],
        baseline_by_page[current_page_id],
    )
    drafts_by_page[current_page_id] = draft_for_page
    selected_by_page[current_page_id] = selected_for_page
    if changed_on_disk:
        changed_pages.append(current_page_id)

baseline = baseline_by_page[page_id]
selected_id = selected_by_page[page_id]
draft_positions = drafts_by_page[page_id]
if selected_id is not None:
    _sync_inspector(canvas_key, selected_widget_key)
if changed_pages:
    changed_names = ", ".join(page_by_id[changed_id]["name"] for changed_id in changed_pages)
    st.warning(
        "As posições foram alteradas fora do Studio nas páginas "
        f"{changed_names}. Os rascunhos locais correspondentes foram descartados."
    )

toolbar = st.columns([1.1, 1.1, 1, 1])
with toolbar[0]:
    layout_choice = st.selectbox(
        "Arrumação da página",
        options=_LAYOUT_OPTIONS,
        format_func=lambda value: LAYOUTS[value],
        key="layout_choice",
    )
with toolbar[1]:
    pattern_choice = st.selectbox(
        "Fundo da página",
        options=_PATTERN_OPTIONS,
        index=_PATTERN_OPTIONS.index("neon_grid"),
        format_func=lambda value: PATTERNS[value],
        key="pattern_choice",
    )
with toolbar[2]:
    palette_choice = st.selectbox(
        "Paleta de cores",
        options=_PALETTE_OPTIONS,
        format_func=lambda value: PALETTES[value]["label"],
        key="palette_choice",
        on_change=_sync_palette_accent,
    )
with toolbar[3]:
    st.metric("Tamanho da página", f"{page_width} × {page_height}")

_swatches = "".join(
    f'<span style="background:{color}"></span>'
    for color in PALETTES[palette_choice]["colors"]
)
st.markdown(
    f'<div class="studio-swatches">{_swatches}'
    f'<small>{PALETTES[palette_choice]["label"]} · '
    f'{len(visuals)} quadro(s) nesta página · {len(pages)} página(s) no projeto</small></div>',
    unsafe_allow_html=True,
)

st.subheader("Conceitos prontos · 60 30 10")
st.caption(
    "Clique num conceito e veja a prévia no seu layout. Já vem 90% pronto: "
    "cor, fundo, cartão, barras, título e letra combinando. "
    "Você não precisa escolher cor nenhuma; alterar depois é opcional."
)
_concept_keys = list(CONCEPTS)
for _row_start in range(0, len(_concept_keys), 5):
    _columns = st.columns(5)
    for _column, _key in zip(_columns, _concept_keys[_row_start:_row_start + 5]):
        with _column:
            st.markdown(
                _concept_card_html(
                    _key,
                    st.session_state.get("concept_selected") == _key,
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "✓ Prévia aberta"
                if st.session_state.get("concept_selected") == _key
                else "Ver prévia",
                key=f"concept_preview_{_key}",
                type=(
                    "primary"
                    if st.session_state.get("concept_selected") == _key
                    else "secondary"
                ),
                use_container_width=True,
                on_click=_select_concept,
                args=(_key,),
            )

_concept_applied = st.session_state.pop("concept_applied", None)
if _concept_applied:
    st.success(_concept_applied)
_selected_concept = st.session_state.get("concept_selected")
if _selected_concept in CONCEPTS:
    st.markdown(
        _concept_preview_html(
            _selected_concept,
            page,
            visuals,
            draft_positions,
            page_width,
            page_height,
        ),
        unsafe_allow_html=True,
    )
    _apply_columns = st.columns([1, 2])
    with _apply_columns[0]:
        st.button(
            f"Aplicar conceito {CONCEPTS[_selected_concept]['label']}",
            key="apply_concept",
            type="primary",
            use_container_width=True,
            on_click=_apply_concept,
            args=(
                report_dir,
                _selected_concept,
                backup_enabled,
                page["name"],
            ),
            help=(
                "Grava tema, fundo e fundo/contorno/título de cada quadro "
                "no projeto, com backup ZIP. Não altera posições."
            ),
        )
    with _apply_columns[1]:
        st.caption(
            "Aplicar grava no projeto e aparece ao reabrir no Power BI Desktop. "
            "A prévia usa valores de exemplo e aproxima a fonte com a do seu "
            "computador; no tema gravado vai fonte que o Power BI tem "
            f"({CONCEPTS[_selected_concept].get('title_font', 'Segoe UI Semibold')} "
            "no título, Segoe UI no resto)."
        )

with st.expander("Ajustes de organização e aparência"):
    settings = st.columns(4)
    with settings[0]:
        st.number_input(
            "Margem (px)",
            min_value=0,
            max_value=max(min(page_width, page_height) // 2 - 1, 0),
            value=min(24, max(min(page_width, page_height) // 2 - 1, 0)),
            key="margin_choice",
        )
    with settings[1]:
        st.number_input(
            "Espaçamento (px)",
            min_value=0,
            max_value=max(min(page_width, page_height) // 2, 0),
            value=min(14, max(min(page_width, page_height) // 2, 0)),
            key="gap_choice",
        )
    with settings[2]:
        accent_color = st.color_picker(
            "Cor de destaque",
            value=PALETTES[palette_choice]["accent"],
            key="accent_choice",
        )
    with settings[3]:
        report_title = st.text_input(
            "Título do relatório",
            value=page["name"],
            max_chars=80,
            key=f"title_{hashlib.sha256(str(report_dir).encode()).hexdigest()[:10]}",
        )

first_visual_id = visuals[0]["id"] if visuals else None
actions = st.columns([1, 1, 2])
with actions[0]:
    st.button(
        "Organizar automaticamente",
        type="primary",
        disabled=not visuals,
        on_click=_auto_arrange,
        args=(
            report_dir,
            page_id,
            canvas_key,
            selected_widget_key,
            first_visual_id,
            baseline,
        ),
        help="Organiza os visuais da página com o preset selecionado; ainda não grava no PBIR.",
    )
with actions[1]:
    st.button(
        "Descartar rascunho",
        disabled=not visuals,
        on_click=_reset_page,
        args=(canvas_key, selected_widget_key, first_visual_id, baseline),
        help="Restaura as posições que estão atualmente no arquivo PBIR.",
    )
with actions[2]:
    st.caption(
        "Arraste os visuais para mover; use a alça no canto inferior direito para redimensionar."
    )

action_error = st.session_state.pop("studio_action_error", None)
if action_error:
    st.error(action_error)

palette = dict(PALETTES[palette_choice])
palette["accent"] = accent_color
canvas_objects = [
    {
        "id": visual["id"],
        "label": visual["label"],
        "type": visual["type"],
        "kind": visual["category"],
        "position": visual["position"],
    }
    for visual in visuals
]
layout_canvas(
    page_title=page["name"],
    page_width=page_width,
    page_height=page_height,
    objects=canvas_objects,
    palette=palette,
    pattern=pattern_choice,
    key=canvas_key,
    on_editor_state_change=lambda: _sync_inspector(
        canvas_key,
        selected_widget_key,
    ),
)

state = st.session_state.get(canvas_key, {})
editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
selected_id = editor_state.get("selected_id") if isinstance(editor_state, dict) else None
selected_ids = editor_state.get("selected_ids") if isinstance(editor_state, dict) else None
if not isinstance(selected_ids, list):
    selected_ids = [selected_id] if selected_id in draft_positions else []
selected_ids = [visual_id for visual_id in selected_ids if visual_id in draft_positions]
draft_positions = (
    editor_state.get("positions", {})
    if isinstance(editor_state, dict)
    else {}
)
drafts_by_page[page_id] = draft_positions
visual_by_id = {visual["id"]: visual for visual in visuals}

with st.expander("Selecionar vários, alinhar e distribuir", expanded=True):
    st.multiselect(
        "Objetos selecionados",
        options=[visual["id"] for visual in visuals],
        default=selected_ids,
        format_func=lambda value: (
            f"{visual_by_id[value]['label']} · {_visual_type_label(visual_by_id[value]['type'])}"
        ),
        key=f"{canvas_key}_multi",
        on_change=_set_multi_selection,
        args=(canvas_key, selected_widget_key),
        help="Use Ctrl/Cmd + clique no canvas ou selecione vários objetos aqui.",
    )
    alignment = st.columns(6)
    alignment_actions = (
        ("Esquerda", "left"),
        ("Centro X", "center_h"),
        ("Direita", "right"),
        ("Topo", "top"),
        ("Centro Y", "center_v"),
        ("Base", "bottom"),
    )
    for column, (label, operation) in zip(alignment, alignment_actions):
        with column:
            st.button(
                label,
                key=f"{canvas_key}_align_{operation}",
                disabled=len(selected_ids) < 2,
                on_click=_apply_alignment,
                args=(canvas_key, selected_widget_key, operation, page_width, page_height),
            )
    sizing = st.columns(5)
    with sizing[0]:
        st.button(
            "Distribuir X",
            key=f"{canvas_key}_dist_h",
            disabled=len(selected_ids) < 3,
            on_click=_apply_distribution,
            args=(canvas_key, selected_widget_key, "horizontal"),
        )
    with sizing[1]:
        st.button(
            "Distribuir Y",
            key=f"{canvas_key}_dist_v",
            disabled=len(selected_ids) < 3,
            on_click=_apply_distribution,
            args=(canvas_key, selected_widget_key, "vertical"),
        )
    with sizing[2]:
        st.button(
            "Igualar largura",
            key=f"{canvas_key}_size_w",
            disabled=len(selected_ids) < 2,
            on_click=_match_sizes,
            args=(canvas_key, selected_widget_key, "width"),
        )
    with sizing[3]:
        st.button(
            "Igualar altura",
            key=f"{canvas_key}_size_h",
            disabled=len(selected_ids) < 2,
            on_click=_match_sizes,
            args=(canvas_key, selected_widget_key, "height"),
        )
    with sizing[4]:
        st.button(
            "Igualar ambos",
            key=f"{canvas_key}_size_both",
            disabled=len(selected_ids) < 2,
            on_click=_match_sizes,
            args=(canvas_key, selected_widget_key, "both"),
        )

if selected_id in visual_by_id:
    st.subheader("Quadro selecionado")
    _selected = visual_by_id[selected_id]
    _pos = draft_positions[selected_id]
    st.markdown(
        f'<div class="studio-selected"><strong>{_selected["label"]}</strong> · '
        f'{_visual_type_label(_selected["type"])}<br>'
        f'<small>Posição X {int(_pos["x"])} · Y {int(_pos["y"])} · '
        f'{int(_pos["width"])} × {int(_pos["height"])} px · '
        f'{len(selected_ids)} selecionado(s)</small></div>',
        unsafe_allow_html=True,
    )
    st.selectbox(
        "Visual",
        options=[visual["id"] for visual in visuals],
        format_func=lambda value: (
            f"{visual_by_id[value]['label']} · {_visual_type_label(visual_by_id[value]['type'])}"
        ),
        key=selected_widget_key,
        on_change=_select_visual,
        args=(canvas_key, selected_widget_key),
    )
    selected_position = draft_positions[selected_id]
    coordinates = st.columns(4)
    coordinate_labels = {
        "x": "X",
        "y": "Y",
        "width": "Largura",
        "height": "Altura",
    }
    for index, field in enumerate(_POSITION_FIELDS):
        minimum = 1 if field in ("width", "height") else 0
        if field == "x":
            maximum = page_width - selected_position["width"]
        elif field == "y":
            maximum = page_height - selected_position["height"]
        elif field == "width":
            maximum = page_width - selected_position["x"]
        else:
            maximum = page_height - selected_position["y"]
        widget_key = _position_widget_key(canvas_key, selected_id, field)
        with coordinates[index]:
            st.number_input(
                coordinate_labels[field] + " (px)",
                min_value=float(minimum),
                max_value=float(maximum),
                step=1.0,
                format="%.0f",
                key=widget_key,
                on_change=_change_position,
                args=(canvas_key, selected_id, field, widget_key),
            )

changed_positions = {
    visual_id: position
    for visual_id, position in draft_positions.items()
    if visual_id in baseline and position != baseline[visual_id]
}
changed_positions_by_page = {
    current_page_id: {
        visual_id: position
        for visual_id, position in drafts_by_page[current_page_id].items()
        if position != baseline_by_page[current_page_id][visual_id]
    }
    for current_page_id in drafts_by_page
    if any(
        position != baseline_by_page[current_page_id][visual_id]
        for visual_id, position in drafts_by_page[current_page_id].items()
    )
}
st.divider()
save_columns = st.columns([1, 1.4, 1, 1.6])
with save_columns[0]:
    if st.button(
        "Salvar posições desta página",
        type="primary",
        disabled=not changed_positions,
        help="Grava somente X, Y, largura e altura dos visuais desta página.",
    ):
        try:
            if backup_enabled:
                backup_path = create_backup(report_dir)
            else:
                backup_path = None
            updated_count = save_page_visual_positions(
                report_dir,
                page_id,
                changed_positions,
            )
        except (OSError, ValueError) as error:
            st.error(f"Não foi possível salvar as posições: {error}")
        else:
            st.session_state[f"{canvas_key}_baseline_signature"] = _signature(
                draft_positions
            )
            if backup_path:
                st.success(
                    f"{updated_count} visual(is) atualizado(s). Backup: {backup_path}"
                )
            else:
                st.success(f"{updated_count} visual(is) atualizado(s) no PBIR.")
            st.rerun()

with save_columns[1]:
    if st.button(
        "Salvar todas as páginas",
        key="save_all_positions",
        disabled=not changed_positions_by_page,
        help="Grava as páginas com alterações no rascunho e cria um único backup ZIP.",
    ):
        try:
            if backup_enabled:
                backup_path = create_backup(report_dir)
            else:
                backup_path = None
            updated_by_page = save_pages_visual_positions(
                report_dir,
                changed_positions_by_page,
            )
        except (OSError, ValueError) as error:
            st.error(f"Não foi possível salvar todas as páginas: {error}")
        else:
            for saved_page_id in updated_by_page:
                saved_canvas_key = _canvas_key_for_page(report_dir, saved_page_id)
                st.session_state[f"{saved_canvas_key}_baseline_signature"] = _signature(
                    drafts_by_page[saved_page_id]
                )
            updated_count = sum(updated_by_page.values())
            if backup_path:
                st.success(
                    f"{updated_count} visual(is) atualizado(s) em "
                    f"{len(updated_by_page)} página(s). Backup: {backup_path}"
                )
            else:
                st.success(
                    f"{updated_count} visual(is) atualizado(s) em "
                    f"{len(updated_by_page)} página(s) no PBIR."
                )
            st.rerun()

with save_columns[2]:
    if st.button(
        "✨ Deixar o BI bonito",
        disabled=not report_title.strip(),
        help="Grava no projeto o tema, o fundo da página e fundo/contorno/título de cada quadro. É isto que aparece ao reabrir no Power BI Desktop. Não altera posições.",
    ):
        try:
            if backup_enabled:
                backup_path = create_backup(report_dir)
            else:
                backup_path = None
            message = apply_appearance(
                report_dir,
                palette_choice,
                pattern_choice,
                accent_color,
                report_title,
            )
        except (OSError, ValueError) as error:
            st.error(f"Não foi possível aplicar a aparência: {error}")
        else:
            if backup_path:
                st.success(f"{message} Backup: {backup_path}")
            else:
                st.success(message)
            st.rerun()

with save_columns[3]:
    st.caption(
        "Salve a página selecionada ou todas as páginas com rascunhos. "
        "Deixar o BI bonito grava tema, fundo e cor/contorno de cada quadro. "
        "Feche o Power BI Desktop antes de gravar para evitar conflitos."
    )

st.subheader("Levar e trazer o layout em JSON")
st.caption(
    "O JSON inclui todas as páginas e os rascunhos atuais. A importação não grava "
    "no projeto; use um dos botões de salvamento para aplicar as posições."
)
transfer_columns = st.columns([1, 1.5, 1])
layout_document = build_layout_document(
    pages,
    drafts_by_page,
    report_dir.name,
)
layout_json = json.dumps(layout_document, ensure_ascii=False, indent=2).encode("utf-8")
with transfer_columns[0]:
    st.download_button(
        "Exportar layout JSON",
        data=layout_json,
        file_name=f"{report_dir.name}_layout.json",
        mime="application/json",
        key="download_layout_json",
        on_click="ignore",
        help="Exporta as posições do rascunho de todas as páginas.",
    )
with transfer_columns[1]:
    uploaded_file = st.file_uploader(
        "Arquivo de layout (.json)",
        type=["json"],
        key=_LAYOUT_UPLOAD_KEY,
        max_upload_size=10,
        help="Importe um JSON exportado pelo Layout BI Studio para todas as páginas.",
    )
with transfer_columns[2]:
    st.button(
        "Importar como rascunho",
        key="import_layout_json",
        disabled=uploaded_file is None,
        on_click=_import_all_pages,
        args=(report_dir, pages, baseline_by_page, page_id, selected_widget_key),
    )

import_error = st.session_state.pop("layout_import_error", None)
import_success = st.session_state.pop("layout_import_success", None)
if import_error:
    st.error(f"Não foi possível importar o layout: {import_error}")
if import_success:
    st.success(import_success)
