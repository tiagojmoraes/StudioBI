import base64
import hashlib
import json
import math
import re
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
    rename_entries,
    rename_many,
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
    apply_background,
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
# "arquivo" é o estado de abertura: fundo e cores como estão
# gravados no projeto. Conceito/paleta só entra se a pessoa escolher.
_PALETTE_OPTIONS = ("arquivo", *PALETTES)
_LAYOUT_OPTIONS = tuple(LAYOUTS)
_PATTERN_OPTIONS = ("arquivo", *PATTERNS)
_VISUAL_TYPE_LABELS = {
    "card": "Cartão de número",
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
    "cardVisual": "Cartão de número",
    "clusteredBarChart": "Gráfico de barras",
    "pageNavigator": "Índice de páginas",
    "bookmarkNavigator": "Botões de mostrar/esconder",
    "visualGroup": "Grupo",
    "semVisualJson": "Quadro incompleto",
    "visualJsonIlegivel": "Quadro que não deu para ler",
    "semTipo": "Quadro sem tipo definido",
}


def _visual_type_label(visual_type: str) -> str:
    return _VISUAL_TYPE_LABELS.get(visual_type, visual_type)

def _plain_text(text: Any) -> str:
    """Traduz o recado técnico para português de quem usa o relatório."""
    out = str(text)
    replacements = (
        ("arquivos PBIR", "arquivos do projeto"),
        ("no PBIR", "no projeto"),
        ("PBIR", "projeto"),
        ("visual.json ilegível", "arquivo do quadro ilegível"),
        ("visual.json", "arquivo do quadro"),
        ("report.json", "lista de arquivos do projeto"),
        ("bookmarks.json", "lista de botões de mostrar/esconder"),
        ("bookmark.json", "arquivo do botão de mostrar/esconder"),
        ("StaticResources/RegisteredResources", "pasta de imagens do projeto"),
        ("StaticResources", "pasta de imagens do projeto"),
        ("recurso registrado", "imagem guardada no projeto"),
        ("recursos registrados", "imagens guardadas no projeto"),
        ("Recurso registrado", "Imagem guardada no projeto"),
        ("Recursos registrados", "Imagens guardadas no projeto"),
        ("em base64", "dentro do arquivo"),
        ("base64", "dentro do arquivo"),
        ("em TMDL", "no modelo"),
        ("TMDL", "modelo"),
        ("documento completo", "tudo que o Power BI precisa"),
        ("diagnóstico", "aviso"),
        ("Diagnóstico", "Aviso"),
    )
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def _show_problem(title: str, error: Any, action: str) -> None:
    """Erro simples na frente; o recado técnico fica em detalhes."""
    detail = str(error).strip()
    plain = _plain_text(detail)
    # Recados curtos e já escritos para a pessoa continuam visíveis.
    if plain and len(plain) <= 240 and "/" not in plain and "Traceback" not in plain:
        st.error(f"{title}. {plain} {action}".strip())
    else:
        st.error(f"{title}. {action}")
    if detail and detail != plain:
        with st.expander("Detalhes técnicos (só se precisar mostrar para alguém)"):
            st.code(detail)


def _show_success(message: Any) -> None:
    """Sucesso simples; caminho da cópia de segurança vai para detalhes.

    Guarda recado para depois do rerun: sem isso a confirmação
    sumia e a pessoa repetia a ação achando que não salvou.
    """
    st.session_state["studio_flash"] = str(message)
    text = _plain_text(message)
    backup = ""
    if " Backup: " in text:
        text, backup = text.split(" Backup: ", 1)
    text = re.sub(r"\s+", " ", text).strip()
    st.success(text)
    if backup:
        with st.expander("Onde ficou a cópia de segurança"):
            st.code(backup.strip())


def _plain_diagnostic(text: Any) -> tuple[str, str]:
    raw = str(text)
    low = raw.casefold()
    if "sem visual.json" in low or "arquivo solto" in low:
        return (
            "Tem um quadro incompleto no projeto. Ele continua na lista, "
            "mas não dá para editar por aqui.",
            "Se esse quadro não aparece no Power BI, pode ignorar. "
            "Se aparece, abra o projeto no Desktop, salve de novo e volte aqui.",
        )
    if "ilegível" in low or "ilegiv" in low:
        return (
            "Tem um arquivo do projeto que não deu para ler.",
            "Feche o Power BI Desktop, confira se o projeto abriu certo lá "
            "e tente de novo. Nada foi gravado por causa deste aviso.",
        )
    if "órfão" in low or "fora de bookmarks" in low:
        return (
            "Tem um botão de mostrar/esconder solto, sem ligação com a lista.",
            "Ele não quebra o relatório. Se não usa esse botão, pode ignorar; "
            "se usa, recrie o botão na aba Botões que mostram/escondem.",
        )
    if "sem arquivo" in low or "sem entrada" in low or "sem registro" in low:
        return (
            "Tem uma imagem ou fundo citado no projeto, mas o arquivo não está lá.",
            "Confira se a imagem aparece no Power BI. Se não aparece, "
            "suba a imagem de novo na seção Colar um desenho ou crie a peça outra vez.",
        )
    if "não encontrado" in low or "nao encontrado" in low:
        return (
            "Falta um arquivo do projeto.",
            "Confira se você abriu o projeto certo e se a pasta dele está completa.",
        )
    return (
        _plain_text(raw),
        "Se o relatório abre normal no Power BI, pode seguir. "
        "Se algo sumiu na tela, volte à cópia de segurança mais recente.",
    )


def _show_diagnostic(text: Any) -> None:
    message, action = _plain_diagnostic(text)
    st.warning(f"{message} {action}")
    if str(text).strip() != message:
        with st.expander("Detalhes técnicos deste aviso"):
            st.code(str(text))


def _tab_intro(step: str, title: str, what: str, next_step: str, real: str) -> None:
    """Uma frase por aba; o resto fica recolhido em Saiba mais."""
    st.caption(what)
    with st.expander("Saiba mais"):
        st.caption(f"Próximo passo: {next_step}")
        st.caption(real)


_LAST_PROJECT_FILE = Path(__file__).with_name(".studiobi-ultimo-projeto.txt")


def _initial_pbip() -> str:
    """Reabre no último projeto usado, sem a pessoa procurar de novo."""
    try:
        remembered = _LAST_PROJECT_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        remembered = ""
    if remembered and Path(remembered).is_file():
        return remembered
    return str(default_pbip_path())


def _remember_pbip(path: str) -> None:
    try:
        if _LAST_PROJECT_FILE.read_text(encoding="utf-8").strip() == path:
            return
    except OSError:
        pass
    try:
        _LAST_PROJECT_FILE.write_text(path, encoding="utf-8")
    except OSError:
        pass


_COMPONENT_HELP = {
    "textbox": ("Caixa de texto", "Um título ou recado escrito na página.", "Título da página"),
    "basicShape": ("Forma", "Um retângulo colorido para destacar uma área.", ""),
    "actionButton": ("Botão", "Um botão para a pessoa clicar e ir a outra página ou mostrar algo.", "Abrir"),
    "image": ("Imagem", "Uma imagem que já está guardada no projeto.", ""),
    "pageNavigator": ("Índice de páginas", "Botões prontos para trocar de página.", ""),
    "bookmarkNavigator": ("Botões de mostrar/esconder", "Botões prontos para mostrar e esconder partes da página.", ""),
    "visualGroup": ("Grupo", "Uma caixa para juntar vários quadros e mover tudo junto.", "Novo grupo"),
    "kit_menu_lateral": ("Menu lateral", "Faixa estreita azul-marinho com botões para as páginas.", ""),
    "kit_boas_vindas": ("Título de boas-vindas", "Título grande com busca e foto no topo.", "Welcome Back, você"),
    "kit_kpi_vidro": ("Cartão de vidro", "Número grande num cartão claro e arredondado.", "41,20 Mi"),
    "kit_painel_escuro": ("Painel escuro", "Painel azul-marinho de destaque, com número chamativo.", "98,6%"),
    "kit_anel_percentual": ("Anel de percentual", "Um anel que mostra quanto já foi feito.", "85%"),
    "kit_cartao_pessoa": ("Cartão de pessoa", "Foto, nome e avaliação de uma pessoa da equipe.", "Pessoa da equipe"),
}


def _component_preview_html(kind: str, text: str, image_html: str = "") -> str:
    label, description, example = _COMPONENT_HELP.get(
        kind, (CREATABLE.get(kind, "Componente"), "Nasce pronto na página.", "")
    )
    shown = _esc(text.strip() or example or label)
    if kind == "kit_menu_lateral":
        body = ('<div style="width:58px;height:150px;background:#14245A;border-radius:16px;'
                'display:flex;flex-direction:column;align-items:center;gap:14px;padding-top:16px">'
                '<span style="width:30px;height:30px;border-radius:50%;background:#2F6BFF"></span>'
                '<span style="color:#fff">⌂</span><span style="color:#B9C6F2">▦</span>'
                '<span style="color:#B9C6F2">◉</span><span style="color:#B9C6F2">⚙</span></div>')
    elif kind == "kit_anel_percentual":
        body = ('<div style="width:112px;height:112px;border-radius:50%;display:flex;align-items:center;'
                'justify-content:center;background:conic-gradient(#2F6BFF 0 85%,#DCE4FF 85% 100%);'
                '-webkit-mask:radial-gradient(circle,transparent 57%,#000 58%);'
                'mask:radial-gradient(circle,transparent 57%,#000 58%)"></div>'
                f'<strong style="position:absolute;color:#14245A">{shown}</strong>')
        body = f'<div style="position:relative;display:flex;align-items:center;justify-content:center">{body}</div>'
    elif kind == "kit_painel_escuro":
        body = (f'<div style="background:#14245A;border-radius:18px;padding:18px;color:#fff;min-width:210px">'
                f'<small style="letter-spacing:.18em;color:#8FA3E8">DESTAQUE</small>'
                f'<div style="font-size:2rem;font-weight:800">{shown}</div>'
                '<svg viewBox="0 0 180 36" style="width:100%"><polyline points="0,24 35,24 48,8 62,32 76,24 120,24 134,6 148,34 180,24" fill="none" stroke="#39D8B4" stroke-width="3"/></svg></div>')
    elif kind == "image" and image_html:
        body = image_html
    elif kind in ("pageNavigator", "bookmarkNavigator"):
        body = ('<div style="display:flex;gap:8px"><span style="background:#2F6BFF;color:#fff;'
                'padding:9px 16px;border-radius:999px">Página 1</span><span style="background:#EEF0FA;'
                'color:#14245A;padding:9px 16px;border-radius:999px">Página 2</span></div>')
    elif kind == "visualGroup":
        body = (f'<div style="border:2px dashed #7C86AD;border-radius:16px;padding:22px;color:#14245A">'
                f'<strong>{shown}</strong><br><small>quadros dentro andam juntos</small></div>')
    elif kind == "basicShape":
        body = '<div style="width:220px;height:110px;background:#2F6BFF;border-radius:18px"></div>'
    elif kind == "actionButton":
        body = (f'<div style="background:#2F6BFF;color:#fff;padding:13px 28px;border-radius:999px;'
                f'font-weight:750">{shown}</div>')
    elif kind == "kit_cartao_pessoa":
        body = (f'<div style="background:#fff;border-radius:18px;padding:16px;color:#14245A;text-align:center;min-width:190px">'
                '<div style="width:58px;height:58px;border-radius:50%;background:#DCE4FF;margin:auto;'
                'display:flex;align-items:center;justify-content:center;font-size:1.5rem">👤</div>'
                f'<strong>{shown}</strong><br><small>★★★★★</small></div>')
    else:
        body = (f'<div style="background:rgba(255,255,255,.88);border:1px solid #DCE4FF;border-radius:18px;'
                f'padding:18px;color:#14245A;min-width:220px"><small style="letter-spacing:.14em;color:#7C86AD">'
                f'{_esc(label.upper())}</small><div style="font-size:1.65rem;font-weight:800">{shown}</div></div>')
    return (
        '<div style="background:#EEF0FA;border:1px solid #DCE4FF;border-radius:18px;'
        'padding:16px;margin:.4rem 0 .8rem">'
        f'<strong style="color:#14245A">{_esc(label)}</strong> '
        f'<span style="color:#52607F">— {_esc(description)}</span>'
        '<div style="display:flex;align-items:center;justify-content:center;min-height:150px;padding:12px">'
        f'{body}</div>'
        '<small style="color:#52607F">Prévia de exemplo.</small></div>'
    )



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
        # Fora da página/maior que a página é legítimo no BI.
        positions[visual_id] = values
    return positions


