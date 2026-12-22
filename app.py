import base64
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import streamlit as st

from interactions_workbench import (
    INTERACTION_KINDS,
    create_interaction,
    delete_interaction,
    list_interactions,
    update_interaction,
)
from dax_workbench import (
    FORMATS as DAX_FORMATS,
    build_count_up_dax,
    measure_name_for,
    page_cards,
    semantic_model_tables,
)
from layout_canvas import layout_canvas
from objects_workbench import (
    CREATABLE,
    SVG_COLOR_PRESETS,
    apply_complete_document,
    build_complete_document,
    coverage,
    create_bookmark,
    create_object,
    delete_bookmark,
    delete_object,
    duplicate_object,
    edit_bookmark,
    edit_object,
    edit_page,
    inventory,
    list_uploaded_svgs,
    parse_complete_document,
    place_svg_image,
    replace_svg_colors,
    svg_colors,
    svg_preset_mapping,
    update_uploaded_svg,
    upload_svg,
    validate_svg,
)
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
    "basicShape": "Forma",
    "listSlicer": "Filtro",
    "cardVisual": "Cartão KPI",
    "clusteredBarChart": "Gráfico de barras",
    "pageNavigator": "Índice de páginas",
    "bookmarkNavigator": "Índice de bookmarks",
    "visualGroup": "Grupo",
    "semVisualJson": "Sem visual.json (diagnóstico)",
    "visualJsonIlegivel": "visual.json ilegível",
    "semTipo": "Sem tipo (diagnóstico)",
}


def _visual_type_label(visual_type: str) -> str:
    return _VISUAL_TYPE_LABELS.get(visual_type, visual_type)