def _signature(positions: dict[str, dict[str, int | float]]) -> str:
    encoded = json.dumps(positions, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _sync_widget(key: str, disk_value: Any) -> None:
    """Campo acompanha o arquivo sem apagar o que a pessoa digitou.

    Widget com key fixa ignora value= depois da primeira vez: sem
    isto, renomear/arrastar/importar deixava valor velho na tela,
    pronto para ser regravado por cima do novo ao salvar.
    """
    marker = f"{key}__disk"
    previous_disk = st.session_state.get(marker, _SYNC_MISSING)
    current = st.session_state.get(key, _SYNC_MISSING)
    if current is _SYNC_MISSING or (
        previous_disk is not _SYNC_MISSING
        and current == previous_disk
        and disk_value != previous_disk
    ):
        st.session_state[key] = disk_value
    st.session_state[marker] = disk_value


_SYNC_MISSING = object()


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
    # Mudou no disco (Desktop, outra aba, importar): mescla por
    # quadro. Quem a pessoa não mexeu adota o disco; arrasto não
    # salvo dela continua. Descartar tudo apagava trabalho.
    baseline_key = f"{key}_baseline_positions"
    previous_baseline = st.session_state.get(baseline_key)
    changed_on_disk = False
    if (
        isinstance(previous_positions, dict)
        and isinstance(previous_baseline, dict)
        and previous_signature is not None
        and previous_signature != current_signature
        and not draft_matches_disk
    ):
        merged: dict[str, dict[str, int | float]] = {}
        for visual_id, disk_position in baseline.items():
            draft = previous_positions.get(visual_id)
            old_disk = previous_baseline.get(visual_id)
            if not isinstance(draft, dict) or not isinstance(old_disk, dict):
                merged[visual_id] = dict(disk_position)
            elif all(draft.get(f) == old_disk.get(f) for f in _POSITION_FIELDS):
                merged[visual_id] = dict(disk_position)
            elif all(disk_position.get(f) == old_disk.get(f) for f in _POSITION_FIELDS):
                merged[visual_id] = {
                    f: draft.get(f, disk_position[f]) for f in _POSITION_FIELDS
                }
            else:
                # Os dois mexeram no mesmo quadro: fica o rascunho
                # da pessoa e avisa, em vez de apagar calado.
                merged[visual_id] = {
                    f: draft.get(f, disk_position[f]) for f in _POSITION_FIELDS
                }
                changed_on_disk = True
        editor = state.get("editor_state") if isinstance(state.get("editor_state"), dict) else {}
        state["editor_state"] = {
            "selected_id": editor.get("selected_id"),
            "selected_ids": editor.get("selected_ids"),
            "positions": merged,
        }
    if not isinstance(state.get("editor_state"), dict):
        selected_id = visuals[0]["id"] if visuals else None
        state["editor_state"] = {
            "selected_id": selected_id,
            "positions": baseline,
        }
    st.session_state[baseline_key] = {
        visual_id: dict(position) for visual_id, position in baseline.items()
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
    if palette_key == "arquivo":
        st.session_state["accent_choice"] = st.session_state.get(
            "_file_accent", "#118DFF"
        )
    else:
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

    Só arrumação, margem e espaçamento chamam isto: são os controles
    de lugar e tamanho. Fundo e paleta não reorganiza nada — cada
    controle mexe só no que é dele. Por isso o fundo nem entra na
    conta das posições ("limpo" fixo, só para validar o parâmetro).
    """
    try:
        positions = calculate_page_layout(
            report_dir,
            page_id,
            st.session_state["layout_choice"],
            "limpo",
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
    outline = f'3px solid {c["accent"]}' if selected else "1px solid rgba(128,128,128,.35)"
    note_html = (
        f'<div style="color:{c["muted"]};font-size:.68rem;'
        f'line-height:1.35;margin-top:.55rem">{_esc(c["note"])}</div>'
        if c.get("note") else ""
    )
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
      padding:1.05rem 1.1rem 1rem;min-height:300px;box-sizing:border-box;
      font-family:{_font_stack('Segoe UI')}">
      <div style="color:{c['foreground']};font-family:{title_font};
        font-size:1.85rem;line-height:1.12;margin:.3rem 0 .25rem">{_esc(c['label'])}</div>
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
        <div style="width:64px;height:5px;border-radius:999px;background:{c['accent']};
          margin-top:.45rem"></div>
      </div>
      {note_html}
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
    accent = concept["accent"]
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
        # Igual ao gravado: um rótulo só (o do bloco), número
        # dimensionado para caber e barrinha na esquerda. Nada de
        # segundo rótulo nem faixa embaixo que o BI não desenha.
        values = ("42,10 Mi", "4,35 Mi", "78,40 Mil", "6,80 Mil")
        return (
            f'<div style="border-left:4px solid {accent};padding-left:8px;'
            f'margin-top:.3rem;color:{concept["card_foreground"]};'
            f'font-family:{_font_stack(concept.get("number_font", "Segoe UI Bold"))};'
            f'font-size:clamp(.95rem,1.7vw,1.45rem);font-weight:700;line-height:1.12;'
            f'white-space:nowrap;overflow:hidden">'
            f'{values[index % len(values)]}</div>'
        )
    if "pie" in vtype.lower() or "donut" in vtype.lower():
        stops = ", ".join(
            f"{colors[j % len(colors)]} {a}% {b}%"
            for j, (a, b) in enumerate(((0, 42), (42, 68), (68, 86), (86, 100)))
        )
        legend = "".join(
            f'<div style="display:flex;align-items:center;gap:.35rem;'
            f'font-size:.62rem;color:{concept.get("legend_color") or concept["card_foreground"]}">'
            f'<span style="width:.55rem;height:.55rem;border-radius:.18rem;'
            f'background:{colors[j % len(colors)]};flex:none"></span>'
            f'Categoria {j + 1} · {pct}%</div>'
            for j, pct in enumerate((42, 26, 18, 14))
        )
        # Pizza é cheia; só a rosca ganha furo, no tamanho gravado.
        mask = ""
        if "donut" in vtype.lower():
            ratio = (visual.get("format") or {}).get("inner_radius_ratio")
            try:
                ratio = float(ratio)
            except (TypeError, ValueError):
                ratio = 65.0
            if ratio <= 1:
                ratio *= 100
            ratio = min(max(ratio, 5.0), 95.0)
            mask = (
                f'-webkit-mask:radial-gradient(circle,transparent {ratio:.0f}%,#000 {ratio + 1:.0f}%);'
                f'mask:radial-gradient(circle,transparent {ratio:.0f}%,#000 {ratio + 1:.0f}%)'
            )
        return (
            f'<div style="display:flex;align-items:center;gap:.8rem;'
            f'margin-top:.5rem">'
            f'<div style="width:min(42%,6.5rem);aspect-ratio:1;border-radius:50%;'
            f'flex:none;background:conic-gradient({stops});{mask}"></div>'
            f'<div style="display:grid;gap:.28rem">{legend}</div></div>'
        )
    vlow = vtype.lower()
    if "bar" in vlow and "column" not in vlow:
        # Barra deitada, não coluna em pé.
        widths = (88, 64, 76, 48)
        rows = "".join(
            f'<div style="display:flex;align-items:center;gap:.4rem">'
            f'<span style="font-size:.58rem;color:{concept["card_muted"]};'
            f'width:2.2rem;text-align:right">Cat {j + 1}</span>'
            f'<span style="height:.72rem;width:{w}%;background:{accent};'
            f'border-radius:0 5px 5px 0"></span></div>'
            for j, w in enumerate(widths)
        )
        return f'<div style="display:grid;gap:.42rem;margin-top:.7rem">{rows}</div>'
    if "lineand" in vlow:
        # Combinado: coluna embaixo, linha por cima.
        cols = "".join(
            f'<rect x="{x}" y="{78 - h}" width="18" height="{h}" '
            f'fill="{accent}" opacity="0.75"/>'
            for x, h in ((18, 42), (58, 58), (98, 48), (138, 66))
        )
        return (
            f'<svg viewBox="0 0 166 84" style="width:100%;height:62%;'
            f'margin-top:.7rem;display:block">{cols}'
            f'<polyline points="27,30 67,20 107,26 147,12" fill="none" '
            f'stroke="{colors[1] if len(colors) > 1 else accent}" '
            f'stroke-width="3" stroke-linejoin="round"/></svg>'
        )
    if "line" in vlow or "area" in vlow or "scatter" in vlow:
        points = "8,64 38,44 68,54 98,28 128,38 158,16"
        if "scatter" in vlow and "line" not in vlow:
            series = "".join(
                f'<circle cx="{x}" cy="{y}" r="4" fill="{accent}"/>'
                for x, y in (pair.split(",") for pair in points.split())
            )
        else:
            fill = (
                f'<polygon points="8,78 {points} 158,78" '
                f'fill="{accent}" opacity="0.32"/>'
                if "area" in vlow else ""
            )
            series = (
                fill
                + f'<polyline points="{points}" fill="none" '
                f'stroke="{accent}" stroke-width="3" stroke-linejoin="round"/>'
            )
        return (
            f'<svg viewBox="0 0 166 84" style="width:100%;height:62%;'
            f'margin-top:.7rem;display:block">{series}</svg>'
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
      <div style="color:{c.get('on_principal') or c['accent']};font-size:.7rem;font-weight:800;
        letter-spacing:.24em">PRÉVIA · {_esc(c['label'].upper())} · 60 30 10</div>
      <div style="color:{c['foreground']};font-family:{title_font};
        font-size:2.3rem;line-height:1.12;margin:.35rem 0 .2rem">{
        'Welcome Back, <em style="font-family:Georgia,serif;color:'
        + c['accent'] + '">você</em>'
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
                 "caption": "…e o menu some.",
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
                 "caption": "…e troca de novo.",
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
                 "caption": "…passo 3.",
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
    <div style="font-family:'Segoe UI',system-ui,sans-serif;background:transparent;
      border:1.5px dashed rgba(120,130,180,.35);border-radius:20px;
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
        st.session_state["flow_concept_applied"] = True
        st.session_state["flow_saved_any"] = True
        st.session_state["concept_applied"] = (
            f"{message} Backup: {backup_path}" if backup_path else message
        )



st.set_page_config(page_title="Layout BI Studio", layout="wide")
_flash = st.session_state.pop("studio_flash", None)
if _flash:
    _flash_text = _plain_text(_flash)
    if " Backup: " in _flash_text:
        _flash_text = _flash_text.split(" Backup: ", 1)[0]
    st.success(re.sub(r"\s+", " ", _flash_text).strip())
_action_error_top = st.session_state.pop("studio_action_error", None)
if _action_error_top:
    st.error(_plain_text(_action_error_top))
st.markdown(
    """
    <style>
      .stApp {
        background:
          radial-gradient(circle at 12% -10%, rgba(255,43,214,.20), transparent 34rem),
          radial-gradient(circle at 92% 0%, rgba(0,245,255,.16), transparent 30rem),
          linear-gradient(160deg, #090B14 0%, #0D1020 55%, #120A24 100%);
      }
      .block-container { padding-top: 3.4rem; padding-bottom: 3rem; max-width: 1500px; }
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
        margin: .1rem 0 .15rem; font-size: 1.9rem; line-height: 1.05;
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
      .studio-intro {
        background: linear-gradient(120deg, rgba(0,194,255,.16), rgba(255,43,214,.12));
        border: 1px solid rgba(0,245,255,.38); border-radius: 1rem;
        padding: 1rem 1.15rem; margin: .2rem 0 1rem; color: #F4F7FF;
      }
      .studio-intro-step { color:#00F5FF; font-size:.76rem; font-weight:800; letter-spacing:.18em; text-transform:uppercase; }
      .studio-intro-title { font-size:1.55rem; font-weight:800; margin:.15rem 0 .35rem; }
      .studio-intro p { margin:.25rem 0; color:#D8DFF7; }
      .studio-intro-real { color:#9AA6CF !important; font-size:.92rem; }
      .studio-flow { display:grid; gap:.45rem; margin:.6rem 0; }
      .studio-flow div { border:1px solid rgba(122,140,255,.28); border-radius:.7rem; padding:.55rem .7rem; color:#B9C2E4; }
      .studio-flow .done { color:#D9FFE9; border-color:rgba(57,216,180,.55); }
      .studio-flow .now { color:#fff; border-color:#00F5FF; background:rgba(0,194,255,.16); font-weight:750; }

    </style>
    <div class="studio-hero">
      <h1>Layout BI Studio</h1>
      <p>Arruma, escolhe a cara e salva. Nada muda antes de salvar.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Seu relatório")
    if "pbip_path" not in st.session_state:
        st.session_state["pbip_path"] = _initial_pbip()
    st.text_input("Arquivo do projeto (.pbip)", key="pbip_path", help="É o mesmo arquivo que você abre no Power BI Desktop. A ferramenta lembra o último usado.")
    st.button(
        "Procurar outro...",
        on_click=lambda: st.session_state.update(
            {"pbip_path": choose_pbip_file() or st.session_state["pbip_path"]}
        ),
    )
    backup_enabled = st.checkbox("Cópia de segurança ao salvar", value=True, help="Recomendado: se algo sair errado, dá para voltar.")

try:
    report_dir = resolve_pbip_report(st.session_state["pbip_path"])
    pages = project_summary(report_dir)
    _remember_pbip(st.session_state["pbip_path"])
except (OSError, ValueError, json.JSONDecodeError) as error:
    _show_problem("Não deu para abrir esse projeto", error, "Use Procurar outro… e escolha o arquivo .pbip do projeto.")
    st.stop()

# Projeto recém-aberto mostra as cores dele, não as da sessão:
# conceito, paleta e fundo escolhidos no projeto anterior não
# atravessam para este. Só muda de cor quem escolher de propósito
# (Cores da prévia / Ver prévia / Aplicar esta cara).
_file_palette = pages[0].get("palette") or {}
st.session_state["_file_accent"] = _file_palette.get("accent", "#118DFF")
if st.session_state.get("_opened_report_dir") != str(report_dir):
    st.session_state["_opened_report_dir"] = str(report_dir)
    st.session_state["palette_choice"] = "arquivo"
    st.session_state["pattern_choice"] = "arquivo"
    st.session_state["accent_choice"] = st.session_state["_file_accent"]
    for _stale in (
        "concept_selected", "flow_concept_applied", "flow_layout_saved",
        "flow_component_created", "flow_saved_any", "svg_edit",
        "svg_edit_code", "svg_edit_error",
    ):
        st.session_state.pop(_stale, None)
    for _key in list(st.session_state.keys()):
        if str(_key).endswith("_config_baseline"):
            del st.session_state[_key]

page_by_id = {page["id"]: page for page in pages}
page_ids = list(page_by_id)
with st.sidebar:
    st.divider()
    page_id = st.selectbox(
        "Página",
        options=page_ids,
        key=f"page_choice_{hashlib.sha256(str(report_dir).encode()).hexdigest()[:10]}",
        format_func=lambda value: (
            f"{page_by_id[value]['name']} · {page_by_id[value]['visual_count']} quadros"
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
    _show_problem("Não deu para ler os quadros desta página", error, "Abra o projeto no Power BI Desktop, salve lá e volte aqui. Nada foi gravado.")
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
        f"Alguém mexeu nas páginas {changed_names} fora daqui, no mesmo "
        "quadro que você estava arrumando. Mantive o seu rascunho; "
        "confira antes de salvar."
    )


# Fluxo guiado: onde a pessoa está e qual é o próximo passo sugerido.
_flow_layout_done = bool(
    st.session_state.get("flow_layout_saved")
    or any(
        drafts_by_page[pid].get(vid) != baseline_by_page[pid].get(vid)
        for pid in drafts_by_page
        for vid in drafts_by_page[pid]
    )
)
_flow_concept_done = bool(
    st.session_state.get("flow_concept_applied")
    or st.session_state.get("concept_selected")
)
try:
    _flow_interactions = list_interactions(report_dir)
except (OSError, ValueError):
    _flow_interactions = []
_flow_components_done = bool(
    st.session_state.get("flow_component_created") or _flow_interactions
)
_flow_saved_done = bool(st.session_state.get("flow_saved_any"))
_flow_steps = [
    ("1 · Abrir", True, ""),
    ("2 · Arrumar a página", _flow_layout_done, ""),
    ("3 · Escolher a cara", _flow_concept_done, ""),
    ("4 · Peças e botões (opcional)", _flow_components_done, ""),
    ("5 · Salvar e conferir", _flow_saved_done, ""),
]
_flow_now = next((i for i, step in enumerate(_flow_steps) if not step[1]), len(_flow_steps) - 1)
with st.sidebar:
    st.divider()
    st.markdown("**Seu caminho**")
    _flow_html = []
    for _i, (_label, _done, _hint) in enumerate(_flow_steps):
        _cls = "done" if _done else ("now" if _i == _flow_now else "")
        _mark = "✓ " if _done else ("→ " if _i == _flow_now else "")
        _flow_html.append(
            f'<div class="{_cls}">{_mark}{_esc(_label)}</div>'
        )
    st.markdown(
        '<div class="studio-flow">' + "".join(_flow_html) + "</div>",
        unsafe_allow_html=True,
    )
    st.caption("Não precisa fazer tudo.")


tab_layout, tab_conceitos, tab_objetos, tab_interacoes, tab_json = st.tabs(
    ["2 · Arrumar a página", "3 · Escolher a cara", "4 · Peças prontas", "4 · Botões que mostram/escondem",
     "Cópia completa"]
)

with tab_layout:
    _tab_intro(
        "Passo 2",
        "Arrumar a página",
        "Arraste os quadros para o lugar certo e clique em Salvar.",
        "quando estiver do seu gosto, clique em Salvar esta página, no fim da tela.",
        "Os títulos, lugares e tamanhos são os da sua página de verdade. "
        "Os números dentro dos quadros são de exemplo: o valor real só aparece no Power BI.",
    )
    _margin_cap = max(min(page_width, page_height) // 2 - 1, 0)
    _gap_cap = max(min(page_width, page_height) // 2, 0)
    st.session_state.setdefault("layout_choice", _LAYOUT_OPTIONS[0])
    st.session_state.setdefault("pattern_choice", "arquivo")
    st.session_state.setdefault("palette_choice", "arquivo")
    st.session_state.setdefault(
        "accent_choice", st.session_state.get("_file_accent", "#118DFF")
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
    toolbar = st.columns(3)
    with toolbar[0]:
        layout_choice = st.selectbox(
            "Jeito de organizar",
            options=_LAYOUT_OPTIONS,
            format_func=lambda value: LAYOUTS[value],
            key="layout_choice",
            on_change=_auto_arrange,
            args=_config_args,
            help="Muda só o lugar e o tamanho dos quadros na prévia, na hora. Não muda fundo nem cor. Só grava ao salvar.",
        )
    with toolbar[1]:
        # Sem on_change de propósito: trocar o fundo muda só o fundo
        # da prévia (o Streamlit redesenha sozinho). Nada de
        # reorganizar posição nem recolorir quadro junto.
        pattern_choice = st.selectbox(
            "Fundo da página",
            options=_PATTERN_OPTIONS,
            format_func=lambda value: (
                "Como está no arquivo" if value == "arquivo" else PATTERNS[value]
            ),
            key="pattern_choice",
            help="Começa como está no arquivo. Muda só o fundo da prévia, na hora — não mexe no lugar nem na cor dos quadros. Para gravar só o fundo, use a aba Escolher a cara.",
        )
    with toolbar[2]:
        palette_choice = st.selectbox(
            "Cores da prévia",
            options=_PALETTE_OPTIONS,
            format_func=lambda value: (
                "Como está no arquivo" if value == "arquivo"
                else PALETTES[value]["label"]
            ),
            key="palette_choice",
            on_change=_sync_palette_accent,
            help="Começa como está no arquivo. Muda só a cor da prévia, na hora — não mexe no lugar dos quadros nem no desenho do fundo. Para gravar, use a aba Escolher a cara.",
        )
    _preview_palette = (
        page.get("palette") or {} if palette_choice == "arquivo"
        else PALETTES[palette_choice]
    )
    _swatches = "".join(
        f'<span style="background:{color}"></span>'
        for color in _preview_palette.get("colors", [])
    )
    st.markdown(
        f'<div class="studio-swatches">{_swatches}</div>',
        unsafe_allow_html=True,
    )

    with st.expander("Ajustes finos (opcional): margem, espaço e título"):
        settings = st.columns(4)
        with settings[0]:
            st.number_input(
                "Margem da borda",
                min_value=0,
                max_value=_margin_cap,
                key="margin_choice",
                on_change=_auto_arrange,
                args=_config_args,
                help="Reorganiza a prévia na hora. Só grava ao salvar.",
            )
        with settings[1]:
            st.number_input(
                "Espaço entre quadros",
                min_value=0,
                max_value=_gap_cap,
                key="gap_choice",
                on_change=_auto_arrange,
                args=_config_args,
                help="Reorganiza a prévia na hora. Só grava ao salvar.",
            )
        with settings[2]:
            accent_color = st.color_picker(
                "Cor que chama atenção",
                key="accent_choice",
                help="Muda o destaque da prévia na hora.",
            )
        with settings[3]:
            report_title = st.text_input(
                "Título que aparece na prévia",
                value=page["name"],
                max_chars=80,
                key=f"title_{hashlib.sha256(str(report_dir).encode()).hexdigest()[:10]}_{page_id}",
            )

    first_visual_id = visuals[0]["id"] if visuals else None
    actions = st.columns([1, 1, 2])
    with actions[0]:
        st.button(
            "Organizar para mim",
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
            help="Arruma os quadros do jeito escolhido acima. Ainda é rascunho: só grava ao salvar.",
        )
    with actions[1]:
        st.button(
            "Voltar ao que estava",
            disabled=not visuals,
            on_click=_reset_page,
            args=(canvas_key, selected_widget_key, first_visual_id, baseline),
            help="Volta posições e configurações ao estado em que a página foi aberta (ou ao último salvar).",
        )
    with actions[2]:
        st.caption("Arraste para mover; puxe o canto para mudar o tamanho.")

    action_error = st.session_state.pop("studio_action_error", None)
    if action_error:
        _show_problem("Não deu para concluir", action_error, "Confira a página e tente de novo. Nada foi gravado.")

    palette = dict(_preview_palette)
    palette["accent"] = accent_color
    # "Como está no arquivo": a formatação lida do projeto manda.
    # Paleta escolhida de propósito: ela pinta a prévia, então as
    # cores gravadas saem da frente (tamanho/fonte/forma ficam).
    _color_keys = {
        "background", "border", "title_color", "series_colors",
        "slice_border_color", "legend_color", "labels_color",
        "axis_color", "cat_axis_color", "grid_color", "value_color",
        "card_label_color", "accent_color", "filter_label_color",
        "filter_value_color", "filter_box_background",
        "filter_box_border", "filter_pill_background",
        "filter_pill_color", "filter_arrow_color",
    }
    canvas_objects = [
        {
            "id": visual["id"],
            "label": visual["label"],
            "type": visual["type"],
            "kind": visual["category"],
            "position": visual["position"],
            "format": (
                visual.get("format") or {}
                if palette_choice == "arquivo"
                else {
                    key: value
                    for key, value in (visual.get("format") or {}).items()
                    if key not in _color_keys
                }
            ),
        }
        for visual in visuals
        # Grupo aparece e arrasta como um só; filho tem posição
        # relativa ao grupo, desenhar solto mostraria lugar errado.
        if not visual.get("parent_group")
    ]
    layout_canvas(
        page_title=report_title.strip() or page["name"],
        page_width=page_width,
        page_height=page_height,
        objects=canvas_objects,
        palette=palette,
        pattern=pattern_choice,
        page_background=page.get("background_detail") or {},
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

    with st.expander("Alinhar vários quadros de uma vez (opcional)"):
        st.multiselect(
            "Quadros escolhidos",
            options=[visual["id"] for visual in visuals],
            default=selected_ids,
            format_func=lambda value: (
                f"{visual_by_id[value]['label']} · {_visual_type_label(visual_by_id[value]['type'])}"
            ),
            key=f"{canvas_key}_multi",
            on_change=_set_multi_selection,
            args=(canvas_key, selected_widget_key),
            help="Segure Ctrl e clique nos quadros, ou escolha aqui na lista.",
        )
        alignment = st.columns(6)
        alignment_actions = (
            ("Esquerda", "left"),
            ("Meio ↔", "center_h"),
            ("Direita", "right"),
            ("Topo", "top"),
            ("Meio ↕", "center_v"),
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
                "Espalhar ↔",
                key=f"{canvas_key}_dist_h",
                disabled=len(selected_ids) < 3,
                on_click=_apply_distribution,
                args=(canvas_key, selected_widget_key, "horizontal"),
            )
        with sizing[1]:
            st.button(
                "Espalhar ↕",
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
                "Igualar tamanho",
                key=f"{canvas_key}_size_both",
                disabled=len(selected_ids) < 2,
                on_click=_match_sizes,
                args=(canvas_key, selected_widget_key, "both"),
            )

    if selected_id in visual_by_id:
        st.markdown("**Quadro escolhido**")
        _selected = visual_by_id[selected_id]
        _pos = draft_positions[selected_id]
        st.markdown(
            f'<div class="studio-selected"><strong>{_selected["label"]}</strong> · '
            f'{_visual_type_label(_selected["type"])}<br>'
            f'<small>{int(_pos["width"])} × {int(_pos["height"])}</small></div>',             unsafe_allow_html=True,
        )
        st.selectbox(
            "Outro quadro",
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
            "x": "Distância da esquerda",
            "y": "Distância do topo",
            "width": "Largura",
            "height": "Altura",
        }
        for index, field in enumerate(_POSITION_FIELDS):
            # Fora da página e maior que a página são legítimos:
            # o campo aceita o valor real do arquivo.
            minimum = 1 if field in ("width", "height") else -10000
            maximum = 10000
            widget_key = _position_widget_key(canvas_key, selected_id, field)
            with coordinates[index]:
                st.number_input(
                    coordinate_labels[field],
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
    _save_cols = st.columns([1, 2])
    with _save_cols[0]:
        if st.button(
            "Salvar",
            type="primary",
            disabled=not changed_positions_by_page,
            help="Grava o lugar e o tamanho dos quadros de todas as páginas mexidas, com uma cópia de segurança só.",
        ):
            try:
                backup_path = create_backup(report_dir) if backup_enabled else None
                updated_by_page = save_pages_visual_positions(
                    report_dir, changed_positions_by_page,
                )
            except (OSError, ValueError) as error:
                _show_problem("Não deu para salvar", error, "Feche o Power BI Desktop e tente de novo.")
            else:
                for saved_page_id in updated_by_page:
                    saved_canvas_key = _canvas_key_for_page(report_dir, saved_page_id)
                    st.session_state[f"{saved_canvas_key}_baseline_signature"] = _signature(
                        drafts_by_page[saved_page_id]
                    )
                    _update_config_baseline(saved_canvas_key)
                st.session_state["flow_layout_saved"] = True
                st.session_state["flow_saved_any"] = True
                updated_count = sum(updated_by_page.values())
                _show_success(
                    f"Salvo: {updated_count} quadro(s). Reabra no Power BI para conferir."
                    + (f" Backup: {backup_path}" if backup_path else "")
                )
                st.rerun()
    with _save_cols[1]:
        st.caption("Feche o Power BI antes de salvar; reabra depois para conferir.")


with tab_conceitos:
    _tab_intro(
        "Passo 3",
        "Escolher a cara do relatório",
        "Escolha uma cara pronta, veja a prévia e aplique.",
        "clique em Ver prévia, confira na sua página e depois em Aplicar esta cara.",
        "A prévia usa os quadros e títulos da sua página de verdade. "
        "Os números são de exemplo, só para ver a cara.",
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
                    "✓ Você está vendo esta"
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
        _show_success(_concept_applied)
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
                f"Aplicar esta cara: {CONCEPTS[_selected_concept]['label']}",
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
                    "Grava as cores, o fundo e a cara de cada quadro no projeto, "
                    "com cópia de segurança. Não mexe no lugar dos quadros."
                ),
            )
        with _apply_columns[1]:
            st.caption("Feche o Power BI antes de aplicar; reabra depois para conferir.")


    with st.expander("Usar o fundo e as cores que escolhi na página (opcional)"):
        def _gravar(somente_fundo: bool) -> None:
            try:
                backup_path = create_backup(report_dir) if backup_enabled else None
                if somente_fundo:
                    message = apply_background(
                        report_dir, palette_choice, pattern_choice, report_title,
                    )
                else:
                    message = apply_appearance(
                        report_dir,
                        palette_choice,
                        pattern_choice,
                        accent_color,
                        report_title,
                    )
            except (OSError, ValueError) as error:
                _show_problem("Não deu para gravar", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
            else:
                if backup_path:
                    _show_success(f"{message} Backup: {backup_path}")
                else:
                    _show_success(message)
                st.rerun()

        _sem_escolha = palette_choice == "arquivo" or pattern_choice == "arquivo"
        if _sem_escolha:
            st.caption(
                "Para gravar, escolha antes um fundo e uma cor na aba "
                "Arrumar a página. Como está no arquivo já está gravado."
            )
        _gravar_cols = st.columns(2)
        with _gravar_cols[0]:
            if st.button(
                "Gravar só o fundo",
                disabled=_sem_escolha or not report_title.strip(),
                help="Grava só o fundo escolhido. Não mexe no lugar, no tamanho nem na cor dos quadros.",
            ):
                _gravar(somente_fundo=True)
        with _gravar_cols[1]:
            if st.button(
                "Gravar fundo e cores",
                disabled=_sem_escolha or not report_title.strip(),
                help="Grava fundo e cores escolhidos por você. Não mexe no lugar dos quadros.",
            ):
                _gravar(somente_fundo=False)


with tab_objetos:
    # ------------------------------------------------------------------
    # Todos os objetos do BI: inventário completo, edição de qualquer
    # objeto, criar componente, bookmarks, página, tema e recursos.
    # Nada some silenciosamente: tipo desconhecido e pasta quebrada
    # aparecem na lista com diagnóstico.
    # ------------------------------------------------------------------
    _tab_intro(
        "Passo 4 · opcional",
        "Peças prontas e tudo que tem na página",
        "Renomeie, mude ou crie peças — uma coisa de cada vez, nas abas abaixo.",
        "escolha uma peça na lista, veja a prévia e clique em Criar nesta página.",
        "A lista é do seu projeto de verdade. Nas prévias, número e foto são de exemplo.",
    )
    try:
        _inventory = inventory(report_dir)
        _coverage = coverage(_inventory)
    except (OSError, ValueError) as error:
        _show_problem("Não deu para listar o que tem no relatório", error, "Confira se o projeto está completo e tente de novo.")
        _inventory = None
        _coverage = None

    if _inventory is not None:
        (_sub_renomear, _sub_mudar, _sub_criar, _sub_svg, _sub_tudo) = st.tabs(
            ["Renomear", "Mudar uma peça", "Criar peça", "Desenho (SVG)", "Tudo que tem"]
        )
        with _sub_tudo:
            _counts = _inventory["counts"]
            st.caption(
                f"{_counts['pages']} página(s) · {_counts['objects']} peça(s) · "
                f"{_counts['bookmarks']} botão(ões) de mostrar/esconder · "
                f"{_counts['resources']} imagem(ns)/fundo(s)"
            )
            with st.expander("Detalhes: o que entra na cópia completa e o que não dá para mudar aqui"):
                st.caption(
                    "Na cópia completa entra tudo: páginas, gráficos de qualquer "
                    "tipo, grupos, botões de mostrar/esconder, cores e imagens — "
                    "a imagem vai dentro do arquivo da cópia."
                )
                st.caption(
                    "Tipos de quadro que existem no seu projeto hoje: "
                    f"{', '.join(_visual_type_label(t) for t in _coverage['types'])}. "
                    "Isso não é limite: a cópia leva qualquer gráfico que existir — "
                    "rosca, linha, mapa, tabela, funil, medidor e os outros."
                )
                st.caption("Não dá para mudar aqui: o número e o campo de cada gráfico (isso é do modelo de dados) e quadro incompleto. O resto você edita.")
            for _diag in _inventory["diagnostics"]:
                _show_diagnostic(_diag)

            _rows = []
            _detail_rows = []
            for _page in _inventory["pages"]:
                for _obj in _page["objects"]:
                    _pos = _obj.get("position") or {}
                    _rows.append({
                        "Página": _page["name"],
                        "Peça": _obj.get("name") or _obj["label"],
                        "O que é": _visual_type_label(_obj["type"]),
                        "Começa escondida": "sim" if _obj.get("is_hidden") else "não",
                        "Dá para editar": "sim" if _obj.get("document") else "não — veja o aviso acima",
                    })
                    _detail_rows.append({
                        "Página": _page["name"],
                        "Peça": _obj.get("name") or _obj["label"],
                        "Tipo": _obj["type"],
                        "Código interno": _obj["id"],
                        "Grupo": _obj.get("parent_group") or "",
                        "Distância da esquerda": _pos.get("x"),
                        "Distância do topo": _pos.get("y"),
                        "Largura": _pos.get("width"), "Altura": _pos.get("height"),
                        "Quem fica na frente": _pos.get("z"),
                        "Aviso": _obj.get("diagnostic") or "",
                    })
            st.markdown("**Tudo que tem no relatório**")
            st.dataframe(_rows, use_container_width=True, hide_index=True)
            with st.expander("Detalhes técnicos da lista (código interno e medidas)"):
                st.dataframe(_detail_rows, use_container_width=True, hide_index=True)
        with _sub_renomear:
            # --------------------------------------------------------------
            # Renomear olhando tudo: lista corrida de páginas, peças e
            # botões de mostrar/esconder; clicou, edita ao lado com
            # prévia; também dá para editar direto na linha e trocar
            # texto em lote vendo antes/depois. Só o nome visível muda.
            # --------------------------------------------------------------
            st.caption("Clique numa linha e mude o nome ao lado. Só muda o nome que aparece.")
            _rename_flash = st.session_state.pop("rename_flash", None)
            if _rename_flash:
                _show_success(_rename_flash)
            try:
                _rename_all = rename_entries(report_dir)
            except (OSError, ValueError) as error:
                _show_problem("Não deu para montar a lista de nomes", error, "Confira se o projeto está completo e tente de novo.")
                _rename_all = []

            def _rename_kind_label(entry):
                if entry["kind"] == "page":
                    return "Página"
                if entry["kind"] == "bookmark":
                    return "Botão de mostrar/esconder"
                return _visual_type_label(entry["type"])

            def _rename_where(entry):
                if entry["kind"] == "page":
                    return "Aba da página"
                if entry["page_name"]:
                    return entry["page_name"]
                return "Relatório inteiro"

            def _rename_save(changes, done_message):
                try:
                    _backup = (
                        f" Backup: {create_backup(report_dir)}"
                        if backup_enabled else ""
                    )
                    _result = rename_many(report_dir, changes)
                except (OSError, ValueError) as error:
                    _show_problem(
                        "Não deu para renomear", error,
                        "Confira o nome e tente de novo. Nada foi gravado.",
                    )
                    return
                if _result["count"]:
                    st.session_state["rename_flash"] = (
                        done_message.format(count=_result["count"]) + _backup
                    )
                    st.session_state["flow_saved_any"] = True
                else:
                    st.session_state["rename_flash"] = "Nenhum nome mudou."
                st.rerun()

            if _rename_all:
                _filter_cols = st.columns([1.4, 1, 1])
                _rename_search = _filter_cols[0].text_input(
                    "Buscar pelo nome", value="", key="rename_search",
                    placeholder="Ex.: Mercadoria, OTD, Filial…",
                )
                _type_values = ["all", "page", "bookmark"] + sorted({
                    entry["type"] for entry in _rename_all if entry["kind"] == "object"
                })
                _rename_type = _filter_cols[1].selectbox(
                    "Mostrar só", options=_type_values, key="rename_type",
                    format_func=lambda value: {
                        "all": "Tudo", "page": "Páginas",
                        "bookmark": "Botões de mostrar/esconder",
                    }.get(value, _visual_type_label(value)),
                )
                _page_values = ["all"] + [pg["id"] for pg in _inventory["pages"]]
                _page_labels = {pg["id"]: pg["name"] for pg in _inventory["pages"]}
                _rename_page = _filter_cols[2].selectbox(
                    "Na página", options=_page_values, key="rename_page",
                    format_func=lambda value: (
                        "Todas as páginas" if value == "all"
                        else _page_labels.get(value, value)
                    ),
                )
                _needle = _rename_search.strip().casefold()
                _rename_filtered = [
                    entry for entry in _rename_all
                    if (_rename_type == "all" or entry["kind"] == _rename_type
                        or entry["type"] == _rename_type)
                    and (_rename_page == "all" or entry["page_id"] == _rename_page)
                    and (not _needle or _needle in entry["name"].casefold()
                         or _needle in _rename_where(entry).casefold())
                ]
                _filter_sig = hashlib.sha256(
                    json.dumps(
                        [(e["key"], e["name"]) for e in _rename_filtered],
                        ensure_ascii=False,
                    ).encode("utf-8")
                ).hexdigest()[:12]
                _rename_cols = st.columns([1.55, 1])
                _picked_index = 0
                with _rename_cols[0]:
                    _list_tabs = st.tabs(["Escolher na lista", "Editar direto na lista"])
                    with _list_tabs[0]:
                        if _rename_filtered:
                            _pick_rows = [{
                                "Nome que aparece": entry["name"],
                                "Onde": _rename_where(entry),
                                "O que é": _rename_kind_label(entry),
                            } for entry in _rename_filtered]
                            _pick_state = st.dataframe(
                                _pick_rows, use_container_width=True, hide_index=True,
                                on_select="rerun", selection_mode="single-row",
                                key=f"rename_pick_{_filter_sig}",
                            )
                            try:
                                _picked_rows = _pick_state.selection.rows
                            except AttributeError:
                                _picked_rows = []
                            if _picked_rows:
                                _picked_index = min(_picked_rows[0], len(_rename_filtered) - 1)
                        else:
                            st.info("Nada com esse nome ou filtro. Limpe a busca para ver tudo de novo.")
                    with _list_tabs[1]:
                        if _rename_filtered:
                            _inline_rows = [{
                                "Nome que aparece": entry["name"],
                                "Onde": _rename_where(entry),
                                "O que é": _rename_kind_label(entry),
                            } for entry in _rename_filtered]
                            _edited_rows = st.data_editor(
                                _inline_rows, use_container_width=True, hide_index=True,
                                disabled=["Onde", "O que é"],
                                key=f"rename_inline_{_filter_sig}",
                            )
                            if hasattr(_edited_rows, "to_dict"):
                                _edited_rows = _edited_rows.to_dict("records")
                            _inline_changes = [
                                {"key": entry["key"], "name": str(row.get("Nome que aparece") or "")}
                                for entry, row in zip(_rename_filtered, _edited_rows)
                                if str(row.get("Nome que aparece") or "").strip() != entry["name"]
                            ]
                            st.caption("Edite nas linhas e salve tudo de uma vez.")
                            if st.button(
                                f"Salvar nomes da lista ({len(_inline_changes)} alterado(s))",
                                type="primary", key="rename_inline_save",
                                disabled=not _inline_changes,
                            ):
                                _rename_save(
                                    _inline_changes,
                                    "{count} nome(s) renomeado(s) na lista. "
                                    "Reabra o projeto no Power BI Desktop para conferir.",
                                )
                        else:
                            st.info("Nada com esse nome ou filtro. Limpe a busca para ver tudo de novo.")
                with _rename_cols[1]:
                    st.markdown("**Nome deste elemento**")
                    if _rename_filtered:
                        _selected_entry = _rename_filtered[_picked_index]
                        _sync_widget(
                            f"rename_one_{_selected_entry['key']}",
                            _selected_entry["name"],
                        )
                        _new_name = st.text_input(
                            "Nome que aparece no Power BI",
                            value=_selected_entry["name"],
                            key=f"rename_one_{_selected_entry['key']}",
                            disabled=not _selected_entry["editable"],
                            help="É o título/nome visível. O código interno não muda.",
                        )
                        _shown_name = _new_name.strip() or _selected_entry["name"]
                        _pos = _selected_entry.get("position") or {}
                        _size_text = ""
                        if _pos.get("width") and _pos.get("height"):
                            _size_text = (
                                f"<br><small>{float(_pos['width']):.0f} × "
                                f"{float(_pos['height']):.0f} na página "
                                f"{_esc(_rename_where(_selected_entry))}</small>"
                            )
                        if _selected_entry["kind"] == "page":
                            _preview_body = (
                                '<div style="display:inline-block;background:#2F6BFF;color:#fff;'
                                'padding:9px 18px;border-radius:10px 10px 0 0;font-weight:750">'
                                f'{_esc(_shown_name)}</div>'
                                '<div style="border-top:3px solid #2F6BFF;color:#52607F;'
                                'padding-top:8px"><small>É assim que a aba da página aparece.</small></div>'
                            )
                        elif _selected_entry["kind"] == "bookmark":
                            _preview_body = (
                                '<div style="display:inline-block;background:#14245A;color:#fff;'
                                'padding:11px 22px;border-radius:999px;font-weight:750">'
                                f'{_esc(_shown_name)}</div>'
                                '<div style="color:#52607F;padding-top:8px"><small>'
                                'É o nome do botão de mostrar/esconder. A ligação dele não muda.'
                                '</small></div>'
                            )
                        else:
                            _preview_body = (
                                '<div style="background:#fff;border:1px solid #DCE4FF;'
                                'border-radius:16px;padding:16px;color:#14245A">'
                                f'<strong>{_esc(_shown_name)}</strong>'
                                f'<div style="color:#7C86AD;padding-top:6px">'
                                f'{_esc(_rename_kind_label(_selected_entry))}</div>'
                                f'{_size_text}</div>'
                            )
                        st.markdown(
                            '<div style="background:#EEF0FA;border:1px solid #DCE4FF;'
                            'border-radius:18px;padding:16px;margin:.4rem 0 .8rem">'
                            '<small style="letter-spacing:.14em;color:#7C86AD">PRÉVIA</small>'
                            f'<div style="padding:14px 4px 4px">{_preview_body}</div>'
                            '</div>',                         unsafe_allow_html=True,
                        )
                        if not _selected_entry["editable"]:
                            st.warning(
                                "Este elemento está incompleto no projeto e não dá para renomear por aqui. "
                                "Se ele aparece no Power BI, abra o projeto no Desktop, salve de novo e volte aqui."
                            )
                        elif not _new_name.strip():
                            st.warning("O nome ficou vazio. Escreva um nome para poder salvar.")
                        elif _new_name.strip() == _selected_entry["name"]:
                            st.caption("Nome igual ao atual. Mude o texto para renomear.")
                        if st.button(
                            "Salvar este nome", type="primary", key="rename_one_save",
                            disabled=(
                                not _selected_entry["editable"]
                                or not _new_name.strip()
                                or _new_name.strip() == _selected_entry["name"]
                            ),
                        ):
                            _rename_save(
                                [{"key": _selected_entry["key"], "name": _new_name}],
                                "Nome renomeado. Reabra o projeto no Power BI Desktop para conferir.",
                            )
                    else:
                        st.caption("Escolha um elemento na lista.")

                with st.expander("Trocar texto em vários nomes de uma vez (procurar, substituir, começo e fim)"):
                    st.caption(
                        "Vale para os elementos que estão na lista filtrada acima. "
                        "Você vê antes e depois antes de gravar; nome vazio ou repetido não grava."
                    )
                    _batch_cols = st.columns(4)
                    _batch_find = _batch_cols[0].text_input(
                        "Procurar este texto", value="", key="rename_batch_find",
                        placeholder="Ex.: CLASS_RANGE",
                    )
                    _batch_replace = _batch_cols[1].text_input(
                        "Trocar por", value="", key="rename_batch_replace",
                        placeholder="Ex.: Faixa",
                    )
                    _batch_prefix = _batch_cols[2].text_input(
                        "Pôr no começo", value="", key="rename_batch_prefix",
                        placeholder="Ex.: KPI · ",
                    )
                    _batch_suffix = _batch_cols[3].text_input(
                        "Pôr no fim", value="", key="rename_batch_suffix",
                        placeholder="Ex.: (R$)",
                    )
                    _batch_changes = []
                    _batch_rows = []
                    for entry in _rename_filtered:
                        if not entry["editable"]:
                            continue
                        _candidate = entry["name"]
                        if _batch_find:
                            _candidate = _candidate.replace(_batch_find, _batch_replace)
                        _candidate = f"{_batch_prefix}{_candidate}{_batch_suffix}".strip()
                        if _candidate != entry["name"]:
                            _batch_changes.append({"key": entry["key"], "name": _candidate})
                            _batch_rows.append({
                                "Antes": entry["name"], "Depois": _candidate,
                                "Onde": _rename_where(entry),
                                "O que é": _rename_kind_label(entry),
                            })
                    if _batch_rows:
                        st.dataframe(_batch_rows, use_container_width=True, hide_index=True)
                    else:
                        st.caption("Preencha procurar/trocar, começo ou fim para ver o antes e depois aqui.")
                    if st.button(
                        f"Aplicar nos {len(_batch_changes)} nome(s) da prévia",
                        type="primary", key="rename_batch_save",
                        disabled=not _batch_changes,
                    ):
                        _rename_save(
                            _batch_changes,
                            "{count} nome(s) renomeado(s) em lote. "
                            "Reabra o projeto no Power BI Desktop para conferir.",
                        )
        with _sub_mudar:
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
                st.caption("Escolha a peça, mude e salve. O resto fica como está.")
                _default_obj = selected_id if selected_id in _editable_ids else _editable_ids[0]
                _sync_widget(f"edit_object_{page_id}", _default_obj)
                _edit_id = st.selectbox(
                    "Peça que você quer mudar",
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
                def _hex(value, fallback):
                    return value if isinstance(value, str) and len(value) == 7 and value.startswith("#") else fallback
                # Campo acompanha o arquivo (arrasto, renomear,
                # importar) sem apagar o que a pessoa digitou.
                _sync_widget(f"eo_x_{_edit_id}", float(_opos.get("x") or 0))
                _sync_widget(f"eo_y_{_edit_id}", float(_opos.get("y") or 0))
                _sync_widget(f"eo_w_{_edit_id}", float(_opos.get("width") or 120))
                _sync_widget(f"eo_h_{_edit_id}", float(_opos.get("height") or 60))
                _sync_widget(f"eo_title_{_edit_id}", _obj.get("title") or "")
                _sync_widget(f"eo_text_{_edit_id}", _obj.get("text") or "")
                _sync_widget(
                    f"eo_label_{_edit_id}",
                    _obj["label"] if _obj["type"] == "visualGroup" else "",
                )
                _sync_widget(f"eo_bg_{_edit_id}", _hex(_obj.get("background"), "#151A2D"))
                _sync_widget(f"eo_border_{_edit_id}", _hex(_obj.get("border"), "#00F0FF"))
                _sync_widget(f"eo_tcolor_{_edit_id}", _hex(_obj.get("title_color"), "#FFFFFF"))
                _sync_widget(f"eo_fill_{_edit_id}", _hex(_obj.get("fill"), "#151A2D"))
                _sync_widget(f"eo_hidden_{_edit_id}", bool(_obj.get("is_hidden")))
                _sync_widget(f"eo_z_{_edit_id}", float(_opos.get("z") or 0))
                _sync_widget(f"eo_tab_{_edit_id}", float(_opos.get("tabOrder") or 0))
                _ecols = st.columns(4)
                _new_x = _ecols[0].number_input("Distância da esquerda", value=float(_opos.get("x") or 0), key=f"eo_x_{_edit_id}", help="Quanto maior, mais para a direita.")
                _new_y = _ecols[1].number_input("Distância do topo", value=float(_opos.get("y") or 0), key=f"eo_y_{_edit_id}", help="Quanto maior, mais para baixo.")
                _new_w = _ecols[2].number_input("Largura", min_value=1.0, value=float(_opos.get("width") or 120), key=f"eo_w_{_edit_id}")
                _new_h = _ecols[3].number_input("Altura", min_value=1.0, value=float(_opos.get("height") or 60), key=f"eo_h_{_edit_id}")
                _ecols3 = st.columns(3)
                _new_title = _ecols3[0].text_input("Título do quadro", value=_obj.get("title") or "", key=f"eo_title_{_edit_id}", help="É o título gravado no quadro.")
                _new_text = _ecols3[1].text_input("Texto escrito na peça", value=_obj.get("text") or "", key=f"eo_text_{_edit_id}", help="Vale para caixa de texto, botão e forma.")
                _new_label = _ecols3[2].text_input("Nome do grupo", value=_obj["label"] if _obj["type"] == "visualGroup" else "", key=f"eo_label_{_edit_id}", help="Só para grupo: é o nome que aparece na lista.")
                _ecols4 = st.columns(4)
                _new_bg = _ecols4[0].color_picker("Cor de fundo", value=_hex(_obj.get("background"), "#151A2D"), key=f"eo_bg_{_edit_id}")
                _new_border = _ecols4[1].color_picker("Cor da borda", value=_hex(_obj.get("border"), "#00F0FF"), key=f"eo_border_{_edit_id}")
                _new_title_color = _ecols4[2].color_picker("Cor do título", value=_hex(_obj.get("title_color"), "#FFFFFF"), key=f"eo_tcolor_{_edit_id}")
                _new_fill = _ecols4[3].color_picker("Cor de dentro da forma", value=_hex(_obj.get("fill"), "#151A2D"), key=f"eo_fill_{_edit_id}")
                _new_hidden = st.checkbox(
                    "Começa escondida (para aparecer quando clicar num botão)",
                    value=bool(_obj.get("is_hidden")), key=f"eo_hidden_{_edit_id}",
                    help="Use junto com a aba Botões que mostram/escondem.",
                )
                _action = _obj.get("action") or {}
                with st.expander("Para onde vai ao clicar e ajustes avançados (opcional)"):
                    _ecols2 = st.columns(3)
                    _new_z = _ecols2[0].number_input("Quem fica na frente", value=float(_opos.get("z") or 0), key=f"eo_z_{_edit_id}", help="Número maior fica por cima dos outros.")
                    _new_tab = _ecols2[1].number_input("Ordem ao apertar Tab", value=float(_opos.get("tabOrder") or 0), key=f"eo_tab_{_edit_id}")
                    _parent_options = [""] + [g for g in _groups if g != _edit_id]
                    _parent_value = _obj.get("parent_group") or ""
                    _new_parent = _ecols2[2].selectbox(
                        "Fica dentro do grupo", options=_parent_options,
                        index=_parent_options.index(_parent_value) if _parent_value in _parent_options else 0,
                        format_func=lambda value: (
                            _obj_by_id[value]["label"] if value in _obj_by_id else "Solta na página"
                        ),
                        key=f"eo_parent_{_edit_id}",
                    )
                    _ecols5 = st.columns(2)
                    _action_types = ["", "PageNavigation", "Bookmark", "Back", "WebUrl"]
                    _current_action = _action.get("type") if _action.get("type") in _action_types else ""
                    _new_action_type = _ecols5[0].selectbox(
                        "Ao clicar nesta peça", options=_action_types,
                        index=_action_types.index(_current_action or ""),
                        format_func=lambda value: {
                            "": "Não faz nada", "PageNavigation": "Vai para outra página",
                            "Bookmark": "Mostra/esconde partes da página", "Back": "Volta",
                            "WebUrl": "Abre um endereço da internet",
                        }[value],
                        key=f"eo_action_{_edit_id}",
                    )
                    _current_target = str(
                        _action.get("navigationSection") or _action.get("bookmark")
                        or _action.get("webUrl") or ""
                    )
                    if _new_action_type == "PageNavigation":
                        _dest_options = [pg["id"] for pg in _inventory["pages"]]
                        _dest_names = {pg["id"]: pg["name"] for pg in _inventory["pages"]}
                        _new_action_target = _ecols5[1].selectbox(
                            "Vai para a página", options=_dest_options,
                            index=_dest_options.index(_current_target)
                            if _current_target in _dest_options else 0,
                            format_func=lambda value: _dest_names.get(value, value),
                            key=f"eo_dest_page_{_edit_id}",
                        ) if _dest_options else ""
                    elif _new_action_type == "Bookmark":
                        _dest_options = [bm["id"] for bm in _inventory["bookmarks"]]
                        _dest_names = {bm["id"]: bm["label"] for bm in _inventory["bookmarks"]}
                        _new_action_target = _ecols5[1].selectbox(
                            "Mostra/esconde do jeito", options=_dest_options,
                            index=_dest_options.index(_current_target)
                            if _current_target in _dest_options else 0,
                            format_func=lambda value: _dest_names.get(value, value),
                            key=f"eo_dest_bm_{_edit_id}",
                            help="Esses jeitos você cria na aba Botões que mostram/escondem.",
                        ) if _dest_options else ""
                        if not _dest_options:
                            _ecols5[1].caption("Ainda não tem nenhum jeito criado. Crie na aba Botões que mostram/escondem.")
                    elif _new_action_type == "WebUrl":
                        _new_action_target = _ecols5[1].text_input(
                            "Endereço da internet", value=_current_target,
                            key=f"eo_dest_web_{_edit_id}", placeholder="https://…",
                        )
                    else:
                        _new_action_target = ""
                        _ecols5[1].caption("Sem destino: ao clicar, nada acontece." if not _new_action_type else "Volta para onde a pessoa estava.")
                _bcols = st.columns(3)
                if _bcols[0].button("Salvar esta peça", type="primary", key="save_object"):
                    try:
                        # Só o que mudou vai para o arquivo: salvar
                        # sem tocar não pode pintar cor padrão, ligar
                        # título, apagar ação nem reformatar texto.
                        _changes: dict = {"is_hidden": _new_hidden}
                        for _field, _value in (
                            ("x", _new_x), ("y", _new_y),
                            ("width", _new_w), ("height", _new_h),
                        ):
                            if float(_opos.get(_field) or 0) != float(_value):
                                _changes[_field] = _value
                        if _opos.get("z") is None:
                            if int(_new_z):
                                _changes["z"] = int(_new_z)
                        elif int(_opos["z"]) != int(_new_z):
                            _changes["z"] = int(_new_z)
                        if _opos.get("tabOrder") is None:
                            if int(_new_tab):
                                _changes["tabOrder"] = int(_new_tab)
                        elif int(_opos["tabOrder"]) != int(_new_tab):
                            _changes["tabOrder"] = int(_new_tab)
                        if (_obj.get("parent_group") or "") != (_new_parent or ""):
                            _changes["parent_group"] = _new_parent
                        if _new_title != (_obj.get("title") or ""):
                            _changes["title"] = _new_title
                        if _obj["type"] in ("textbox", "actionButton", "basicShape", "shape") \
                                and _new_text != (_obj.get("text") or ""):
                            _changes["text"] = _new_text
                        if _obj["type"] == "visualGroup" and _new_label \
                                and _new_label != _obj["label"]:
                            _changes["label"] = _new_label
                        for _field, _picked, _current, _fallback in (
                            ("background", _new_bg, _obj.get("background"), "#151A2D"),
                            ("border", _new_border, _obj.get("border"), "#00F0FF"),
                            ("title_color", _new_title_color, _obj.get("title_color"), "#FFFFFF"),
                            ("fill", _new_fill, _obj.get("fill"), "#151A2D"),
                        ):
                            # Cor do tema não tem hex lido: o seletor
                            # mostra um padrão; só grava se a pessoa
                            # escolher outra cor de verdade.
                            if _picked.casefold() != _hex(_current, _fallback).casefold():
                                _changes[_field] = _picked
                        _cur_type = _action.get("type") or ""
                        if _cur_type in _action_types and (
                            _new_action_type != _cur_type
                            or (_new_action_type and _new_action_target != _current_target)
                        ):
                            _changes["action_type"] = _new_action_type
                            _changes["action_target"] = _new_action_target
                        _backup_note = _backup_first()
                        _msg = edit_object(report_dir, page_id, _edit_id, _changes)
                        _show_success(_msg + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        _show_problem("Não deu para salvar esta peça", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
                if _bcols[1].button("Fazer uma cópia", key="duplicate_object"):
                    try:
                        _backup_note = _backup_first()
                        _new_id = duplicate_object(report_dir, page_id, _edit_id)
                        _show_success("Cópia feita. Ela nasceu perto da original; arraste para onde quiser." + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        _show_problem("Não deu para duplicar", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
                if _bcols[2].button("Excluir esta peça", key="delete_object"):
                    try:
                        _backup_note = _backup_first()
                        _msg = delete_object(report_dir, page_id, _edit_id)
                        _show_success(_msg + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        _show_problem("Não deu para excluir", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
        with _sub_criar:
            st.caption("Escolha a peça, veja a prévia e crie. Ela nasce pronta para arrastar.")
            _ccols = st.columns(3)
            _create_kind = _ccols[0].selectbox(
                "Peça que você quer criar", options=list(CREATABLE),
                format_func=lambda value: _COMPONENT_HELP.get(value, (CREATABLE[value],))[0],
                key="create_kind",
            )
            _create_text = _ccols[1].text_input(
                "Texto que vai nela (opcional)", value="", key="create_text",
                help="Deixe vazio para usar o texto de exemplo da prévia.",
            )
            _image_resources = [
                r["name"] for r in _inventory["resources"]
                if r["name"].casefold().endswith((".png", ".jpg", ".jpeg", ".svg", ".gif"))
            ]
            _create_resource = _ccols[2].selectbox(
                "Imagem já guardada no projeto",
                options=_image_resources or [""],
                format_func=lambda value: value or "Nenhuma imagem guardada ainda",
                key="create_resource",
                help="Só é usado se a peça escolhida for Imagem.",
            )
            _create_image_html = ""
            if _create_kind == "image" and _create_resource:
                _resource_entry = next(
                    (r for r in _inventory["resources"] if r["name"] == _create_resource),
                    None,
                )
                if _resource_entry and _resource_entry.get("path"):
                    try:
                        _image_bytes = (report_dir / _resource_entry["path"]).read_bytes()
                        _mime = {
                            ".svg": "image/svg+xml", ".png": "image/png",
                            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                            ".gif": "image/gif",
                        }.get(Path(_create_resource).suffix.casefold(), "image/png")
                        _create_image_html = (
                            '<img alt="Prévia da imagem escolhida" '
                            f'src="data:{_mime};base64,'
                            f'{base64.b64encode(_image_bytes).decode("ascii")}" '
                            'style="max-width:100%;max-height:150px;object-fit:contain">'
                        )
                    except OSError:
                        _create_image_html = ""
            st.markdown(
                _component_preview_html(_create_kind, _create_text, _create_image_html),
                unsafe_allow_html=True,
            )
            if st.button("Criar nesta página", type="primary", key="create_component"):
                try:
                    _backup_note = _backup_first()
                    _created = create_object(
                        report_dir, page_id, _create_kind,
                        text=_create_text, resource_name=_create_resource,
                    )
                    st.session_state["flow_component_created"] = True
                    st.session_state["flow_saved_any"] = True
                    _show_success("Peça criada nesta página. Arraste na aba Arrumar a página para o lugar certo." + _backup_note)
                    st.rerun()
                except (OSError, ValueError) as error:
                    _show_problem("Não deu para criar esta peça", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
        with _sub_svg:
            st.caption("Cole o código do desenho que outra IA fez e confira a prévia.")
            _svg_flash = st.session_state.pop("svg_flash", None)
            if _svg_flash:
                _show_success(_svg_flash)
            _svg_cols = st.columns([1, 1])
            _svg_name = _svg_cols[0].text_input(
                "Nome do desenho", value="Logo", key="svg_name",
                help="É o nome que você vai ver na lista de desenhos, ex.: Logo da empresa.",
            )
            _svg_page_options = [pg["id"] for pg in _inventory["pages"]]
            _svg_page_names = {pg["id"]: pg["name"] for pg in _inventory["pages"]}
            _sync_widget("svg_page", page_id)
            _svg_page = _svg_cols[1].selectbox(
                "Página onde entra",
                options=_svg_page_options,
                index=_svg_page_options.index(page_id)
                if page_id in _svg_page_options else 0,
                format_func=lambda value: _svg_page_names.get(value, value),
                key="svg_page",
            )
            _svg_text = st.text_area(
                "Cole aqui o código que a outra IA te deu",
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
                    _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")
                else:
                    _preview_cols = st.columns([1, 1])
                    with _preview_cols[0]:
                        st.markdown(
                            _svg_preview_html(_svg_checked["svg"]),
                            unsafe_allow_html=True,
                        )
                    with _preview_cols[1]:
                        st.caption(
                            f"{_svg_checked['width']:g} × {_svg_checked['height']:g} · "
                            f"{max(_svg_checked['size'] / 1024, 0.1):.1f} KB. Pode subir."
                        )
            _svg_pos_cols = st.columns(4)
            _svg_x = _svg_pos_cols[0].number_input(
                "Distância da esquerda", min_value=0, value=40, key="svg_x")
            _svg_y = _svg_pos_cols[1].number_input(
                "Distância do topo", min_value=0, value=40, key="svg_y")
            _svg_w = _svg_pos_cols[2].number_input(
                "Largura", min_value=1, value=260, key="svg_w")
            _svg_h = _svg_pos_cols[3].number_input(
                "Altura", min_value=1, value=160, key="svg_h")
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
                        f"Desenho {_uploaded['file_name']} subiu e entrou na "
                        f"página {_svg_page_names.get(_svg_page, _svg_page)}. "
                        "Arraste e mude o tamanho na aba Arrumar a página."
                        + _svg_backup
                    )
                    st.rerun()
                except (OSError, ValueError) as error:
                    _show_problem("Não deu para subir o desenho", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")

            _uploaded_svgs = list_uploaded_svgs(report_dir)
            if _uploaded_svgs:
                st.markdown("**Desenhos já guardados**")
                st.caption("Reaproveite em outra página ou troque a cor.")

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
                            f"Não deu para salvar o desenho: {error}"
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
                            + (f" · {max(_entry['size'] / 1024, 0.1):.1f} KB"
                               if _entry.get("size") is not None else "")
                        )
                        if _entry.get("diagnostic"):
                            _show_diagnostic(_entry["diagnostic"])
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
                    st.markdown(f"**Editando {_svg_edit_entry['name']}**")
                    _svg_edit_error = st.session_state.pop(
                        "svg_edit_error", None
                    )
                    if _svg_edit_error:
                        _show_problem("Não deu para salvar o desenho", _svg_edit_error, "Confira o código colado e tente de novo.")
                    _svg_edit_base = _svg_edit_state.get("base", "")
                    _svg_edit_map = _svg_edit_state.get("map", {})
                    _svg_edit_colors = svg_colors(_svg_edit_base)
                    _svg_principal = next(
                        (item["color"] for item in _svg_edit_colors
                         if item["principal"]),
                        "",
                    )
                    if _svg_principal:
                        st.caption("Cor pronta troca o desenho inteiro:")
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
                        st.caption("Ou troque cor por cor:")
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
                        "Código do desenho (só mexa se souber o que está fazendo)",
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
                            _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")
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
                                st.caption("É assim que fica ao salvar.")
                                st.caption(
                                    f"{_svg_edit_checked['width']:g} × "
                                    f"{_svg_edit_checked['height']:g} · "
                                    f"{max(_svg_edit_checked['size'] / 1024, 0.1):.1f} KB."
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
        with _sub_tudo:
            with st.expander("Ajustes avançados: mostrar/esconder, página, cores e imagens guardadas"):
                st.markdown("**Jeitos de mostrar/esconder** — o Power BI chama isso de bookmark: é uma foto de quem aparece e quem some na página")
                if _inventory["bookmarks"]:
                    for _bm in _inventory["bookmarks"]:
                        st.write(
                            f"- **{_bm['label']}**"
                            + (" · ⚠️ solto, sem ligação — veja o aviso no começo da aba" if _bm.get("diagnostic") else "")
                        )
                    _bm_ids = [bm["id"] for bm in _inventory["bookmarks"] if bm.get("document")]
                    if _bm_ids:
                        _bm_by_id = {bm["id"]: bm for bm in _inventory["bookmarks"]}
                        _edit_bm = st.selectbox("Jeito para editar", options=_bm_ids,
                            format_func=lambda value: _bm_by_id[value]["label"], key="edit_bookmark_id")
                        _sync_widget(f"bm_label_{_edit_bm}", _bm_by_id[_edit_bm]["label"])
                        _sync_widget(
                            f"bm_data_{_edit_bm}",
                            bool((_bm_by_id[_edit_bm].get("options") or {}).get("suppressData")),
                        )
                        _bm_label = st.text_input("Nome deste jeito",
                            value=_bm_by_id[_edit_bm]["label"], key=f"bm_label_{_edit_bm}")
                        _bm_options = _bm_by_id[_edit_bm].get("options") or {}
                        _bm_data_off = st.checkbox("Não mexer nos filtros de quem está lendo (recomendado)",
                            value=bool(_bm_options.get("suppressData")), key=f"bm_data_{_edit_bm}")
                        _bm_cols = st.columns(2)
                        if _bm_cols[0].button("Salvar", key="save_bookmark"):
                            try:
                                _backup_note = _backup_first()
                                _msg = edit_bookmark(report_dir, _edit_bm, {
                                    "label": _bm_label, "suppressData": _bm_data_off,
                                })
                                _show_success(_msg + _backup_note); st.rerun()
                            except (OSError, ValueError) as error:
                                _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")
                        if _bm_cols[1].button("Excluir este jeito", key="delete_bookmark"):
                            try:
                                _backup_note = _backup_first()
                                _msg = delete_bookmark(report_dir, _edit_bm)
                                _show_success(_msg + _backup_note); st.rerun()
                            except (OSError, ValueError) as error:
                                _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")
                else:
                    st.caption("Nenhum jeito de mostrar/esconder ainda. O caminho fácil é a aba Botões que mostram/escondem.")
                _new_bm_name = st.text_input("Nome do jeito novo (guarda quem está aparecendo nesta página agora)",
                    value="", key="new_bookmark_name")
                if st.button("Guardar do jeito que a página está agora", key="create_bookmark"):
                    try:
                        _backup_note = _backup_first()
                        _created_bm = create_bookmark(report_dir, page_id, _new_bm_name)
                        _show_success("Guardado. Agora dá para ligar um botão a esse jeito." + _backup_note)
                        st.rerun()
                    except (OSError, ValueError) as error:
                        _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")

                st.markdown("**Esta página**")
                _inv_page = next(
                    (pg for pg in _inventory["pages"] if pg["id"] == page_id), {}
                )
                _page_bg_current = _inv_page.get("background")
                _sync_widget(f"page_name_{page_id}", page["name"])
                _sync_widget(f"page_w_{page_id}", int(page_width))
                _sync_widget(f"page_h_{page_id}", int(page_height))
                _sync_widget(
                    f"page_bg_{page_id}",
                    _page_bg_current
                    if isinstance(_page_bg_current, str) and len(_page_bg_current) == 7
                    else "#090B14",
                )
                _sync_widget(
                    f"page_hidden_{page_id}",
                    page.get("visibility") in ("HiddenInViewMode", "Hidden"),
                )
                _pcols = st.columns(4)
                _page_name = _pcols[0].text_input("Nome da página", value=page["name"], key=f"page_name_{page_id}")
                _page_w = _pcols[1].number_input("Largura", min_value=100, value=int(page_width), key=f"page_w_{page_id}")
                _page_h = _pcols[2].number_input("Altura", min_value=100, value=int(page_height), key=f"page_h_{page_id}")
                _page_bg = _pcols[3].color_picker("Fundo da página (cor)", value="#090B14", key=f"page_bg_{page_id}")
                _pcols2 = st.columns(3)
                _display_options = ["FitToPage", "FitToWidth", "ActualSize"]
                _page_display = _pcols2[0].selectbox("Como a página se encaixa na tela", options=_display_options,
                    format_func=lambda value: {"FitToPage": "Cabe inteira na tela", "FitToWidth": "Cabe na largura", "ActualSize": "Tamanho de verdade"}[value],
                    index=_display_options.index(page.get("display_option"))
                    if page.get("display_option") in _display_options else 0,
                    key=f"page_display_{page_id}")
                _page_order = _pcols2[1].number_input("Posição na fila de páginas (0 = primeira)", min_value=0,
                    value=int(next((pg["order"] for pg in _inventory["pages"] if pg["id"] == page_id), 0)),
                    key=f"page_order_{page_id}")
                _page_hidden = _pcols2[2].checkbox("Esconder esta página de quem lê",
                    value=page.get("visibility") in ("HiddenInViewMode", "Hidden"), key=f"page_hidden_{page_id}")
                if st.button("Salvar esta página", key="save_page"):
                    try:
                        _backup_note = _backup_first()
                        _page_changes = {
                            "name": _page_name, "width": int(_page_w), "height": int(_page_h),
                            "display_option": _page_display,
                            "visibility": "HiddenInViewMode" if _page_hidden else "",
                            "order": int(_page_order),
                        }
                        # Fundo só grava se a cor escolhida for
                        # diferente da que já está na página.
                        if _page_bg.casefold() != (
                            _page_bg_current or "#090B14"
                        ).casefold():
                            _page_changes["background_color"] = _page_bg
                        _msg = edit_page(report_dir, page_id, _page_changes)
                        _show_success(_msg + _backup_note); st.rerun()
                    except (OSError, ValueError) as error:
                        _show_problem("Não deu para concluir", error, "Confira o que você escolheu e tente de novo. Nada foi gravado.")

                st.markdown("**Cores do relatório e imagens guardadas**")
                _theme = _inventory.get("theme")
                st.write(
                    f"Cara atual: **{_theme['name']}**"
                    if _theme else "Cara atual: a padrão do Power BI, sem cara própria ainda."
                )
                for _resource in _inventory["resources"]:
                    if _resource.get("is_base_theme"):
                        _size = (
                            "cores padrão do Power BI — ficam no Desktop, "
                            "não na pasta do projeto; está tudo certo"
                        )
                    elif _resource.get("size") is not None:
                        _size = f"{max(_resource['size'] / 1024, 0.1):.1f} KB, guardada no projeto"
                    else:
                        _size = "⚠️ citada no projeto, mas o arquivo não está lá"
                    st.write(f"- **{_resource['name']}** · {_size}")
                    if not _resource["registered"]:
                        st.caption("⚠️ Este arquivo está na pasta, mas o relatório não sabe que ele existe. Suba de novo pela seção Colar um desenho para ele entrar direito.")
                st.caption(
                    "Na cópia completa, imagem e fundo vão dentro do arquivo da "
                    "cópia. Ao trazer de volta, eles são recriados aqui. "
                    "As cores padrão do Power BI não vão na cópia: elas ficam no "
                    "Desktop e está tudo certo."
                )

with tab_interacoes:
    # ------------------------------------------------------------------
    # Interações por bookmark: clica no botão, objeto aparece some.
    # A pessoa escolhe o tipo e os objetos; grupos, bookmarks e
    # ação dos botões nascem atrás, sem ela ver JSON.
    # ------------------------------------------------------------------
    _tab_intro(
        "Passo 4 · opcional",
        "Botões que mostram e escondem",
        "Clicou no botão, uma parte da página aparece ou some.",
        "escolha o tipo, veja o videozinho, marque as peças e clique em Criar.",
        "O videozinho é de exemplo. Na prévia de baixo, as peças são as da sua página de verdade.",
    )
    _sub_botoes, _sub_numero = st.tabs(["Botões", "Número contando"])
    with _sub_botoes:
        with st.expander("Como isso funciona no Power BI (só se tiver curiosidade)"):
            st.caption(
                "Por trás, cada estado vira um bookmark: uma foto de quem aparece "
                "e quem some. O botão chama essa foto. A ferramenta cria tudo isso "
                "para você e não mexe nos filtros de quem está lendo."
            )
        try:
            _ix_inventory = inventory(report_dir)
            _interactions = [
                item for item in list_interactions(report_dir)
                if item.get("page_id") == page_id
            ]
        except (OSError, ValueError) as error:
            _show_problem("Não deu para ler as interações", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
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

            st.markdown("**1 · O que você quer que aconteça ao clicar?**")
            _ix_kind = st.selectbox(
                "Tipo de clique", options=list(INTERACTION_KINDS),
                format_func=lambda value: INTERACTION_KINDS[value],
                key="interaction_kind",
            )
            st.components.v1.html(_interaction_demo_html(_ix_kind), height=410)
            _ix_name = st.text_input(
                "Nome para você reconhecer depois", value="", key="interaction_name",
                placeholder="Ex.: Menu principal, Abas do resumo…",
            )
            st.markdown("**2 · Quais peças da sua página entram nisso?**")
            if _ix_kind in ("abas", "passos"):
                _ix_panels = st.multiselect(
                    "Painéis, na ordem em que vão aparecer",
                    options=_ix_ids, format_func=_ix_label,
                    key=f"interaction_panels_{_ix_kind}",
                    help="Escolha pelo menos 2. Um aparece por vez, os outros somem. Grupo leva os filhos junto.",
                )
                _ix_labels_text = st.text_input(
                    "Nome de cada aba/passo, separado por vírgula (opcional)",
                    value="", key=f"interaction_labels_{_ix_kind}",
                    placeholder="Ex.: Resumo, Detalhe, Meta",
                )
            else:
                _ix_panel = st.selectbox(
                    "Peça que vai aparecer e sumir",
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
                "Criar nesta página", type="primary",
                key="create_interaction", disabled=not _ix_panels,
            ):
                try:
                    _backup_note = _ix_backup()
                    _created_ix = create_interaction(
                        report_dir, page_id, _ix_kind, _ix_name, _ix_panels,
                        [part.strip() for part in _ix_labels_text.split(",") if part.strip()],
                    )
                    st.session_state["flow_component_created"] = True
                    st.session_state["flow_saved_any"] = True
                    _show_success(
                        f"Pronto: {_created_ix['name']}. Os botões já nasceram "
                        "na página — teste na prévia aqui embaixo e, no Power BI "
                        "Desktop, clique segurando Ctrl." + _backup_note
                    )
                    st.rerun()
                except (OSError, ValueError) as error:
                    _show_problem("Não deu para criar a interação", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")

            st.divider()
            st.markdown("**O que já existe nesta página**")
            if not _interactions:
                st.caption("Nenhum ainda. Crie o primeiro acima.")
            else:
                for _ix in _interactions:
                    st.write(
                        f"- **{_ix['name']}** · {_ix.get('kind_label') or _ix['kind']} · "
                        f"peças: {', '.join(_ix.get('panel_labels') or [])} · "
                        f"botões: {', '.join(_ix.get('button_labels') or [])}"
                    )
                _ix_by_interaction = {item["id"]: item for item in _interactions}
                _selected_ix_id = st.selectbox(
                    "Escolha para testar clicando na prévia",
                    options=list(_ix_by_interaction),
                    format_func=lambda value: _ix_by_interaction[value]["name"],
                    key=f"selected_interaction_{page_id}",
                )
                _selected_ix = _ix_by_interaction[_selected_ix_id]
                if _ix_page is not None:
                    st.caption("Teste clicando nos botões azuis:")
                    st.components.v1.html(
                        _interaction_preview_html(_ix_page, _selected_ix),
                        height=640,
                    )
                with st.expander("Mudar ou excluir este botão (opcional)"):
                    _edit_name = st.text_input(
                        "Nome", value=_selected_ix["name"],
                        key=f"edit_ix_name_{_selected_ix_id}",
                    )
                    if _selected_ix["kind"] in ("abas", "passos"):
                        _edit_panels = st.multiselect(
                            "Painéis, na ordem em que vão aparecer", options=_ix_ids,
                            default=[p for p in _selected_ix["panels"] if p in _ix_by_id],
                            format_func=_ix_label,
                            key=f"edit_ix_panels_{_selected_ix_id}",
                        )
                    else:
                        _current_panel = _selected_ix["panels"][0]
                        _edit_panel = st.selectbox(
                            "Peça que vai aparecer e sumir",
                            options=_ix_ids,
                            index=_ix_ids.index(_current_panel)
                            if _current_panel in _ix_ids else 0,
                            format_func=_ix_label,
                            key=f"edit_ix_panel_{_selected_ix_id}",
                        )
                        _edit_panels = [_edit_panel]
                    _edit_labels_text = st.text_input(
                        "Nome de cada botão, separado por vírgula (opcional)",
                        value=", ".join(_selected_ix.get("labels") or []),
                        key=f"edit_ix_labels_{_selected_ix_id}",
                    )
                    _ix_edit_cols = st.columns(2)
                    if _ix_edit_cols[0].button(
                        "Salvar a mudança", key="update_interaction",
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
                            _show_success("Mudança salva, sem duplicar botão." + _backup_note)
                            st.rerun()
                        except (OSError, ValueError) as error:
                            _show_problem("Não deu para editar", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
                    if _ix_edit_cols[1].button(
                        "Excluir este botão", key="delete_interaction",
                    ):
                        try:
                            _backup_note = _ix_backup()
                            _msg = delete_interaction(report_dir, _selected_ix_id)
                            _show_success(_msg + _backup_note)
                            st.rerun()
                        except (OSError, ValueError) as error:
                            _show_problem("Não deu para excluir", error, "Confira a página, feche o Power BI Desktop se estiver aberto e tente de novo. Se repetir, volte à cópia de segurança.")
    with _sub_numero:
        # ------------------------------------------------------------------
        # Número contando (DAX): o cartão conta do zero até o valor.
        # Ele escolhe o cartão; a medida nasce pronta, sem escrever DAX.
        # ------------------------------------------------------------------
        st.divider()
        st.caption("Escolha um cartão: a fórmula nasce pronta para colar no Power BI.")
        _dax_cards = page_cards(_ix_page) if _ix_inventory is not None else []
        if not _dax_cards:
            st.caption("Esta página não tem cartão. Escolha outra página na barra do lado.")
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
                    "Número que o cartão mostra", options=_dax_measures,
                    key=f"dax_measure_{_dax_card_id}",
                )
            with _dax_cols[2]:
                _dax_format = st.selectbox(
                    "Como o número aparece", options=list(DAX_FORMATS),
                    format_func=lambda value: DAX_FORMATS[value],
                    key="dax_format",
                )
            with _dax_cols[3]:
                _dax_duration = st.slider(
                    "Tempo contando (segundos)", min_value=0.6, max_value=2.5, value=1.2,
                    step=0.1, key="dax_duration",
                )
            _dax_palette = (
                page.get("palette") or {}
                if st.session_state.get("palette_choice") == "arquivo"
                else PALETTES.get(st.session_state.get("palette_choice", ""), {})
            )
            _dax_default_color = (
                _dax_palette.get("card_foreground")
                or _dax_palette.get("foreground") or "#14245A"
            )
            _dax_cols2 = st.columns([1, 1, 2])
            with _dax_cols2[0]:
                _dax_color = st.color_picker(
                    "Cor do número", value=_dax_default_color,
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
                st.caption("Prévia (valor de exemplo):")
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
            st.markdown(f"**Fórmula pronta para colar: {_dax_name}**")
            st.code(_dax_text, language="sql")
            st.download_button(
                "Guardar a fórmula num arquivo",
                data=_dax_text.encode("utf-8"),
                file_name=f"{_dax_name}.dax",
                mime="text/plain",
                key="download_dax_countup",
                on_click="ignore",
                help="Se preferir copiar na hora, o botão de copiar fica no canto do bloco acima.",
            )
            st.markdown(
                "**Onde colar:** 1. Botão direito na tabela do número → **Nova medida** → cole. "
                "2. **Ferramentas de medida → Categoria de dados = URL da imagem**. "
                "3. Arraste a medida para um cartão."
            )

with tab_json:
    _tab_intro(
        "Quando precisar",
        "Cópia completa do relatório",
        "Um arquivo só com tudo do relatório, para guardar ou trazer de volta.",
        "clique em Baixar a cópia completa. Para voltar a uma cópia antiga, escolha o arquivo e clique em Trazer de volta.",
        "A cópia é do seu projeto de verdade, do jeito que ele está agora — inclusive o rascunho da página aberta.",
    )
    try:
        _complete_document = build_complete_document(report_dir, drafts_by_page)
        _complete_json = json.dumps(
            _complete_document, ensure_ascii=False, indent=2
        ).encode("utf-8")
        _complete_counts = _complete_document.get("counts") or {}
    except (OSError, ValueError) as _complete_error:
        _complete_json = None
        _complete_counts = {}
        _show_problem(
            "Não deu para montar a cópia completa", _complete_error,
            "Confira se o projeto está completo e tente de novo. Nada foi gravado.",
        )
    if _complete_json is not None:
        st.caption(
            f"Pronta: {_complete_counts.get('pages', 0)} página(s), "
            f"{_complete_counts.get('objects', 0)} peças, "
            f"{_complete_counts.get('resources', 0)} imagens/fundos — tudo no arquivo."
        )
    _complete_cols = st.columns([1, 1.5, 1])
    with _complete_cols[1]:
        _complete_upload = st.file_uploader(
            "Cópia antiga para trazer de volta",
            type=["json"],
            key="complete_json_upload",
            max_upload_size=50,
            help="É o arquivo que você baixou aqui antes. Trazer de volta grava no projeto, com cópia de segurança antes.",
        )
    with _complete_cols[0]:
        st.download_button(
            "Baixar a cópia completa",
            data=_complete_json or b"{}",
            file_name=f"{report_dir.name}_completo.json",
            mime="application/json",
            key="download_complete_json",
            disabled=_complete_json is None,
            type="secondary" if _complete_upload is not None else "primary",
            on_click="ignore",
            help="Um arquivo só, com tudo do relatório dentro, imagens incluídas.",
        )
    with _complete_cols[2]:
        if st.button(
            "Trazer de volta e gravar",
            key="import_complete_json",
            type="primary" if _complete_upload is not None else "secondary",
            disabled=_complete_upload is None,
        ):
            try:
                _document = parse_complete_document(_complete_upload.getvalue())
                _backup_note = ""
                if backup_enabled:
                    _backup_note = f" Backup: {create_backup(report_dir)}"
                _result = apply_complete_document(report_dir, _document)
                st.session_state["flow_saved_any"] = True
                _show_success(
                    "Cópia trazida de volta e gravada. Reabra o projeto no "
                    "Power BI Desktop para conferir." + _backup_note
                )
                for _note in _result["notes"]:
                    st.caption(_plain_text(_note))
                st.rerun()
            except (OSError, ValueError) as error:
                _show_problem(
                    "Não deu para trazer essa cópia de volta", error,
                    "Confira se o arquivo é a cópia completa baixada aqui e tente de novo.",
                )
    if _complete_upload is not None:
        st.warning("Trazer de volta deixa o relatório do jeito da cópia. Peça fora da cópia sai.")
    with st.expander("Detalhes técnicos da cópia"):
        st.caption(
            "O arquivo é um JSON completo do relatório: páginas, peças de "
            "qualquer tipo, grupos, botões de mostrar/esconder, cores e "
            "imagens dentro do próprio arquivo. Quem entende pode editar o "
            "arquivo e trazer de volta aqui."
        )