def _svg_preview_html(svg_text: str, height: int = 180) -> str:
    """Prévia do desenho colado, em fundo escuro para o neon aparecer."""
    encoded = base64.b64encode(svg_text.encode("utf-8")).decode("ascii")
    return (
        '<div style="background:#10131f;border:1px solid #2b3350;'
        'border-radius:14px;padding:14px;display:flex;'
        'align-items:center;justify-content:center;min-height:120px">'
        f'<img alt="Prévia do SVG" src="data:image/svg+xml;base64,{encoded}" '
        f'style="max-width:100%;max-height:{height}px;object-fit:contain">'
        "</div>"
    )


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
    selected_ids: list[str] | None = None,
) -> None:
    if selected_ids is None:
        selected_ids = [selected_id] if selected_id is not None else []
    selected_ids = [visual_id for visual_id in selected_ids if visual_id in positions]
    if selected_id is not None and selected_id in positions and selected_id not in selected_ids:
        selected_ids = [selected_id, *selected_ids]
    st.session_state[canvas_key] = {
        "editor_state": {
            "selected_id": selected_id,
            "selected_ids": selected_ids,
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


_CONFIG_KEYS = (
    "layout_choice",
    "pattern_choice",
    "palette_choice",
    "accent_choice",
    "margin_choice",
    "gap_choice",
)


def _config_snapshot_key(canvas_key: str) -> str:
    return f"{canvas_key}_config_baseline"


def _remember_config_baseline(canvas_key: str) -> None:
    """Guarda as configurações como estavam ao abrir a página.

    Descartar o rascunho volta para este estado, junto com as posições
    que estão no projeto. Salvar posições atualiza o retrato.
    """
    key = _config_snapshot_key(canvas_key)
    if key not in st.session_state:
        st.session_state[key] = {
            config_key: st.session_state.get(config_key)
            for config_key in _CONFIG_KEYS
        }


def _update_config_baseline(canvas_key: str) -> None:
    st.session_state[_config_snapshot_key(canvas_key)] = {
        config_key: st.session_state.get(config_key)
        for config_key in _CONFIG_KEYS
    }


def _reset_page(
    canvas_key: str,
    selected_widget_key: str,
    first_visual_id: str | None,
    baseline: dict[str, dict[str, int | float]],
) -> None:
    snapshot = st.session_state.get(_config_snapshot_key(canvas_key))
    if isinstance(snapshot, dict):
        for config_key in _CONFIG_KEYS:
            if snapshot.get(config_key) is not None:
                st.session_state[config_key] = snapshot[config_key]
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
    """Reorganiza o rascunho com as configurações atuais, sem gravar.

    É o que acontece ao mudar arrumação, fundo, margem ou espaçamento:
    a prévia responde na hora e só o salvar grava no projeto.
    """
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
    state = st.session_state.get(canvas_key, {})
    editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
    selected_id = editor_state.get("selected_id") if isinstance(editor_state, dict) else None
    selected_ids = editor_state.get("selected_ids") if isinstance(editor_state, dict) else None
    if selected_id not in merged:
        selected_id = first_visual_id
        selected_ids = None
    _set_editor_state(
        canvas_key,
        selected_widget_key,
        selected_id,
        merged,
        selected_ids if isinstance(selected_ids, list) else None,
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
    glass_extra = ""
    if c.get("glass"):
        glass_extra = f"""
<div style="display:flex;gap:.6rem;margin-top:.6rem">
<div style="flex:1.4;background:{c['header']};border-radius:16px;
padding:.55rem .7rem;color:#fff">
<div style="font-size:.55rem;letter-spacing:.18em;color:#8FA3E8;
font-weight:800">MONITOR</div>
<svg viewBox="0 0 120 34" style="width:100%;height:30px">
<polyline points="0,20 26,20 36,6 48,30 58,20 84,20 94,4 106,32 120,20"
fill="none" stroke="{c['colors'][1]}" stroke-width="2.5"/>
</svg>
<div style="font-size:.95rem;font-weight:800">98,6%</div>
</div>
<div style="flex:1;background:rgba(255,255,255,.75);
border:1px solid {c['border_color']};border-radius:16px;
display:flex;flex-direction:column;align-items:center;
justify-content:center;padding:.45rem">
<div style="width:52px;height:52px;border-radius:50%;
background:conic-gradient({c['colors'][1]} 0 85%,{c['border_color']} 85% 100%);
-webkit-mask:radial-gradient(circle,transparent 58%,#000 59%);
mask:radial-gradient(circle,transparent 58%,#000 59%)"></div>
<div style="font-weight:800;color:{c['card_foreground']};
margin-top:-38px;font-size:.8rem">85%</div>
<div style="font-size:.58rem;color:{c['card_muted']};
margin-top:22px">DEPARTAMENTOS</div>
</div>
</div>"""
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
      {glass_extra}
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
        font-size:2.3rem;line-height:1.12;margin:.35rem 0 .2rem">{
        'Welcome Back, <em style="font-family:Georgia,serif;color:'
        + c['impacto']['color'] + '">você</em>'
        if c.get("glass") else _esc(page['name'])}</div>
      <div style="color:{c['muted']};font-size:.92rem;margin-bottom:1rem">
        {_esc(c['tagline'])} Valores de exemplo, só para ver a cara.</div>
      <div style="position:relative;width:100%;
        aspect-ratio:{page_width} / {page_height}">{''.join(blocks)}</div>
    </div>
    """


def _interaction_preview_html(
    page_inventory: dict[str, Any], spec: dict[str, Any]
) -> str:
    """Prévia clicável: clicar no botão mostra/esconde como no BI."""
    page_w = float(page_inventory.get("width") or 1920)
    page_h = float(page_inventory.get("height") or 1080)
    trigger_ids = {t["id"] for t in spec.get("triggers") or []}
    initial = (spec.get("states") or [{}])[0].get("visible") or {}
    boxes = []
    for obj in page_inventory["objects"]:
        if not obj.get("document") or obj["id"] in trigger_ids:
            continue
        if any(
            isinstance(item, dict)
            and item.get("name") == "studiobi:interacao-botao"
            for item in obj["document"].get("annotations") or []
        ):
            continue
        if obj.get("parent_group"):
            continue
        pos = obj.get("position") or {}
        left = float(pos.get("x") or 0) / page_w * 100
        top = float(pos.get("y") or 0) / page_h * 100
        width = max(float(pos.get("width") or 120) / page_w * 100, 4)
        height = max(float(pos.get("height") or 60) / page_h * 100, 5)
        hidden = initial.get(obj["id"]) is False or (
            obj["id"] not in initial and obj.get("is_hidden")
        )
        boxes.append(
            f'<div data-obj="{_esc(obj["id"])}" style="position:absolute;'
            f'left:{left:.2f}%;top:{top:.2f}%;width:{width:.2f}%;'
            f'height:{height:.2f}%;box-sizing:border-box;background:#FFFFFF;'
            'border:1.5px solid #B9C6F2;border-radius:14px;padding:.55rem .7rem;'
            f'overflow:hidden;{"display:none;" if hidden else ""}">'
            f'<div style="color:#14245A;font-weight:700;font-size:.82rem">'
            f'{_esc(obj["label"])}</div>'
            f'<div style="color:#7C86AD;font-size:.72rem">'
            f'{_esc(_visual_type_label(obj["type"]))}</div></div>'
        )
    buttons = []
    for trigger in spec.get("triggers") or []:
        left = float(trigger["x"]) / page_w * 100
        top = float(trigger["y"]) / page_h * 100
        width = max(float(trigger["width"]) / page_w * 100, 5)
        height = max(float(trigger["height"]) / page_h * 100, 5)
        hidden = initial.get(trigger["id"]) is False
        buttons.append(
            f'<button data-obj="{_esc(trigger["id"])}" '
            f'data-target="{int(trigger["target"])}" '
            'style="position:absolute;'
            f'left:{left:.2f}%;top:{top:.2f}%;width:{width:.2f}%;'
            f'height:{height:.2f}%;background:#101E4A;color:#FFFFFF;'
            'border:1.5px solid #2F6BFF;border-radius:12px;'
            'font-weight:700;cursor:pointer;font-size:.9rem;'
            f'{"display:none;" if hidden else ""}">'
            f'{_esc(trigger["label"])}</button>'
        )
    states_json = json.dumps(
        [state.get("visible") or {} for state in spec.get("states") or []],
        ensure_ascii=False,
    )
    return f"""
    <div style="font-family:'Segoe UI',system-ui,sans-serif">
      <div style="display:flex;justify-content:space-between;align-items:center;
        margin-bottom:.5rem">
        <strong style="color:#F4F7FF">Prévia · {_esc(spec["name"])}</strong>
        <button id="interaction-reset" style="background:transparent;
          color:#00F5FF;border:1px solid #00F5FF;border-radius:8px;
          padding:.3rem .7rem;cursor:pointer">Voltar ao começo</button>
      </div>
      <div style="position:relative;width:100%;aspect-ratio:{page_w} / {page_h};
        background:#EEF0FA;border-radius:16px;overflow:hidden">
        {''.join(boxes)}{''.join(buttons)}
      </div>
      <p style="color:#9AA6CF;font-size:.85rem">Clique nos botões azuis:
      aparece/desaparece na hora, sem deslizar. É assim que o Power BI faz.</p>
    </div>
    <script>
      const states = {states_json};
      function applyState(index) {{
        const visible = states[index] || {{}};
        document.querySelectorAll('[data-obj]').forEach((el) => {{
          const id = el.getAttribute('data-obj');
          if (id in visible) el.style.display = visible[id] ? '' : 'none';
        }});
      }}
      document.querySelectorAll('button[data-target]').forEach((btn) => {{
        btn.addEventListener('click', () =>
          applyState(Number(btn.getAttribute('data-target'))));
      }});
      document.getElementById('interaction-reset')
        .addEventListener('click', () => applyState(0));
    </script>
    """


def _interaction_demo_html(kind: str) -> str:
    """Vídeo ilustrativo da interação: animação curta em loop.

    Mostra o que vai acontecer no BI ao escolher o tipo: o cursor
    clica no botão e o objeto aparece/desaparece NA HORA, sem
    deslizar — é assim que o Power BI faz. HTML/CSS/JS embutido,
    sem arquivo de vídeo e sem biblioteca nova.
    """
    card = (
        "background:#FFFFFF;border:1.5px solid #D9DEF5;border-radius:14px;"
        "box-shadow:0 6px 18px rgba(16,30,74,.08)"
    )
    navy_btn = (
        "background:#101E4A;color:#FFFFFF;border:1.5px solid #2F6BFF;"
        "border-radius:12px;font-weight:700"
    )
    bars = "".join(
        f'<div style="flex:1;height:{h}%;background:{color};'
        f'border-radius:5px 5px 0 0"></div>'
        for h, color in [
            (45, "#2F6BFF"), (70, "#2F6BFF"), (55, "#8B7CFF"),
            (90, "#2F6BFF"), (65, "#2FD6A3"),
        ]
    )
    chart = (
        '<div style="display:flex;align-items:flex-end;gap:7%;height:58%;'
        f'margin-top:6%">{bars}</div>'
    )
    scenes: dict[str, tuple[str, list[dict[str, Any]]]] = {
        "menu": (
            f"""
            <div id="btn-open" style="position:absolute;left:4%;top:6%;
              width:11%;height:13%;{navy_btn};display:flex;align-items:center;
              justify-content:center;font-size:1.15rem">☰</div>
            <div style="position:absolute;left:19%;top:7%;color:#14245A;
              font-weight:800;font-size:1.05rem">Página do relatório</div>
            <div style="position:absolute;left:19%;top:24%;width:36%;
              height:62%;{card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:700">Vendas</div>{chart}</div>
            <div style="position:absolute;left:60%;top:24%;width:36%;
              height:62%;{card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:700">Meta</div>{chart}</div>
            <div id="panel" style="position:absolute;left:0;top:0;width:30%;
              height:100%;background:#101E4A;display:none;padding:5% 4%;
              box-sizing:border-box">
              <div id="btn-close" style="position:absolute;right:8%;top:5%;
                color:#FFFFFF;font-weight:800;font-size:1.05rem">✕</div>
              <div style="color:#FFFFFF;font-weight:800;margin-bottom:14%">
                Menu</div>
              <div style="color:#C9D4FF;line-height:2.1;font-size:.92rem">
                ● Resumo<br>● Detalhe<br>● Meta<br>● Equipe</div>
            </div>
            """,
            [
                {"caption": "A página começa com o menu escondido.",
                 "wait": 900},
                {"move": [9, 12], "caption": "Você clica no ☰…"},
                {"click": True, "show": ["panel"], "hide": ["btn-open"],
                 "caption": "…e o menu aparece na hora. Sem deslizar.",
                 "wait": 1700},
                {"move": [26, 10], "caption": "Clica no ✕…"},
                {"click": True, "hide": ["panel"], "show": ["btn-open"],
                 "caption": "…e o menu some. É o bookmark trabalhando.",
                 "wait": 1700},
            ],
        ),
        "abas": (
            f"""
            <div style="position:absolute;left:4%;top:6%;display:flex;gap:3%;
              width:92%">
              <div id="tab-1" style="flex:1;text-align:center;padding:2.2% 0;
                {navy_btn}">Resumo</div>
              <div id="tab-2" style="flex:1;text-align:center;padding:2.2% 0;
                background:#FFFFFF;color:#14245A;border:1.5px solid #D9DEF5;
                border-radius:12px;font-weight:700">Detalhe</div>
              <div id="tab-3" style="flex:1;text-align:center;padding:2.2% 0;
                background:#FFFFFF;color:#14245A;border:1.5px solid #D9DEF5;
                border-radius:12px;font-weight:700">Meta</div>
            </div>
            <div id="panel-1" style="position:absolute;left:4%;top:26%;
              width:92%;height:64%;{card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:800">Painel do resumo</div>
              {chart}</div>
            <div id="panel-2" style="position:absolute;left:4%;top:26%;
              width:92%;height:64%;{card};padding:3% 4%;box-sizing:border-box;
              display:none">
              <div style="color:#14245A;font-weight:800">Painel do detalhe</div>
              {chart}</div>
            <div id="panel-3" style="position:absolute;left:4%;top:26%;
              width:92%;height:64%;{card};padding:3% 4%;box-sizing:border-box;
              display:none">
              <div style="color:#14245A;font-weight:800">Painel da meta</div>
              {chart}</div>
            """,
            [
                {"caption": "Uma aba aberta, os outros painéis escondidos.",
                 "wait": 900},
                {"move": [50, 12], "caption": "Você clica na aba Detalhe…"},
                {"click": True, "show": ["panel-2"], "hide": ["panel-1"],
                 "activate": "tab-2", "deactivate": ["tab-1", "tab-3"],
                 "caption": "…o painel troca na hora.", "wait": 1600},
                {"move": [82, 12], "caption": "Clica na aba Meta…"},
                {"click": True, "show": ["panel-3"], "hide": ["panel-2"],
                 "activate": "tab-3", "deactivate": ["tab-1", "tab-2"],
                 "caption": "…e troca de novo. Cada aba é um bookmark.",
                 "wait": 1600},
                {"move": [18, 12], "caption": "Volta para o Resumo."},
                {"click": True, "show": ["panel-1"], "hide": ["panel-3"],
                 "activate": "tab-1", "deactivate": ["tab-2", "tab-3"],
                 "wait": 1300},
            ],
        ),
        "acordeao": (
            f"""
            <div style="position:absolute;left:4%;top:8%;width:92%;{card};
              padding:3.5% 4%;box-sizing:border-box;color:#14245A;
              font-weight:800">Vendas do mês</div>
            <div id="acc-title" style="position:absolute;left:4%;top:30%;
              width:92%;{navy_btn};padding:3.5% 4%;box-sizing:border-box">
              <span id="acc-arrow">▸</span> Detalhes</div>
            <div id="acc-body" style="position:absolute;left:4%;top:47%;
              width:92%;height:42%;{card};padding:3% 4%;box-sizing:border-box;
              display:none">
              <div style="color:#14245A;font-weight:700">
                Conteúdo escondido</div>{chart}</div>
            <div style="position:absolute;left:4%;top:88%;width:92%;
              color:#7C86AD;font-size:.85rem">
              O resto da página continua aqui embaixo.</div>
            """,
            [
                {"caption": "O conteúdo começa escondido atrás do título.",
                 "wait": 900},
                {"move": [20, 37], "caption": "Você clica no título…"},
                {"click": True, "show": ["acc-body"],
                 "text": {"acc-arrow": "▾"},
                 "caption": "…e o conteúdo abre na hora.", "wait": 1700},
                {"move": [20, 37], "caption": "Clica de novo…"},
                {"click": True, "hide": ["acc-body"],
                 "text": {"acc-arrow": "▸"},
                 "caption": "…e fecha. Abrir e fechar, sem deslizar.",
                 "wait": 1600},
            ],
        ),
        "janela": (
            f"""
            <div style="position:absolute;left:4%;top:8%;width:44%;height:52%;
              {card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:700">Vendas</div>{chart}</div>
            <div style="position:absolute;left:52%;top:8%;width:44%;height:52%;
              {card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:700">Meta</div>{chart}</div>
            <div id="btn-open" style="position:absolute;left:32%;top:72%;
              width:36%;height:15%;{navy_btn};display:flex;align-items:center;
              justify-content:center">Abrir detalhes</div>
            <div id="shade" style="position:absolute;inset:0;
              background:rgba(16,30,74,.35);display:none"></div>
            <div id="panel" style="position:absolute;left:22%;top:16%;
              width:56%;height:68%;{card};padding:4% 5%;box-sizing:border-box;
              display:none;border:2px solid #2F6BFF">
              <div id="btn-close" style="position:absolute;right:5%;top:5%;
                color:#14245A;font-weight:800;font-size:1.05rem">✕</div>
              <div style="color:#14245A;font-weight:800;font-size:1.05rem">
                Detalhes</div>
              <div style="color:#7C86AD;font-size:.9rem;margin-top:3%">
                Janela por cima da página, sem trocar de página.</div>
              {chart}</div>
            """,
            [
                {"caption": "A página normal, com um botão de detalhes.",
                 "wait": 900},
                {"move": [50, 79], "caption": "Você clica no botão…"},
                {"click": True, "show": ["shade", "panel"],
                 "caption": "…e a janela abre por cima, na hora.",
                 "wait": 1800},
                {"move": [73, 22], "caption": "Clica no ✕…"},
                {"click": True, "hide": ["shade", "panel"],
                 "caption": "…e volta para a página. Simples assim.",
                 "wait": 1600},
            ],
        ),
        "passos": (
            f"""
            <div id="panel-1" style="position:absolute;left:4%;top:8%;
              width:92%;height:58%;{card};padding:3% 4%;box-sizing:border-box">
              <div style="color:#14245A;font-weight:800">Passo 1 · O problema</div>
              {chart}</div>
            <div id="panel-2" style="position:absolute;left:4%;top:8%;
              width:92%;height:58%;{card};padding:3% 4%;box-sizing:border-box;
              display:none">
              <div style="color:#14245A;font-weight:800">Passo 2 · A causa</div>
              {chart}</div>
            <div id="panel-3" style="position:absolute;left:4%;top:8%;
              width:92%;height:58%;{card};padding:3% 4%;box-sizing:border-box;
              display:none">
              <div style="color:#14245A;font-weight:800">Passo 3 · A solução</div>
              {chart}</div>
            <div id="btn-prev" style="position:absolute;left:4%;top:76%;
              width:26%;height:15%;background:#FFFFFF;color:#14245A;
              border:1.5px solid #D9DEF5;border-radius:12px;font-weight:700;
              display:flex;align-items:center;justify-content:center">
              ← Anterior</div>
            <div style="position:absolute;left:42%;top:80%;color:#7C86AD;
              font-weight:700"><span id="step-now">1</span> de 3</div>
            <div id="btn-next" style="position:absolute;right:4%;top:76%;
              width:26%;height:15%;{navy_btn};display:flex;align-items:center;
              justify-content:center">Próximo →</div>
            """,
            [
                {"caption": "Começa no passo 1, os outros escondidos.",
                 "wait": 900},
                {"move": [83, 83], "caption": "Você clica em Próximo…"},
                {"click": True, "show": ["panel-2"], "hide": ["panel-1"],
                 "text": {"step-now": "2"},
                 "caption": "…o passo 2 aparece. Parece animação.",
                 "wait": 1600},
                {"move": [83, 83], "caption": "Próximo de novo…"},
                {"click": True, "show": ["panel-3"], "hide": ["panel-2"],
                 "text": {"step-now": "3"},
                 "caption": "…passo 3. Um bookmark por etapa.",
                 "wait": 1600},
                {"move": [17, 83], "caption": "E Anterior volta."},
                {"click": True, "show": ["panel-2"], "hide": ["panel-3"],
                 "text": {"step-now": "2"}, "wait": 900},
                {"move": [17, 83]},
                {"click": True, "show": ["panel-1"], "hide": ["panel-2"],
                 "text": {"step-now": "1"}, "wait": 1300},
            ],
        ),
    }
    scene, steps = scenes.get(kind, scenes["menu"])
    return f"""
    <div style="font-family:'Segoe UI',system-ui,sans-serif;max-width:600px;
      margin:0 auto">
      <div id="demo-stage" style="position:relative;width:100%;
        aspect-ratio:16 / 9;background:#EEF0FA;border-radius:16px;
        overflow:hidden;border:1px solid #D9DEF5">
        {scene}
        <div id="demo-ring" style="position:absolute;width:34px;height:34px;
          border:3px solid #2F6BFF;border-radius:50%;opacity:0;
          transform:translate(-50%,-50%) scale(.4);pointer-events:none;
          z-index:9"></div>
        <svg id="demo-cursor" width="26" height="26" viewBox="0 0 24 24"
          style="position:absolute;left:70%;top:70%;z-index:10;
          transition:left .75s ease,top .75s ease;
          filter:drop-shadow(0 2px 3px rgba(16,30,74,.45))">
          <path d="M4 2 L20 12 L12.5 13.5 L16 21 L13 22.5 L9.5 15 L4 19 Z"
            fill="#101E4A" stroke="#FFFFFF" stroke-width="1.6"/>
        </svg>
      </div>
      <p id="demo-caption" style="color:#C9D4FF;font-size:.95rem;
        text-align:center;margin:.55rem 0 0;min-height:1.4em"></p>
    </div>
    <script>
      const steps = {json.dumps(steps, ensure_ascii=False)};
      const stage = document.getElementById('demo-stage');
      const cursor = document.getElementById('demo-cursor');
      const ring = document.getElementById('demo-ring');
      const caption = document.getElementById('demo-caption');
      const byId = (id) => document.getElementById(id);
      function setTab(id, active) {{
        const el = byId(id); if (!el) return;
        el.style.background = active ? '#101E4A' : '#FFFFFF';
        el.style.color = active ? '#FFFFFF' : '#14245A';
        el.style.borderColor = active ? '#2F6BFF' : '#D9DEF5';
      }}
      function runStep(index) {{
        const step = steps[index % steps.length];
        if (step.caption) caption.textContent = step.caption;
        let delay = step.wait || 850;
        if (step.move) {{
          cursor.style.left = step.move[0] + '%';
          cursor.style.top = step.move[1] + '%';
          delay = step.wait || 900;
        }}
        if (step.click) {{
          ring.style.left = cursor.style.left;
          ring.style.top = cursor.style.top;
          ring.style.transition = 'none';
          ring.style.opacity = '1';
          ring.style.transform = 'translate(-50%,-50%) scale(.4)';
          requestAnimationFrame(() => {{
            ring.style.transition = 'all .45s ease';
            ring.style.opacity = '0';
            ring.style.transform = 'translate(-50%,-50%) scale(1.5)';
          }});
          (step.show || []).forEach((id) => {{
            const el = byId(id); if (el) el.style.display = '';
          }});
          (step.hide || []).forEach((id) => {{
            const el = byId(id); if (el) el.style.display = 'none';
          }});
          Object.entries(step.text || {{}}).forEach(([id, txt]) => {{
            const el = byId(id); if (el) el.textContent = txt;
          }});
          if (step.activate) setTab(step.activate, true);
          (step.deactivate || []).forEach((id) => setTab(id, false));
        }}
        setTimeout(() => runStep(index + 1), delay);
      }}
      runStep(0);
    </script>
    """


def _count_up_preview_html(
    fmt: str, duration: float, color: str, label: str, font_size: int,
    surface: str, muted: str,
) -> str:
    """Prévia do número contando, em loop, com valor de exemplo."""
    examples = {
        "mimil": (41200000, "mi"),
        "moeda": (41200000, "moeda"),
        "percentual": (0.684, "pct"),
        "numero": (1234, "int"),
    }
    final, mode = examples.get(fmt, examples["mimil"])
    safe_label = _esc(label)
    return f"""
    <div style="font-family:'Segoe UI',system-ui,sans-serif;background:{surface};
      border:1.5px solid rgba(120,130,180,.35);border-radius:20px;
      padding:26px 20px 20px;text-align:center;max-width:420px;margin:0 auto">
      <div id="countup-value" style="color:{color};font-size:{font_size}px;
        font-weight:650;font-variant-numeric:tabular-nums;line-height:1.1">0</div>
      <div style="color:{muted};font-size:15px;margin-top:10px">{safe_label}</div>
      <div style="color:{muted};font-size:12px;margin-top:14px">
        Prévia com valor de exemplo — no BI conta até o valor real da medida.</div>
    </div>
    <script>
      const el = document.getElementById('countup-value');
      const finalValue = {final};
      const mode = '{mode}';
      const durationMs = {int(duration * 1000)};
      const fmtPt = (v, dec) => v.toLocaleString('pt-BR',
        {{minimumFractionDigits: dec, maximumFractionDigits: dec}});
      function formatValue(v) {{
        if (mode === 'pct') return fmtPt(v * 100, 1) + '%';
        if (mode === 'int') return fmtPt(Math.round(v), 0);
        const prefix = mode === 'moeda' ? 'R$ ' : '';
        if (Math.abs(finalValue) >= 1000000) return prefix + fmtPt(v / 1000000, 2) + ' Mi';
        if (Math.abs(finalValue) >= 1000) return prefix + fmtPt(v / 1000, 2) + ' Mil';
        return prefix + fmtPt(v, 0);
      }}
      function run() {{
        const start = performance.now();
        function frame(now) {{
          const t = Math.min((now - start) / durationMs, 1);
          const eased = 1 - Math.pow(1 - t, 3);
          el.textContent = formatValue(finalValue * eased);
          if (t < 1) requestAnimationFrame(frame);
          else setTimeout(run, 1600);
        }}
        requestAnimationFrame(frame);
      }}
      run();
    </script>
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
      div[data-testid="stTabs"] [data-baseweb="tab-list"] {
        gap: .6rem; border-bottom: 1px solid rgba(0,245,255,.35);
        margin-bottom: 1.1rem;
      }
      div[data-testid="stTabs"] button[data-baseweb="tab"],
      div[data-testid="stTabs"] button[data-baseweb="tab"] > div,
      div[data-testid="stTabs"] button[data-baseweb="tab"] p {
        font-size: 1.12rem; font-weight: 750; color: #B9C2E4;
        padding: .7rem 1.15rem; border-radius: .8rem .8rem 0 0;
        background: rgba(21,26,45,.55);
      }
      div[data-testid="stTabs"] button[data-baseweb="tab"][aria-selected="true"] {
        color: #FFFFFF;
        background: linear-gradient(90deg, rgba(0,194,255,.35), rgba(255,43,214,.35));
        box-shadow: inset 0 -3px 0 #00F5FF;
      }
      div[data-testid="stTabPanel"] { padding-top: .4rem; }
      h2, h3 { margin-top: 1.2rem; }
    </style>
    <div class="studio-hero">
      <div class="kicker">Power BI · PBIP / PBIR</div>
      <h1>Layout BI Studio</h1>
      <p>Arraste, deixe bonito e salve quando estiver pronto.
      Nada grava no projeto antes de você clicar em salvar.</p>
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

try:
    report_dir = resolve_pbip_report(st.session_state["pbip_path"])
    pages = project_summary(report_dir)
except (OSError, ValueError, json.JSONDecodeError) as error:
    st.error(f"Não foi possível abrir o projeto: {error}")
    st.stop()

page_by_id = {page["id"]: page for page in pages}
page_ids = list(page_by_id)
with st.sidebar:
    st.divider()
    page_id = st.selectbox(
        "Página do relatório",
        options=page_ids,
        format_func=lambda value: (
            f"{page_by_id[value]['name']} · {page_by_id[value]['visual_count']} visuais"
        ),
    )
    st.divider()
    st.markdown("**Como funciona**")
    st.caption(
        "1. Abra o projeto .pbip e escolha a página  ·  "
        "2. Aba Layout: arraste e salve  ·  "
        "3. Aba Conceitos: deixe bonito  ·  "
        "4. Reabra no Power BI Desktop para conferir."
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


tab_layout, tab_conceitos, tab_objetos, tab_interacoes, tab_json = st.tabs(
    ["1 · Layout", "2 · Conceitos", "3 · Objetos", "4 · Interações",
     "5 · Levar e trazer"]
)

with tab_layout:
    st.subheader("Layout da página")
    st.caption(
        "Mudar arrumação, fundo, margem ou espaçamento reorganiza a prévia "
        "na hora, como rascunho. Paleta e fundo recolorem a prévia; gravar "
        "a aparência é na aba Conceitos. Nada grava no projeto antes de "
        "você salvar."
    )
    _margin_cap = max(min(page_width, page_height) // 2 - 1, 0)
    _gap_cap = max(min(page_width, page_height) // 2, 0)
    st.session_state.setdefault("layout_choice", _LAYOUT_OPTIONS[0])
    st.session_state.setdefault("pattern_choice", "limpo")
    st.session_state.setdefault("palette_choice", "cyberpunk_neon")
    st.session_state.setdefault(
        "accent_choice", PALETTES[st.session_state["palette_choice"]]["accent"]
    )
    st.session_state.setdefault("margin_choice", min(24, _margin_cap))
    st.session_state.setdefault("gap_choice", min(14, _gap_cap))
    _remember_config_baseline(canvas_key)
    _config_args = (
        report_dir,
        page_id,
        canvas_key,
        selected_widget_key,
        visuals[0]["id"] if visuals else None,
        baseline,
    )
    toolbar = st.columns([1.1, 1.1, 1, 1])
    with toolbar[0]:
        layout_choice = st.selectbox(
            "Arrumação da página",
            options=_LAYOUT_OPTIONS,
            format_func=lambda value: LAYOUTS[value],
            key="layout_choice",
            on_change=_auto_arrange,
            args=_config_args,
            help="Reorganiza os quadros na prévia na hora. Só grava ao salvar.",
        )
    with toolbar[1]:
        pattern_choice = st.selectbox(
            "Fundo da página",
            options=_PATTERN_OPTIONS,
            format_func=lambda value: PATTERNS[value],
            key="pattern_choice",
            on_change=_auto_arrange,
            args=_config_args,
            help="Muda o fundo da prévia na hora e encaixa os quadros nele. Gravar o fundo é na aba Conceitos.",
        )
    with toolbar[2]:
        palette_choice = st.selectbox(
            "Paleta de cores",
            options=_PALETTE_OPTIONS,
            format_func=lambda value: PALETTES[value]["label"],
            key="palette_choice",
            on_change=_sync_palette_accent,
            help="Recolore a prévia na hora. Gravar a paleta é na aba Conceitos.",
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

    with st.expander("Ajustes de organização e aparência"):
        settings = st.columns(4)
        with settings[0]:
            st.number_input(
                "Margem (px)",
                min_value=0,
                max_value=_margin_cap,
                key="margin_choice",
                on_change=_auto_arrange,
                args=_config_args,
                help="Reorganiza a prévia na hora. Só grava ao salvar.",
            )
        with settings[1]:
            st.number_input(
                "Espaçamento (px)",
                min_value=0,
                max_value=_gap_cap,
                key="gap_choice",
                on_change=_auto_arrange,
                args=_config_args,
                help="Reorganiza a prévia na hora. Só grava ao salvar.",
            )
        with settings[2]:
            accent_color = st.color_picker(
                "Cor de destaque",
                key="accent_choice",
                help="Muda o destaque da prévia na hora.",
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
            help="Volta posições e configurações ao estado em que a página foi aberta (ou ao último salvar).",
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
            "format": visual.get("format") or {},
        }
        for visual in visuals
        if visual["type"] != "visualGroup"
    ]
    layout_canvas(
        page_title=report_title.strip() or page["name"],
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
    save_columns = st.columns([1, 1.4, 1.6])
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
                _update_config_baseline(canvas_key)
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
                    _update_config_baseline(saved_canvas_key)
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
        st.caption(
            "Salve esta página ou todas as páginas com rascunho. "
            "Feche o Power BI Desktop antes de gravar."
        )



with tab_conceitos:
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


    st.divider()
    st.subheader("Deixar o BI bonito")
    st.caption(
        "Grava tema, fundo e cor/contorno de cada quadro com a paleta e o "
        "fundo escolhidos na aba Layout. Não altera posições."
    )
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


with tab_objetos:
    # ------------------------------------------------------------------
    # Todos os objetos do BI: inventário completo, edição de qualquer
    # objeto, criar componente, bookmarks, página, tema e recursos.
    # Nada some silenciosamente: tipo desconhecido e pasta quebrada
    # aparecem na lista com diagnóstico.
    # ------------------------------------------------------------------
    st.subheader("Todos os objetos do BI")
    st.caption("Inventário completo, edição de qualquer objeto e criar componente.")
    try:
        _inventory = inventory(report_dir)
        _coverage = coverage(_inventory)
    except (OSError, ValueError) as error:
        st.error(f"Não foi possível inventariar os objetos: {error}")
        _inventory = None
        _coverage = None

    if _inventory is not None:
        _counts = _inventory["counts"]
        _metric_cols = st.columns(5)
        _metric_cols[0].metric("Páginas", _counts["pages"])
        _metric_cols[1].metric("Objetos", _counts["objects"])
        _metric_cols[2].metric("Editáveis", _coverage["objects_editable"])
        _metric_cols[3].metric("Bookmarks", _counts["bookmarks"])
        _metric_cols[4].metric("Recursos", _counts["resources"])
        with st.expander("O que consta e o que é só leitura"):
            st.caption(
                "Constam todos os objetos: páginas, visuais de qualquer tipo, "
                "grupos e filhos, bookmarks, tema e recursos (imagem/fundo "
                "embutido em base64 na exportação)."
            )
            st.caption(
                "Tipos que existem NESTE projeto (é só a lista do que você "
                f"tem hoje, não é limite): {', '.join(_coverage['types'])}. "
                "A exportação leva QUALQUER tipo de gráfico/visual que "
                "existir — donut, linha, área, mapa, tabela, matriz, funil, "
                "cascata, medidor, KPI, personalizado etc. — porque vai o "
                "documento completo de cada objeto."
            )
            st.caption("Só leitura: " + "; ".join(_coverage["read_only"]) + ".")
        for _diag in _inventory["diagnostics"]:
            st.warning(_diag)

        _rows = []
        for _page in _inventory["pages"]:
            for _obj in _page["objects"]:
                _pos = _obj.get("position") or {}
                _rows.append({
                    "Página": _page["name"],
                    "Objeto": _obj["label"],
                    "Tipo": _visual_type_label(_obj["type"]),
                    "ID": _obj["id"],
                    "Grupo": _obj.get("parent_group") or "",
                    "Oculto": "sim" if _obj.get("is_hidden") else "",
                    "X": _pos.get("x"), "Y": _pos.get("y"),
                    "Largura": _pos.get("width"), "Altura": _pos.get("height"),
                    "Camada (z)": _pos.get("z"),
                    "Diagnóstico": _obj.get("diagnostic") or "",
                })
        st.dataframe(_rows, use_container_width=True, hide_index=True)

        _page_objects = next(
            (pg["objects"] for pg in _inventory["pages"] if pg["id"] == page_id), []
        )
        _obj_by_id = {obj["id"]: obj for obj in _page_objects}
        _editable_ids = [obj["id"] for obj in _page_objects if obj.get("document")]
        _groups = [obj["id"] for obj in _page_objects if obj["type"] == "visualGroup"]

        def _backup_first() -> str:
            if backup_enabled:
                return f" Backup: {create_backup(report_dir)}"
            return ""

        if _editable_ids:
            st.markdown("**Editar objeto** — qualquer objeto da página, não só gráfico")
            _default_obj = selected_id if selected_id in _editable_ids else _editable_ids[0]
            _edit_id = st.selectbox(
                "Objeto para editar",
                options=_editable_ids,
                index=_editable_ids.index(_default_obj),
                format_func=lambda value: (
                    f"{_obj_by_id[value]['label']} · "
                    f"{_visual_type_label(_obj_by_id[value]['type'])}"
                ),
                key=f"edit_object_{page_id}",
            )
            _obj = _obj_by_id[_edit_id]
            _opos = _obj.get("position") or {}
            _ecols = st.columns(4)
            _new_x = _ecols[0].number_input("X (px)", value=float(_opos.get("x") or 0), key=f"eo_x_{_edit_id}")
            _new_y = _ecols[1].number_input("Y (px)", value=float(_opos.get("y") or 0), key=f"eo_y_{_edit_id}")
            _new_w = _ecols[2].number_input("Largura (px)", min_value=1.0, value=float(_opos.get("width") or 120), key=f"eo_w_{_edit_id}")
            _new_h = _ecols[3].number_input("Altura (px)", min_value=1.0, value=float(_opos.get("height") or 60), key=f"eo_h_{_edit_id}")
            _ecols2 = st.columns(4)
            _new_z = _ecols2[0].number_input("Camada (z)", value=float(_opos.get("z") or 0), key=f"eo_z_{_edit_id}")
            _new_tab = _ecols2[1].number_input("Ordem Tab", value=float(_opos.get("tabOrder") or 0), key=f"eo_tab_{_edit_id}")
            _new_hidden = _ecols2[2].checkbox("Oculto ao abrir", value=bool(_obj.get("is_hidden")), key=f"eo_hidden_{_edit_id}")
            _parent_options = [""] + [g for g in _groups if g != _edit_id]
            _parent_value = _obj.get("parent_group") or ""
            _new_parent = _ecols2[3].selectbox(
                "Grupo pai", options=_parent_options,
                index=_parent_options.index(_parent_value) if _parent_value in _parent_options else 0,
                format_func=lambda value: value or "(sem grupo)",
                key=f"eo_parent_{_edit_id}",
            )
            _ecols3 = st.columns(3)
            _new_title = _ecols3[0].text_input("Título do quadro", value="", key=f"eo_title_{_edit_id}", help="Vazio mantém o título atual.")
            _new_text = _ecols3[1].text_input("Texto (caixa de texto/botão/forma)", value=_obj.get("text") or "", key=f"eo_text_{_edit_id}")
            _new_label = _ecols3[2].text_input("Nome do grupo", value=_obj["label"] if _obj["type"] == "visualGroup" else "", key=f"eo_label_{_edit_id}")
            _ecols4 = st.columns(4)
            def _hex(value, fallback):
                return value if isinstance(value, str) and len(value) == 7 and value.startswith("#") else fallback
            _new_bg = _ecols4[0].color_picker("Fundo do quadro", value=_hex(_obj.get("background"), "#151A2D"), key=f"eo_bg_{_edit_id}")
            _new_border = _ecols4[1].color_picker("Contorno", value=_hex(_obj.get("border"), "#00F0FF"), key=f"eo_border_{_edit_id}")
            _new_title_color = _ecols4[2].color_picker("Cor do título", value=_hex(_obj.get("title_color"), "#FFFFFF"), key=f"eo_tcolor_{_edit_id}")
            _new_fill = _ecols4[3].color_picker("Preenchimento da forma", value="#151A2D", key=f"eo_fill_{_edit_id}")
            _action = _obj.get("action") or {}
            _ecols5 = st.columns(2)
            _action_types = ["", "PageNavigation", "Bookmark", "Back", "WebUrl"]
            _current_action = _action.get("type") if _action.get("type") in _action_types else ""
            _new_action_type = _ecols5[0].selectbox(
                "Ação ao clicar", options=_action_types,
                index=_action_types.index(_current_action or ""),
                format_func=lambda value: {
                    "": "(sem ação)", "PageNavigation": "Ir para página",
                    "Bookmark": "Aplicar bookmark", "Back": "Voltar",
                    "WebUrl": "Abrir endereço web",
                }[value],
                key=f"eo_action_{_edit_id}",
            )
            _targets = (
                [pg["id"] for pg in _inventory["pages"]]
                + [bm["id"] for bm in _inventory["bookmarks"]]
            )
            _current_target = (
                _action.get("navigationSection") or _action.get("bookmark")
                or _action.get("webUrl") or ""
            )
            _new_action_target = _ecols5[1].text_input(
                "Destino da ação (ID da página/bookmark ou endereço)",
                value=str(_current_target), key=f"eo_target_{_edit_id}",
                help="IDs disponíveis: " + (", ".join(_targets) or "nenhum"),
            )
            _bcols = st.columns(3)
            if _bcols[0].button("Salvar objeto", type="primary", key="save_object"):
                try:
                    _msg = edit_object(report_dir, page_id, _edit_id, {
                        "x": _new_x, "y": _new_y, "width": _new_w, "height": _new_h,
                        "z": int(_new_z), "tabOrder": int(_new_tab),
                        "is_hidden": _new_hidden,
                        "parent_group": _new_parent,
                        "title": _new_title or None,
                        "text": _new_text if _obj["type"] in ("textbox", "actionButton", "basicShape", "shape") else None,
                        "label": _new_label or None,
                        "background": _new_bg, "border": _new_border,
                        "title_color": _new_title_color, "fill": _new_fill,
                        "action_type": _new_action_type,
                        "action_target": _new_action_target,
                    })
                    st.success(_msg + _backup_first())
                    st.rerun()
                except (OSError, ValueError) as error:
                    st.error(f"Não foi possível salvar o objeto: {error}")
            if _bcols[1].button("Duplicar objeto", key="duplicate_object"):
                try:
                    _new_id = duplicate_object(report_dir, page_id, _edit_id)
                    st.success(f"Objeto duplicado: {_new_id}." + _backup_first())
                    st.rerun()
                except (OSError, ValueError) as error:
                    st.error(f"Não foi possível duplicar: {error}")
            if _bcols[2].button("Excluir objeto", key="delete_object"):
                try:
                    _msg = delete_object(report_dir, page_id, _edit_id)
                    st.success(_msg + _backup_first())
                    st.rerun()
                except (OSError, ValueError) as error:
                    st.error(f"Não foi possível excluir: {error}")

        st.markdown("**Criar componente** — clique na lista, ele nasce pronto e você junta")
        st.caption(
            "Kit V35 Vidro: menu lateral azul-marinho com navegação, título de "
            "boas-vindas, KPI de vidro, painel escuro, anel de percentual e "
            "cartão de pessoa — nascem agrupados, arraste como um só. O Power BI "
            "não faz vidro desfocado, animação circular nem hover que levanta: "
            "aqui é fundo semitransparente, borda clara e canto redondo."
        )
        _ccols = st.columns(3)
        _create_kind = _ccols[0].selectbox(
            "Componente", options=list(CREATABLE),
            format_func=lambda value: CREATABLE[value], key="create_kind",
        )
        _create_text = _ccols[1].text_input("Texto/nome do componente", value="", key="create_text")
        _image_resources = [
            r["name"] for r in _inventory["resources"]
            if r["name"].casefold().endswith((".png", ".jpg", ".jpeg", ".svg", ".gif"))
        ]
        _create_resource = _ccols[2].selectbox(
            "Imagem (recurso existente)",
            options=_image_resources or [""],
            format_func=lambda value: value or "(nenhuma imagem registrada)",
            key="create_resource",
        )
        if st.button("Criar componente nesta página", key="create_component"):
            try:
                _created = create_object(
                    report_dir, page_id, _create_kind,
                    text=_create_text, resource_name=_create_resource,
                )
                st.success(f"Componente criado: {_created}." + _backup_first())
                st.rerun()
            except (OSError, ValueError) as error:
                st.error(f"Não foi possível criar o componente: {error}")

        st.markdown("**Colar SVG** — desenho que outra IA fez para você")
        st.caption(
            "Peça o desenho para a outra IA (logo da empresa, ícone, "
            "verde neon, fundo do seu jeito), cole o código aqui, confira "
            "a prévia e suba. Ele entra no projeto e você arrasta e "
            "redimensiona no canvas como qualquer objeto."
        )
        _svg_flash = st.session_state.pop("svg_flash", None)
        if _svg_flash:
            st.success(_svg_flash)
        _svg_cols = st.columns([1, 1])
        _svg_name = _svg_cols[0].text_input(
            "Nome do desenho", value="Logo", key="svg_name",
            help="Vira o nome do arquivo no projeto, ex.: Logo.svg.",
        )
        _svg_page_options = [pg["id"] for pg in _inventory["pages"]]
        _svg_page_names = {pg["id"]: pg["name"] for pg in _inventory["pages"]}
        _svg_page = _svg_cols[1].selectbox(
            "Página onde entra",
            options=_svg_page_options,
            index=_svg_page_options.index(page_id)
            if page_id in _svg_page_options else 0,
            format_func=lambda value: _svg_page_names.get(value, value),
            key="svg_page",
        )
        _svg_text = st.text_area(
            "Cole o código SVG aqui",
            value="",
            height=180,
            key="svg_text",
            placeholder='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 160">…</svg>',
        )
        _svg_checked = None
        if _svg_text.strip():
            try:
                _svg_checked = validate_svg(_svg_text)
            except ValueError as error:
                st.error(str(error))
            else:
                _preview_cols = st.columns([1, 1])
                with _preview_cols[0]:
                    st.markdown(
                        _svg_preview_html(_svg_checked["svg"]),
                        unsafe_allow_html=True,
                    )
                with _preview_cols[1]:
                    st.success(
                        "Desenho conferido: é SVG, sem script e sem "
                        "link para fora."
                    )
                    st.caption(
                        f"Tamanho do desenho: "
                        f"{_svg_checked['width']:g} × "
                        f"{_svg_checked['height']:g} · "
                        f"{_svg_checked['size']} bytes."
                    )
                    if _svg_checked["width"]:
                        _suggested_h = (
                            260 * _svg_checked["height"]
                            / _svg_checked["width"]
                        )
                        st.caption(
                            "Para não deformar com 260 de largura, "
                            f"use altura perto de {_suggested_h:.0f}."
                        )
        _svg_pos_cols = st.columns(4)
        _svg_x = _svg_pos_cols[0].number_input(
            "X inicial (px)", min_value=0, value=40, key="svg_x")
        _svg_y = _svg_pos_cols[1].number_input(
            "Y inicial (px)", min_value=0, value=40, key="svg_y")
        _svg_w = _svg_pos_cols[2].number_input(
            "Largura (px)", min_value=1, value=260, key="svg_w")
        _svg_h = _svg_pos_cols[3].number_input(
            "Altura (px)", min_value=1, value=160, key="svg_h")
        if st.button(
            "Subir e colocar na página",
            type="primary",
            key="upload_svg",
            disabled=_svg_checked is None,
        ):
            try:
                _svg_backup = (
                    f" Backup: {create_backup(report_dir)}"
                    if backup_enabled else ""
                )
                _uploaded = upload_svg(
                    report_dir, _svg_page, _svg_text,
                    name=_svg_name,
                    x=float(_svg_x), y=float(_svg_y),
                    width=float(_svg_w), height=float(_svg_h),
                )
                st.session_state["svg_flash"] = (
                    f"SVG {_uploaded['file_name']} subiu e entrou na "
                    f"página {_svg_page_names.get(_svg_page, _svg_page)}. "
                    "Arraste e redimensione na aba Layout."
                    + _svg_backup
                )
                st.rerun()
            except (OSError, ValueError) as error:
                st.error(f"Não foi possível subir o SVG: {error}")

        _uploaded_svgs = list_uploaded_svgs(report_dir)
        if _uploaded_svgs:
            st.markdown("**SVGs já subidos** — reaproveite ou troque a cor")
            st.caption(
                "Colocar usa a página, posição e tamanho escolhidos "
                "acima. Editar troca a cor (azul hoje, roxo amanhã, "
                "amarelo depois) ou o código, valendo para todas as "
                "páginas que usam esse desenho."
            )

            def _svg_edit_clear_keys() -> None:
                for _key in list(st.session_state.keys()):
                    if _key.startswith("svg_edit_color_"):
                        del st.session_state[_key]

            def _svg_edit_start(name: str, svg: str) -> None:
                _svg_edit_clear_keys()
                st.session_state.pop("svg_edit_error", None)
                st.session_state["svg_edit"] = {
                    "name": name, "base": svg, "map": {},
                }
                st.session_state["svg_edit_code"] = svg

            def _svg_edit_cancel() -> None:
                _svg_edit_clear_keys()
                st.session_state.pop("svg_edit", None)
                st.session_state.pop("svg_edit_code", None)
                st.session_state.pop("svg_edit_error", None)

            def _svg_edit_apply_map() -> None:
                _state = st.session_state.get("svg_edit") or {}
                st.session_state["svg_edit_code"] = replace_svg_colors(
                    _state.get("base", ""), _state.get("map", {})
                )

            def _svg_edit_code_changed() -> None:
                _state = st.session_state.get("svg_edit")
                if not _state:
                    return
                _state["base"] = st.session_state.get("svg_edit_code", "")
                _state["map"] = {}
                _svg_edit_clear_keys()

            def _svg_edit_color_changed(old: str, key: str) -> None:
                _state = st.session_state.get("svg_edit")
                if not _state:
                    return
                _state.setdefault("map", {})[old] = str(
                    st.session_state.get(key, old)
                ).upper()
                _svg_edit_apply_map()

            def _svg_edit_preset(principal: str, color: str) -> None:
                _state = st.session_state.get("svg_edit")
                if not _state or not principal:
                    return
                # Preset leva a cor principal e os tons dela
                # (degradê, texto) junto; neutro não mexe.
                _mapping = svg_preset_mapping(
                    _state.get("base", ""), color
                )
                _state.setdefault("map", {}).update(_mapping)
                for _old, _new in _mapping.items():
                    st.session_state[
                        f"svg_edit_color_{_old[1:]}"
                    ] = _new.lower()
                _svg_edit_apply_map()

            def _svg_edit_save(name: str) -> None:
                try:
                    _backup = (
                        f" Backup: {create_backup(report_dir)}"
                        if backup_enabled else ""
                    )
                    _saved = update_uploaded_svg(
                        report_dir, name,
                        st.session_state.get("svg_edit_code", ""),
                    )
                except (OSError, ValueError) as error:
                    st.session_state["svg_edit_error"] = (
                        f"Não foi possível salvar o SVG: {error}"
                    )
                    return
                st.session_state["svg_flash"] = (
                    f"{_saved['file_name']} atualizado — vale para "
                    "todas as páginas que usam esse desenho, posição "
                    "e tamanho mantidos." + _backup
                )
                _svg_edit_cancel()

            _svg_grid = st.columns(4)
            for _index, _entry in enumerate(_uploaded_svgs):
                with _svg_grid[_index % 4]:
                    if _entry.get("svg"):
                        st.markdown(
                            _svg_preview_html(_entry["svg"], height=90),
                            unsafe_allow_html=True,
                        )
                    st.caption(
                        f"{_entry['name']}"
                        + (f" · {_entry['size']} bytes"
                           if _entry.get("size") is not None else "")
                    )
                    if _entry.get("diagnostic"):
                        st.warning(_entry["diagnostic"])
                    else:
                        if st.button(
                            "Colocar nesta página",
                            key=f"place_svg_{_index}",
                        ):
                            try:
                                _svg_backup = (
                                    f" Backup: {create_backup(report_dir)}"
                                    if backup_enabled else ""
                                )
                                place_svg_image(
                                    report_dir, _svg_page, _entry["name"],
                                    x=float(_svg_x), y=float(_svg_y),
                                    width=float(_svg_w),
                                    height=float(_svg_h),
                                )
                                st.session_state["svg_flash"] = (
                                    f"{_entry['name']} entrou na página "
                                    f"{_svg_page_names.get(_svg_page, _svg_page)}."
                                    + _svg_backup
                                )
                                st.rerun()
                            except (OSError, ValueError) as error:
                                st.error(
                                    f"Não foi possível colocar: {error}"
                                )
                        st.button(
                            "Editar cor/código",
                            key=f"edit_svg_{_index}",
                            on_click=_svg_edit_start,
                            args=(_entry["name"], _entry["svg"]),
                        )

            _svg_edit_state = st.session_state.get("svg_edit")
            _svg_edit_entry = next(
                (entry for entry in _uploaded_svgs
                 if _svg_edit_state
                 and entry["name"] == _svg_edit_state.get("name")
                 and entry.get("svg")),
                None,
            )
            if _svg_edit_state and _svg_edit_entry is None:
                _svg_edit_cancel()
                _svg_edit_state = None
            if _svg_edit_state and _svg_edit_entry is not None:
                st.markdown(
                    f"**Editando {_svg_edit_entry['name']}** — troque a "
                    "cor nos seletores ou mexa no código"
                )
                _svg_edit_error = st.session_state.pop(
                    "svg_edit_error", None
                )
                if _svg_edit_error:
                    st.error(_svg_edit_error)
                _svg_edit_base = _svg_edit_state.get("base", "")
                _svg_edit_map = _svg_edit_state.get("map", {})
                _svg_edit_colors = svg_colors(_svg_edit_base)
                _svg_principal = next(
                    (item["color"] for item in _svg_edit_colors
                     if item["principal"]),
                    "",
                )
                if _svg_principal:
                    st.caption(
                        "Cor principal do desenho: "
                        f"{_svg_principal}. Clique num preset para "
                        "trocar o desenho inteiro na hora (os tons dela vão junto):"
                    )
                    _preset_cols = st.columns(len(SVG_COLOR_PRESETS))
                    for _preset_col, (_preset_name, _preset_color) in zip(
                        _preset_cols, SVG_COLOR_PRESETS.items()
                    ):
                        _preset_col.button(
                            f"● {_preset_name}",
                            key=f"svg_preset_{_preset_name}",
                            on_click=_svg_edit_preset,
                            args=(_svg_principal, _preset_color),
                        )
                if _svg_edit_colors:
                    st.caption(
                        "Todas as cores do desenho — trocar no seletor "
                        "troca em todo lugar onde ela aparece:"
                    )
                    _color_cols = st.columns(
                        min(4, len(_svg_edit_colors))
                    )
                    for _color_index, _color_item in enumerate(
                        _svg_edit_colors
                    ):
                        _old_color = _color_item["color"]
                        _color_key = f"svg_edit_color_{_old_color[1:]}"
                        with _color_cols[
                            _color_index % len(_color_cols)
                        ]:
                            st.color_picker(
                                f"{_old_color} · {_color_item['count']}×"
                                + (" · principal"
                                   if _color_item["principal"] else ""),
                                value=_svg_edit_map.get(
                                    _old_color, _old_color
                                ).lower(),
                                key=_color_key,
                                on_change=_svg_edit_color_changed,
                                args=(_old_color, _color_key),
                            )
                else:
                    st.caption(
                        "Esse desenho não declara cor própria "
                        "(herda do lugar onde está)."
                    )
                _svg_edit_code = st.text_area(
                    "Código do desenho (editável)",
                    height=200,
                    key="svg_edit_code",
                    on_change=_svg_edit_code_changed,
                    help=(
                        "Mexeu no código? Saia da caixa para a prévia "
                        "e os seletores conferirem de novo."
                    ),
                )
                _svg_edit_checked = None
                if _svg_edit_code.strip():
                    try:
                        _svg_edit_checked = validate_svg(_svg_edit_code)
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        _edit_preview_cols = st.columns([1, 1])
                        with _edit_preview_cols[0]:
                            st.markdown(
                                _svg_preview_html(
                                    _svg_edit_checked["svg"]
                                ),
                                unsafe_allow_html=True,
                            )
                        with _edit_preview_cols[1]:
                            st.success(
                                "Prévia ao vivo: é assim que fica em "
                                "todas as páginas ao salvar."
                            )
                            st.caption(
                                f"{_svg_edit_checked['width']:g} × "
                                f"{_svg_edit_checked['height']:g} · "
                                f"{_svg_edit_checked['size']} bytes."
                            )
                _svg_edit_actions = st.columns(2)
                _svg_edit_actions[0].button(
                    "Salvar desenho",
                    type="primary",
                    key="save_svg_edit",
                    disabled=_svg_edit_checked is None,
                    on_click=_svg_edit_save,
                    args=(_svg_edit_entry["name"],),
                )
                _svg_edit_actions[1].button(
                    "Cancelar edição",
                    key="cancel_svg_edit",
                    on_click=_svg_edit_cancel,
                )

        with st.expander("Bookmarks, página, tema e recursos"):
            st.markdown("**Bookmarks**")
            if _inventory["bookmarks"]:
                for _bm in _inventory["bookmarks"]:
                    st.write(
                        f"- **{_bm['label']}** (`{_bm['id']}`) · opções: "
                        f"{_bm.get('options') or {}}"
                        + (f" · ⚠️ {_bm['diagnostic']}" if _bm.get("diagnostic") else "")
                    )
                _bm_ids = [bm["id"] for bm in _inventory["bookmarks"] if bm.get("document")]
                if _bm_ids:
                    _bm_by_id = {bm["id"]: bm for bm in _inventory["bookmarks"]}
                    _edit_bm = st.selectbox("Bookmark para editar", options=_bm_ids,
                        format_func=lambda value: _bm_by_id[value]["label"], key="edit_bookmark_id")
                    _bm_label = st.text_input("Nome do bookmark",
                        value=_bm_by_id[_edit_bm]["label"], key=f"bm_label_{_edit_bm}")
                    _bm_options = _bm_by_id[_edit_bm].get("options") or {}
                    _bm_data_off = st.checkbox("Dados desligados (não reseta filtro)",
                        value=bool(_bm_options.get("suppressData")), key=f"bm_data_{_edit_bm}")
                    _bm_cols = st.columns(2)
                    if _bm_cols[0].button("Salvar bookmark", key="save_bookmark"):
                        try:
                            _msg = edit_bookmark(report_dir, _edit_bm, {
                                "label": _bm_label, "suppressData": _bm_data_off,
                            })
                            st.success(_msg + _backup_first()); st.rerun()
                        except (OSError, ValueError) as error:
                            st.error(str(error))
                    if _bm_cols[1].button("Excluir bookmark", key="delete_bookmark"):
                        try:
                            _msg = delete_bookmark(report_dir, _edit_bm)
                            st.success(_msg + _backup_first()); st.rerun()
                        except (OSError, ValueError) as error:
                            st.error(str(error))
            else:
                st.caption("Nenhum bookmark neste relatório ainda.")
            _new_bm_name = st.text_input("Nome do bookmark novo (captura mostrar/esconder desta página)",
                value="", key="new_bookmark_name")
            if st.button("Criar bookmark desta página", key="create_bookmark"):
                try:
                    _created_bm = create_bookmark(report_dir, page_id, _new_bm_name)
                    st.success(f"Bookmark criado: {_created_bm}." + _backup_first())
                    st.rerun()
                except (OSError, ValueError) as error:
                    st.error(str(error))

            st.markdown("**Página**")
            _pcols = st.columns(4)
            _page_name = _pcols[0].text_input("Nome da página", value=page["name"], key=f"page_name_{page_id}")
            _page_w = _pcols[1].number_input("Largura", min_value=100, value=int(page_width), key=f"page_w_{page_id}")
            _page_h = _pcols[2].number_input("Altura", min_value=100, value=int(page_height), key=f"page_h_{page_id}")
            _page_bg = _pcols[3].color_picker("Fundo da página (cor)", value="#090B14", key=f"page_bg_{page_id}")
            _pcols2 = st.columns(3)
            _display_options = ["FitToPage", "FitToWidth", "ActualSize"]
            _page_display = _pcols2[0].selectbox("Exibição", options=_display_options,
                index=_display_options.index(page.get("display_option"))
                if page.get("display_option") in _display_options else 0,
                key=f"page_display_{page_id}")
            _page_order = _pcols2[1].number_input("Ordem (0 = primeira)", min_value=0,
                value=int(next((pg["order"] for pg in _inventory["pages"] if pg["id"] == page_id), 0)),
                key=f"page_order_{page_id}")
            _page_hidden = _pcols2[2].checkbox("Página oculta",
                value=page.get("visibility") == "Hidden", key=f"page_hidden_{page_id}")
            if st.button("Salvar página", key="save_page"):
                try:
                    _msg = edit_page(report_dir, page_id, {
                        "name": _page_name, "width": int(_page_w), "height": int(_page_h),
                        "display_option": _page_display,
                        "visibility": "Hidden" if _page_hidden else "",
                        "background_color": _page_bg,
                        "order": int(_page_order),
                    })
                    st.success(_msg + _backup_first()); st.rerun()
                except (OSError, ValueError) as error:
                    st.error(str(error))

            st.markdown("**Tema e recursos registrados**")
            _theme = _inventory.get("theme")
            st.write(
                f"Tema: **{_theme['name']}** (`{_theme['path']}`)"
                if _theme else "Tema: nenhum tema customizado registrado."
            )
            for _resource in _inventory["resources"]:
                if _resource.get("is_base_theme"):
                    _size = (
                        "tema base do Power BI — o arquivo fica no "
                        "Desktop, não na pasta do projeto; está tudo certo"
                    )
                elif _resource.get("size") is not None:
                    _size = f"{_resource['size']} bytes"
                else:
                    _size = "⚠️ sem arquivo no projeto"
                st.write(
                    f"- `{_resource['path']}` · {_size} · "
                    + (f"registrado ({_resource.get('type') or 'recurso'})"
                       if _resource["registered"] else "⚠️ sem registro em report.json")
                )
            st.caption(
                "Imagem/fundo vai EMBUTIDO na exportação completa, dentro "
                "do JSON em base64 (nome, tipo e tamanho junto). Importar "
                "recria o arquivo aqui no projeto e o registro dele. "
                "O tema base do Power BI (BaseThemes/...) não vai embutido: "
                "o arquivo dele fica no Desktop e está tudo certo. "
                "Outro recurso registrado sem arquivo consta com aviso."
            )


with tab_interacoes:
    # ------------------------------------------------------------------
    # Interações por bookmark: clica no botão, objeto aparece some.
    # A pessoa escolhe o tipo e os objetos; grupos, bookmarks e
    # ação dos botões nascem atrás, sem ela ver JSON.
    # ------------------------------------------------------------------
    st.subheader("Interações — clicar e aparecer/desaparecer")
    st.caption(
        "O Power BI não faz animação deslizando. O que ele faz é isto: "
        "você clica num botão e o objeto aparece ou desaparece na hora. "
        "Escolha o tipo, clique nos objetos envolvidos e a ferramenta "
        "gera os botões e os bookmarks atrás. Bookmark sempre com os "
        "dados desligados, para não resetar o filtro de quem lê."
    )
    try:
        _ix_inventory = inventory(report_dir)
        _interactions = [
            item for item in list_interactions(report_dir)
            if item.get("page_id") == page_id
        ]
    except (OSError, ValueError) as error:
        st.error(f"Não foi possível ler as interações: {error}")
        _ix_inventory = None
        _interactions = []

    if _ix_inventory is not None:
        _ix_page = next(
            (pg for pg in _ix_inventory["pages"] if pg["id"] == page_id), None
        )
        _ix_objects = []
        for _obj in (_ix_page or {}).get("objects") or []:
            if not _obj.get("document"):
                continue
            _annotations = {
                item.get("name")
                for item in (_obj["document"].get("annotations") or [])
                if isinstance(item, dict)
            }
            if "studiobi:interacao-botao" in _annotations:
                continue
            _ix_objects.append(_obj)
        _ix_by_id = {obj["id"]: obj for obj in _ix_objects}
        _ix_ids = list(_ix_by_id)

        def _ix_label(value: str) -> str:
            obj = _ix_by_id[value]
            return f"{obj['label']} · {_visual_type_label(obj['type'])}"

        def _ix_backup() -> str:
            return f" Backup: {create_backup(report_dir)}" if backup_enabled else ""

        st.markdown("**1 · Escolha o tipo de interação**")
        _ix_kind = st.selectbox(
            "Tipo", options=list(INTERACTION_KINDS),
            format_func=lambda value: INTERACTION_KINDS[value],
            key="interaction_kind",
        )
        st.caption("Veja o que vai acontecer no BI com esta opção:")
        st.components.v1.html(_interaction_demo_html(_ix_kind), height=410)
        _ix_name = st.text_input(
            "Nome da interação", value="", key="interaction_name",
            placeholder="Ex.: Menu principal, Abas do resumo…",
        )
        st.markdown("**2 · Clique nos objetos envolvidos**")
        if _ix_kind in ("abas", "passos"):
            _ix_panels = st.multiselect(
                "Painéis, na ordem (grupo esconde os filhos junto)",
                options=_ix_ids, format_func=_ix_label,
                key=f"interaction_panels_{_ix_kind}",
                help="Escolha pelo menos 2. Um aparece, os outros somem.",
            )
            _ix_labels_text = st.text_input(
                "Nome de cada aba/passo, separado por vírgula (opcional)",
                value="", key=f"interaction_labels_{_ix_kind}",
                placeholder="Ex.: Resumo, Detalhe, Meta",
            )
        else:
            _ix_panel = st.selectbox(
                "Objeto/grupo que aparece e desaparece",
                options=_ix_ids, format_func=_ix_label,
                key=f"interaction_panel_{_ix_kind}",
            ) if _ix_ids else None
            _ix_panels = [_ix_panel] if _ix_panel else []
            _ix_labels_text = st.text_input(
                "Texto do botão/título (opcional)",
                value="", key=f"interaction_label_{_ix_kind}",
                placeholder="Ex.: Abrir detalhes",
            )
        if st.button(
            "Criar interação nesta página", type="primary",
            key="create_interaction", disabled=not _ix_panels,
        ):
            try:
                _backup_note = _ix_backup()
                _created_ix = create_interaction(
                    report_dir, page_id, _ix_kind, _ix_name, _ix_panels,
                    [part.strip() for part in _ix_labels_text.split(",") if part.strip()],
                )
                st.success(
                    f"Interação criada: {_created_ix['name']} · "
                    f"{len(_created_ix['bookmarks'])} bookmarks e "
                    f"{len(_created_ix['triggers'])} botão(ões) gerados."
                    + _backup_note
                )
                st.rerun()
            except (OSError, ValueError) as error:
                st.error(f"Não foi possível criar a interação: {error}")

        st.divider()
        st.markdown("**Interações desta página**")
        if not _interactions:
            st.caption("Nenhuma interação ainda. Crie a primeira acima.")
        else:
            for _ix in _interactions:
                st.write(
                    f"- **{_ix['name']}** · {_ix.get('kind_label') or _ix['kind']} · "
                    f"objetos: {', '.join(_ix.get('panel_labels') or [])} · "
                    f"botões: {', '.join(_ix.get('button_labels') or [])}"
                )
            _ix_by_interaction = {item["id"]: item for item in _interactions}
            _selected_ix_id = st.selectbox(
                "Interação para testar, editar ou excluir",
                options=list(_ix_by_interaction),
                format_func=lambda value: _ix_by_interaction[value]["name"],
                key=f"selected_interaction_{page_id}",
            )
            _selected_ix = _ix_by_interaction[_selected_ix_id]
            if _ix_page is not None:
                st.components.v1.html(
                    _interaction_preview_html(_ix_page, _selected_ix),
                    height=640,
                )
            with st.expander("Editar esta interação"):
                _edit_name = st.text_input(
                    "Nome", value=_selected_ix["name"],
                    key=f"edit_ix_name_{_selected_ix_id}",
                )
                if _selected_ix["kind"] in ("abas", "passos"):
                    _edit_panels = st.multiselect(
                        "Painéis, na ordem", options=_ix_ids,
                        default=[p for p in _selected_ix["panels"] if p in _ix_by_id],
                        format_func=_ix_label,
                        key=f"edit_ix_panels_{_selected_ix_id}",
                    )
                else:
                    _current_panel = _selected_ix["panels"][0]
                    _edit_panel = st.selectbox(
                        "Objeto/grupo que aparece e desaparece",
                        options=_ix_ids,
                        index=_ix_ids.index(_current_panel)
                        if _current_panel in _ix_ids else 0,
                        format_func=_ix_label,
                        key=f"edit_ix_panel_{_selected_ix_id}",
                    )
                    _edit_panels = [_edit_panel]
                _edit_labels_text = st.text_input(
                    "Nomes/texto, separado por vírgula (opcional)",
                    value=", ".join(_selected_ix.get("labels") or []),
                    key=f"edit_ix_labels_{_selected_ix_id}",
                )
                _ix_edit_cols = st.columns(2)
                if _ix_edit_cols[0].button(
                    "Salvar e regenerar", key="update_interaction",
                    disabled=not _edit_panels,
                ):
                    try:
                        _backup_note = _ix_backup()
                        update_interaction(
                            report_dir, _selected_ix_id, _edit_name,
                            _edit_panels,
                            [part.strip() for part in _edit_labels_text.split(",")
                             if part.strip()],
                        )
                        st.success("Interação regenerada, sem duplicar." + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        st.error(f"Não foi possível editar: {error}")
                if _ix_edit_cols[1].button(
                    "Excluir interação", key="delete_interaction",
                ):
                    try:
                        _backup_note = _ix_backup()
                        _msg = delete_interaction(report_dir, _selected_ix_id)
                        st.success(_msg + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        st.error(f"Não foi possível excluir: {error}")


    # ------------------------------------------------------------------
    # Número contando (DAX): o cartão conta do zero até o valor.
    # Ele escolhe o cartão; a medida nasce pronta, sem escrever DAX.
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("Número contando (DAX) — cartão que conta do zero")
    st.caption(
        "Escolha um cartão desta página e a ferramenta gera a medida "
        "pronta: no BI, o número conta do zero até o valor real, rápido "
        "no começo e devagar no fim. Você não escreve DAX nenhum — "
        "só copia e cola no Power BI Desktop."
    )
    _dax_cards = page_cards(_ix_page) if _ix_inventory is not None else []
    if not _dax_cards:
        st.caption(
            "Nenhum cartão KPI nesta página. Abra uma página com cartão "
            "para gerar a medida dele."
        )
    else:
        _dax_by_id = {card["id"]: card for card in _dax_cards}
        _dax_cols = st.columns([2, 2, 1, 1])
        with _dax_cols[0]:
            _dax_card_id = st.selectbox(
                "Cartão desta página", options=list(_dax_by_id),
                format_func=lambda value: _dax_by_id[value]["label"],
                key=f"dax_card_{page_id}",
            )
        _dax_card = _dax_by_id[_dax_card_id]
        _dax_measures = _dax_card["measures"] or [_dax_card["label"]]
        with _dax_cols[1]:
            _dax_measure = st.selectbox(
                "Medida que ele usa", options=_dax_measures,
                key=f"dax_measure_{_dax_card_id}",
            )
        with _dax_cols[2]:
            _dax_format = st.selectbox(
                "Formato", options=list(DAX_FORMATS),
                format_func=lambda value: DAX_FORMATS[value],
                key="dax_format",
            )
        with _dax_cols[3]:
            _dax_duration = st.slider(
                "Duração (s)", min_value=0.6, max_value=2.5, value=1.2,
                step=0.1, key="dax_duration",
            )
        _dax_palette = PALETTES.get(
            st.session_state.get("palette_choice", ""), {}
        )
        _dax_default_color = (
            _dax_palette.get("card_foreground")
            or _dax_palette.get("foreground") or "#14245A"
        )
        _dax_cols2 = st.columns([1, 1, 2])
        with _dax_cols2[0]:
            _dax_color = st.color_picker(
                "Cor do número (segue o conceito)", value=_dax_default_color,
                key=f"dax_color_{st.session_state.get('palette_choice', '')}",
            )
        with _dax_cols2[1]:
            _dax_size = st.slider(
                "Tamanho do número", min_value=28, max_value=72, value=46,
                step=2, key="dax_size",
            )
        _dax_label = _dax_measure
        _dax_name = measure_name_for(_dax_card["label"], _dax_measure)
        _dax_text = build_count_up_dax(
            measure_name=_dax_name,
            measure_ref=f"[{_dax_measure}]",
            label=_dax_label,
            fmt=_dax_format,
            duration=float(_dax_duration),
            color=_dax_color,
            label_color=_dax_palette.get("card_muted")
            or _dax_palette.get("muted") or "#7C86AD",
            font_size=int(_dax_size),
            font_family=_dax_palette.get("number_font", "Segoe UI")
            .replace(" Bold", "").replace(" Semibold", ""),
        )
        with _dax_cols2[2]:
            st.caption("Veja o efeito antes de colar:")
            st.components.v1.html(
                _count_up_preview_html(
                    _dax_format, float(_dax_duration), _dax_color,
                    _dax_label, int(_dax_size),
                    _dax_palette.get("surface", "#FFFFFF"),
                    _dax_palette.get("card_muted")
                    or _dax_palette.get("muted") or "#7C86AD",
                ),
                height=230,
            )
        st.markdown(f"**Medida pronta: `{_dax_name}`**")
        st.code(_dax_text, language="sql")
        st.download_button(
            "Baixar a medida (.dax)",
            data=_dax_text.encode("utf-8"),
            file_name=f"{_dax_name}.dax",
            mime="text/plain",
            key="download_dax_countup",
            on_click="ignore",
            help="O botão de copiar fica no canto do bloco de código acima.",
        )
        st.markdown(
            "**Onde colar, em 3 passos:**\n"
            "1. No Power BI Desktop, clique com o botão direito na tabela "
            "da medida e escolha **Nova medida**; apague o texto e cole "
            "esta medida inteira (o botão de copiar fica no canto do "
            "bloco acima).\n"
            "2. Com a medida selecionada, em **Ferramentas de medida**, "
            "ponha **Categoria de dados = URL da imagem**.\n"
            "3. Arraste a medida nova para um cartão. Ao abrir a página, "
            "o número conta do zero até o valor real."
        )
        _dax_tables = semantic_model_tables(report_dir)
        if _dax_tables:
            st.caption(
                "Este projeto tem modelo semântico editável "
                f"({len(_dax_tables)} tabela(s) em TMDL), mas gravar a "
                "medida direto nele ainda não é o caminho seguro: a "
                "tabela dona da medida e a categoria de dados quem "
                "confirma é o Desktop. Por enquanto é copiar e colar, "
                "como nos 3 passos acima."
            )
        else:
            st.caption(
                "Este projeto não tem modelo semântico editável aqui "
                "do lado, então é copiar e colar no Desktop, como nos "
                "3 passos acima."
            )


with tab_json:
    st.subheader("Levar e trazer o layout em JSON")
    st.caption(
        "Exportação completa: TODOS os objetos, qualquer tipo de gráfico, "
        "com imagem/fundo embutido no JSON. Importar recria os arquivos."
    )
    try:
        _complete_document = build_complete_document(report_dir, drafts_by_page)
        _complete_json = json.dumps(
            _complete_document, ensure_ascii=False, indent=2
        ).encode("utf-8")
    except (OSError, ValueError) as _complete_error:
        _complete_json = None
        st.error(f"Não foi possível montar a exportação completa: {_complete_error}")
    _complete_cols = st.columns([1, 1.5, 1])
    with _complete_cols[0]:
        st.download_button(
            "Exportar TODOS os objetos (JSON v2)",
            data=_complete_json or b"{}",
            file_name=f"{report_dir.name}_completo.json",
            mime="application/json",
            key="download_complete_json",
            disabled=_complete_json is None,
            on_click="ignore",
            help="Todos os objetos do BI, qualquer tipo de gráfico, com formatação, ação, grupo, bookmark, tema e imagem/fundo embutido em base64.",
        )
    with _complete_cols[1]:
        _complete_upload = st.file_uploader(
            "Exportação completa (.json v2)",
            type=["json"],
            key="complete_json_upload",
            max_upload_size=50,
            help="Importar grava nos arquivos PBIR (com backup), recriando imagem/fundo embutido. Objeto removido da lista é excluído.",
        )
    with _complete_cols[2]:
        if st.button(
            "Importar completa e gravar",
            key="import_complete_json",
            disabled=_complete_upload is None,
        ):
            try:
                _document = parse_complete_document(_complete_upload.getvalue())
                _backup_note = ""
                if backup_enabled:
                    _backup_note = f" Backup: {create_backup(report_dir)}"
                _result = apply_complete_document(report_dir, _document)
                st.success(
                    f"Exportação completa gravada: {_result['written']}."
                    + _backup_note
                )
                for _note in _result["notes"]:
                    st.caption(_note)
                st.rerun()
            except (OSError, ValueError) as error:
                st.error(f"Não foi possível importar a exportação completa: {error}")
