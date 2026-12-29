"""Inventário, edição e exportação completa de TODOS os objetos do BI.

O layout JSON v1 só carregava posição. Este módulo é a camada que
enxerga o relatório inteiro nos arquivos PBIR: páginas, todos os
visuais (qualquer tipo, grupo e filhos de grupo, inclusive tipo que
o StudioBI não sabe desenhar), bookmarks, tema e recursos
registrados. Nada some silenciosamente: pasta sem visual.json,
bookmark órfão e recurso não registrado aparecem no inventário com
diagnóstico.

Exportação v2 (mesmo formato "layout-bi-studio", version 2): constam
todos os objetos com o documento PBIR inteiro de cada um
(`document`), posição, formatação, ação, grupo/pai, bookmark e
opções, página, tema e recursos. Imagem/fundo vai EMBUTIDO no
JSON, em base64 (content_base64, com nome, tipo, tamanho e
sha256), para a exportação sair completa sozinha. Importar a v2
reconstrói os arquivos PBIR e recria o arquivo de cada recurso
em StaticResources/, com o registro em report.json. Recurso
registrado sem arquivo no projeto consta com aviso, sem conteúdo
fingido — exceto o tema base do Power BI (BaseThemes/...), cujo
arquivo fica no Desktop e não falta no projeto. Importar a v1
antiga continua funcionando pelo caminho
de posições (layout_io).
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import mimetypes
import re
import shutil
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any

COMPLETE_FORMAT = "layout-bi-studio"
COMPLETE_VERSION = 2

# Tipos que o canvas sabe desenhar como bloco com prévia. Qualquer
# outro tipo continua no inventário/exportação, marcado como
# "sem prévia" — nunca descartado.
KNOWN_TYPES = {
    "card", "cardVisual", "multiRowCard", "slicer", "listSlicer",
    "clusteredColumnChart", "columnChart", "clusteredBarChart",
    "barChart", "lineChart", "areaChart", "donutChart", "pieChart",
    "tableEx", "pivotTable", "map", "filledMap", "gauge", "funnel",
    "textbox", "image", "shape", "basicShape", "actionButton",
    "pageNavigator", "bookmarkNavigator", "visualGroup",
    "advancedSlicerVisual", "kpi", "waterfallChart", "treemap",
    "scatterChart", "comboChart", "lineStackedColumnComboChart",
    "lineClusteredColumnComboChart", "hundredPercentStackedBarChart",
    "hundredPercentStackedColumnChart", "stackedBarChart",
    "stackedColumnChart", "ribbonChart", "decompositionTreeVisual",
    "keyDriversVisual", "qnaVisual", "scriptVisual", "pythonVisual",
    "azureMap", "shapeMap", "esriVisual",
}

# Componentes que dá para criar clicando numa lista, gravando só
# visual.json novo na pasta da página (descoberta é pela pasta).
CREATABLE = {
    "textbox": "Caixa de texto",
    "basicShape": "Forma",
    "actionButton": "Botão",
    "image": "Imagem (recurso existente)",
    "pageNavigator": "Índice de páginas",
    "bookmarkNavigator": "Índice de bookmarks",
    "visualGroup": "Grupo",
    # Kit V35 Vidro (vídeo): nasce agrupado, forma+texto+botão.
    "kit_menu_lateral": "Kit V35 · Menu lateral azul-marinho",
    "kit_boas_vindas": "Kit V35 · Título de boas-vindas",
    "kit_kpi_vidro": "Kit V35 · Cartão KPI de vidro",
    "kit_painel_escuro": "Kit V35 · Painel escuro de destaque",
    "kit_anel_percentual": "Kit V35 · Anel de percentual",
    "kit_cartao_pessoa": "Kit V35 · Cartão de pessoa/equipe",
}

_NAME_RE = re.compile(r"^[\w-]+$")
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Esperava um objeto JSON em {path}.")
    return data


def _strip_invalid_border_transparency(node: Any, in_scope: bool = False) -> None:
    """Tira transparency da borda, que o esquema PBIR não aceita.

    border só aceita show/color/width/radius (visual.json e tema);
    transparency ali faz o Desktop recusar o arquivo. JSON antigo
    importado de volta não pode reintroduzir a propriedade.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            scoped = in_scope or key in ("visualContainerObjects", "visualStyles")
            if key == "border" and scoped and isinstance(value, list):
                for entry in value:
                    if isinstance(entry, dict):
                        entry.pop("transparency", None)
                        props = entry.get("properties")
                        if isinstance(props, dict):
                            props.pop("transparency", None)
            _strip_invalid_border_transparency(value, scoped)
    elif isinstance(node, list):
        for item in node:
            _strip_invalid_border_transparency(item, in_scope)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    _strip_invalid_border_transparency(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _literal(value: str) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": value}}}


def _literal_text(value: str) -> dict[str, Any]:
    """Literal de texto DAX/PBIR, com apóstrofo dobrado."""
    return _literal("'" + value.replace("'", "''") + "'")


def _literal_color(color: str) -> dict[str, Any]:
    if not _COLOR_RE.fullmatch(color):
        raise ValueError(f"Cor inválida (use #RRGGBB): {color}")
    return {"solid": {"color": _literal(f"'{color}'")}}


def _transparent_image(visual: dict[str, Any]) -> None:
    """Imagem/SVG transparente de verdade no Power BI.

    O tema do conceito grava fundo branco para TODOS os quadros
    (visualStyles "*": background show=true). Imagem sem entrada
    própria de fundo herda esse branco e vira caixa branca atrás
    do logo, mesmo com o SVG sem nenhum rect. Por isso a imagem
    nasce com o fundo do quadro desligado e transparência 100
    gravados no próprio visual.json — é isto que vence o tema.
    """
    objects = visual.setdefault("objects", {})
    if not isinstance(objects, dict):
        objects = {}
        visual["objects"] = objects
    # Fundo da própria imagem: desligado, sem cor, transparência 100.
    entries = objects.get("image")
    entries = [e for e in entries if isinstance(e, dict)] \
        if isinstance(entries, list) else []
    if not entries:
        entries = [{"properties": {}}]
    for entry in entries:
        props = dict(entry.get("properties") or {})
        props.pop("backgroundColor", None)
        props["backgroundEnabled"] = _literal("false")
        props["backgroundTransparency"] = _literal("100D")
        entry["properties"] = props
    objects["image"] = entries
    container = visual.setdefault("visualContainerObjects", {})
    if not isinstance(container, dict):
        container = {}
        visual["visualContainerObjects"] = container
    # Fundo do quadro desligado e transparente; borda só desligada.
    # Esquema PBIR: background aceita show/color/transparency, mas
    # border só aceita show/color/width/radius — transparency na
    # borda faz o Desktop recusar o visual.json inteiro.
    container["background"] = [{"properties": {
        "show": _literal("false"),
        "transparency": _literal("100D"),
    }}]
    container["border"] = [{"properties": {
        "show": _literal("false"),
    }}]


def _unliteral(value: Any) -> Any:
    """Desembrulha expr.Literal ('texto', 14D, true) para valor Python."""
    if isinstance(value, dict):
        expr = value.get("expr")
        if isinstance(expr, dict) and isinstance(expr.get("Literal"), dict):
            raw = expr["Literal"].get("Value")
            if isinstance(raw, str):
                if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
                    return raw[1:-1].replace("''", "'")
                if raw in ("true", "false"):
                    return raw == "true"
                if re.fullmatch(r"-?\d+(\.\d+)?D", raw):
                    return float(raw[:-1])
                if re.fullmatch(r"-?\d+L", raw):
                    return int(raw[:-1])
            return raw
        solid = value.get("solid")
        if isinstance(solid, dict) and "color" in solid:
            return _unliteral(solid["color"])
    return None


def _props(container: Any, card: str) -> dict[str, Any]:
    if isinstance(container, dict):
        entries = container.get(card)
        if isinstance(entries, list) and entries and isinstance(entries[0], dict):
            props = entries[0].get("properties")
            if isinstance(props, dict):
                return props
    return {}


def _set_props(container: dict[str, Any], card: str, props: dict[str, Any]) -> None:
    entries = container.get(card)
    if not (isinstance(entries, list) and entries and isinstance(entries[0], dict)):
        entries = [{"properties": {}}]
        container[card] = entries
    current = entries[0].get("properties")
    if not isinstance(current, dict):
        current = {}
        entries[0]["properties"] = current
    current.update(props)


def visual_text(document: dict[str, Any]) -> str:
    """Texto visível: caixa de texto, botão ou título do quadro."""
    visual = document.get("visual") or {}
    objects = visual.get("objects") or {}
    general = _props(objects, "general")
    paragraphs = general.get("paragraphs")
    if isinstance(paragraphs, list):
        runs = []
        for paragraph in paragraphs:
            if isinstance(paragraph, dict):
                for run in paragraph.get("textRuns") or []:
                    if isinstance(run, dict) and isinstance(run.get("value"), str):
                        runs.append(run["value"])
        if runs:
            return " ".join(runs)
    text_props = _props(objects, "text")
    for key in ("text", "label"):
        value = _unliteral(text_props.get(key))
        if isinstance(value, str) and value:
            return value
    container = visual.get("visualContainerObjects") or {}
    title = _unliteral(_props(container, "title").get("text"))
    return title if isinstance(title, str) else ""


def visual_title(document: dict[str, Any]) -> str:
    """Título gravado no quadro (visualContainerObjects.title.text)."""
    visual = document.get("visual") or {}
    container = visual.get("visualContainerObjects") or {}
    title = _unliteral(_props(container, "title").get("text"))
    return title if isinstance(title, str) else ""


def visual_name(document: dict[str, Any], fallback: str) -> str:
    """Nome que a pessoa vê, sem tocar no nome interno/ID.

    Grupo usa displayName; texto/botão/forma usam o texto escrito;
    os demais quadros usam o título. Sem título gravado, cai no
    resumo dos campos — é esse texto que renomear substitui pelo
    título de verdade.
    """
    group = document.get("visualGroup")
    if isinstance(group, dict) and group.get("displayName"):
        return str(group["displayName"])
    visual = document.get("visual") or {}
    visual_type = str(visual.get("visualType") or "")
    if visual_type in ("textbox", "actionButton", "basicShape", "shape"):
        text = visual_text(document)
        if text:
            return text
    title = visual_title(document)
    if title:
        return title
    return _visual_label(document, fallback)


def visual_action(document: dict[str, Any]) -> dict[str, Any] | None:
    visual = document.get("visual") or {}
    container = visual.get("visualContainerObjects") or {}
    props = _props(container, "visualLink")
    if not props:
        return None
    action = {
        "show": _unliteral(props.get("show")),
        "type": _unliteral(props.get("type")),
    }
    for key in ("bookmark", "navigationSection", "drillthroughSection", "webUrl"):
        value = _unliteral(props.get(key))
        if value is not None:
            action[key] = value
    return action


def _visual_label(document: dict[str, Any], fallback: str) -> str:
    group = document.get("visualGroup")
    if isinstance(group, dict) and group.get("displayName"):
        return str(group["displayName"])
    text = visual_text(document)
    if text:
        return text
    visual = document.get("visual") or {}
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
        return summary + (f" +{len(labels) - 2}" if len(labels) > 2 else "")
    return str(visual.get("visualType") or fallback)


def _page_order(report_dir: Path) -> tuple[list[str], str | None, dict[str, Any]]:
    pages_file = report_dir / "definition" / "pages" / "pages.json"
    if not pages_file.is_file():
        return [], None, {}
    try:
        data = _read_json(pages_file)
    except (OSError, ValueError):
        return [], None, {}
    order = list(dict.fromkeys(name for name in data.get("pageOrder") or [] if isinstance(name, str)))
    active = data.get("activePageName")
    return order, active if isinstance(active, str) else None, data


def inventory(report_dir: Path) -> dict[str, Any]:
    """Inventário completo do relatório, sem descartar objeto nenhum."""
    report_dir = report_dir.expanduser().resolve()
    definition = report_dir / "definition"
    diagnostics: list[str] = []

    report: dict[str, Any] = {}
    report_file = definition / "report.json"
    if report_file.is_file():
        try:
            report = _read_json(report_file)
        except (OSError, ValueError) as error:
            diagnostics.append(f"report.json ilegível: {error}")
    else:
        diagnostics.append("definition/report.json não encontrado.")

    order, active_page, pages_meta = _page_order(report_dir)
    pages_root = definition / "pages"
    page_folders = (
        sorted(path for path in pages_root.iterdir() if path.is_dir())
        if pages_root.is_dir()
        else []
    )
    by_name = {path.name: path for path in page_folders}
    ordered_names = [name for name in order if name in by_name]
    ordered_names += [name for name in by_name if name not in ordered_names]
    for name in order:
        if name not in by_name:
            diagnostics.append(f"Página {name} está em pages.json mas não tem pasta.")

    pages: list[dict[str, Any]] = []
    total_objects = 0
    for index, folder_name in enumerate(ordered_names):
        folder = by_name[folder_name]
        page_file = folder / "page.json"
        page_doc: dict[str, Any] = {}
        page_diag: list[str] = []
        if page_file.is_file():
            try:
                page_doc = _read_json(page_file)
            except (OSError, ValueError) as error:
                page_diag.append(f"page.json ilegível: {error}")
        else:
            page_diag.append("Pasta de página sem page.json.")

        objects: list[dict[str, Any]] = []
        visuals_dir = folder / "visuals"
        visual_folders = (
            sorted(path for path in visuals_dir.iterdir() if path.is_dir())
            if visuals_dir.is_dir()
            else []
        )
        # Arquivos soltos dentro de visuals/ também constam.
        loose = (
            sorted(path for path in visuals_dir.iterdir() if path.is_file())
            if visuals_dir.is_dir()
            else []
        )
        for loose_file in loose:
            objects.append({
                "id": loose_file.name,
                "type": "arquivoSolto",
                "label": loose_file.name,
                "known": False,
                "diagnostic": "Arquivo solto em visuals/ (não é visual PBIR).",
                "document": None,
            })
        for visual_folder in visual_folders:
            visual_file = visual_folder / "visual.json"
            if not visual_file.is_file():
                objects.append({
                    "id": visual_folder.name,
                    "type": "semVisualJson",
                    "label": visual_folder.name,
                    "known": False,
                    "diagnostic": "Pasta de visual sem visual.json.",
                    "document": None,
                })
                continue
            try:
                document = _read_json(visual_file)
            except (OSError, ValueError) as error:
                objects.append({
                    "id": visual_folder.name,
                    "type": "visualJsonIlegivel",
                    "label": visual_folder.name,
                    "known": False,
                    "diagnostic": f"visual.json ilegível: {error}",
                    "document": None,
                })
                continue
            visual = document.get("visual") or {}
            if not isinstance(visual, dict):
                objects.append({
                    "id": visual_folder.name, "folder": visual_folder.name,
                    "type": "visualJsonIlegivel", "label": visual_folder.name,
                    "known": False,
                    "diagnostic": "visual.json com forma inesperada.",
                    "document": None,
                })
                continue
            group = document.get("visualGroup")
            visual_type = (
                "visualGroup"
                if isinstance(group, dict)
                else str(visual.get("visualType") or "semTipo")
            )
            position = document.get("position") or {}
            container = visual.get("visualContainerObjects") or {}
            objects.append({
                "id": str(document.get("name") or visual_folder.name),
                "folder": visual_folder.name,
                "type": visual_type,
                "label": _visual_label(document, visual_folder.name),
                "name": visual_name(document, visual_folder.name),
                "title": visual_title(document),
                "text": visual_text(document),
                "known": visual_type in KNOWN_TYPES,
                "parent_group": document.get("parentGroupName"),
                "is_hidden": bool(document.get("isHidden")),
                "position": {
                    key: position.get(key)
                    for key in ("x", "y", "z", "width", "height", "tabOrder")
                },
                "action": visual_action(document),
                "background": _unliteral(
                    _props(container, "background").get("color")
                ),
                "border": _unliteral(_props(container, "border").get("color")),
                "title_color": _unliteral(
                    _props(container, "title").get("fontColor")
                ),
                "title_show": _unliteral(_props(container, "title").get("show")),
                "background_show": _unliteral(
                    _props(container, "background").get("show")
                ),
                "border_show": _unliteral(_props(container, "border").get("show")),
                "fill": _unliteral(
                    _props(visual.get("objects") or {}, "fill").get("fillColor")
                ),
                "document": document,
            })
        total_objects += len(objects)
        pages.append({
            "id": folder_name,
            "name": str(page_doc.get("displayName") or folder_name),
            "order": index,
            "active": folder_name == active_page,
            "width": page_doc.get("width"),
            "height": page_doc.get("height"),
            "display_option": page_doc.get("displayOption"),
            "visibility": page_doc.get("visibility"),
            "background": _unliteral(
                _props(page_doc.get("objects") or {}, "background").get("color")
            ),
            "objects": objects,
            "document": page_doc or None,
            "diagnostics": page_diag,
        })

    bookmarks, bookmark_meta = _load_bookmarks(report_dir, diagnostics)
    resources, theme = _load_resources(report_dir, report, diagnostics)

    return {
        "report": report_dir.name,
        "report_document": report or None,
        "theme_collection": report.get("themeCollection"),
        "theme": theme,
        "pages_meta": pages_meta or None,
        "active_page": active_page,
        "pages": pages,
        "bookmarks": bookmarks,
        "bookmarks_meta": bookmark_meta,
        "resources": resources,
        "diagnostics": diagnostics,
        "counts": {
            "pages": len(pages),
            "objects": total_objects,
            "bookmarks": len(bookmarks),
            "resources": len(resources),
            "unknown": sum(
                1 for page in pages for obj in page["objects"] if not obj["known"]
            ),
        },
    }


def _load_bookmarks(
    report_dir: Path, diagnostics: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    folder = report_dir / "definition" / "bookmarks"
    if not folder.is_dir():
        return [], None
    meta: dict[str, Any] | None = None
    meta_file = folder / "bookmarks.json"
    if meta_file.is_file():
        try:
            meta = _read_json(meta_file)
        except (OSError, ValueError) as error:
            diagnostics.append(f"bookmarks.json ilegível: {error}")
    bookmarks = []
    for path in sorted(folder.glob("*.bookmark.json")):
        try:
            document = _read_json(path)
        except (OSError, ValueError) as error:
            bookmarks.append({
                "id": path.name.removesuffix(".bookmark.json"),
                "label": path.name,
                "diagnostic": f"Bookmark ilegível: {error}",
                "document": None,
            })
            continue
        bookmarks.append({
            "id": str(document.get("name") or path.name.removesuffix(".bookmark.json")),
            "file": path.name,
            "label": str(document.get("displayName") or document.get("name") or path.name),
            "options": document.get("options") or {},
            "document": document,
        })
    listed = set()
    def collect(items: Any) -> None:
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    if isinstance(item.get("name"), str):
                        listed.add(item["name"])
                    collect(item.get("children"))
    if meta:
        collect(meta.get("items"))
    for bookmark in bookmarks:
        if meta is not None and bookmark["id"] not in listed:
            bookmark["diagnostic"] = "Bookmark fora de bookmarks.json (órfão)."
    return bookmarks, meta


BASE_THEME_NOTE = (
    "Tema base do Power BI: o arquivo fica no Power BI Desktop, "
    "não na pasta do projeto. Está tudo certo, não falta nada."
)


def _is_base_theme_path(path: Any) -> bool:
    """Tema base padrão (BaseThemes/CY24SU10.json e afins).

    Fica registrado no report.json, mas quem fornece o arquivo é o
    próprio Power BI Desktop por dentro. Não é erro, não falta no
    projeto e não deve ser embutido nem recriado na importação.
    """
    parts = [
        part.casefold()
        for part in PurePosixPath(str(path or "").replace("\\", "/")).parts
    ]
    return "basethemes" in parts


def _load_resources(
    report_dir: Path,
    report: dict[str, Any],
    diagnostics: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    # Registro: (pacote, caminho dentro do pacote) -> dados do item.
    # Ex.: StaticResources/RegisteredResources/logo.png fica
    # registrado como pacote "RegisteredResources", path "logo.png".
    registered: dict[tuple[str, str], dict[str, Any]] = {}
    for package in report.get("resourcePackages") or []:
        if not isinstance(package, dict):
            continue
        package_name = str(package.get("name") or "RegisteredResources")
        for item in package.get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                registered[(package_name, item["path"])] = {
                    "package": package_name,
                    "package_type": package.get("type"),
                    "name": item.get("name"),
                    "type": item.get("type"),
                }
    resources: list[dict[str, Any]] = []
    theme: dict[str, Any] | None = None
    static_root = report_dir / "StaticResources"
    files = (
        sorted(path for path in static_root.rglob("*") if path.is_file())
        if static_root.is_dir()
        else []
    )
    seen: set[tuple[str, str]] = set()
    for path in files:
        relative = path.relative_to(static_root).as_posix()
        parts = relative.split("/", 1)
        package_name = parts[0] if len(parts) == 2 else "RegisteredResources"
        package_path = parts[1] if len(parts) == 2 else relative
        entry = registered.get((package_name, package_path))
        if entry is not None:
            seen.add((package_name, package_path))
        item = {
            "path": f"StaticResources/{relative}",
            "name": path.name,
            "size": path.stat().st_size,
            "content_type": mimetypes.guess_type(path.name)[0],
            "registered": entry is not None,
            "package": (entry or {}).get("package") or package_name,
            "package_type": (entry or {}).get("package_type"),
            "package_path": package_path,
            "registered_name": (entry or {}).get("name"),
            "type": (entry or {}).get("type"),
            "file_present": True,
            "is_base_theme": _is_base_theme_path(package_path),
            "embedded_in_export": not _is_base_theme_path(package_path),
            "binary_note": (
                BASE_THEME_NOTE
                if _is_base_theme_path(package_path)
                else "Imagem/fundo vai embutido na exportação completa, "
                "em base64; importar recria este arquivo no projeto."
            ),
        }
        if entry is None and not _is_base_theme_path(package_path):
            item["diagnostic"] = "Recurso sem entrada em report.json."
        resources.append(item)
        if path.suffix.casefold() == ".json" and (
            (entry or {}).get("type") == "CustomTheme"
        ) and not _is_base_theme_path(package_path):
            try:
                document = _read_json(path)
            except (OSError, ValueError):
                document = None
            custom_name = (
                ((report.get("themeCollection") or {}).get("customTheme") or {})
                .get("name")
            )
            is_active = custom_name in (
                path.name, path.stem, (entry or {}).get("name")
            )
            if document is not None and (theme is None or is_active):
                theme = {
                    "name": path.name,
                    "path": item["path"],
                    "document": document,
                }
    # Registrado mas sem arquivo: consta na lista com aviso, sem
    # conteúdo fingido (nada para embutir). Exceção: o tema base
    # (BaseThemes/...) não falta no projeto — o arquivo fica no
    # Power BI Desktop — então consta explicado, sem aviso de erro.
    for (package_name, package_path), entry in sorted(registered.items()):
        if (package_name, package_path) in seen:
            continue
        relative = f"{package_name}/{package_path}"
        is_base_theme = _is_base_theme_path(package_path)
        if not is_base_theme:
            diagnostics.append(
                f"Recurso registrado sem arquivo no projeto: {package_path}"
            )
        resources.append({
            "path": f"StaticResources/{relative}",
            "name": PurePosixPath(package_path).name,
            "size": None,
            "content_type": mimetypes.guess_type(package_path)[0],
            "registered": True,
            "package": package_name,
            "package_type": entry.get("package_type"),
            "package_path": package_path,
            "registered_name": entry.get("name"),
            "type": entry.get("type"),
            "file_present": False,
            "is_base_theme": is_base_theme,
            "embedded_in_export": False,
            "binary_note": (
                BASE_THEME_NOTE
                if is_base_theme
                else "Recurso registrado sem arquivo no projeto: consta o "
                "aviso e não há conteúdo para embutir na exportação."
            ),
            "diagnostic": (
                BASE_THEME_NOTE
                if is_base_theme
                else "Recurso registrado sem arquivo no projeto."
            ),
        })
    return resources, theme

def build_complete_document(
    report_dir: Path,
    positions_by_page: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Exportação v2: todos os objetos, com documento PBIR inteiro."""
    data = inventory(report_dir)
    pages = []
    for page in data["pages"]:
        objects = []
        for obj in page["objects"]:
            exported = {k: v for k, v in obj.items() if k != "document"}
            document = copy.deepcopy(obj.get("document"))
            draft = (positions_by_page or {}).get(page["id"], {}).get(obj["id"])
            if draft and isinstance(document, dict):
                position = document.setdefault("position", {})
                for field in ("x", "y", "width", "height"):
                    if field in draft:
                        position[field] = draft[field]
                exported["position"] = {
                    **(exported.get("position") or {}),
                    **{f: draft[f] for f in draft if f in ("x", "y", "width", "height")},
                }
            exported["document"] = document
            objects.append(exported)
        pages.append({
            "id": page["id"],
            "name": page["name"],
            "order": page["order"],
            "active": page["active"],
            "width": page["width"],
            "height": page["height"],
            "display_option": page["display_option"],
            "visibility": page["visibility"],
            "objects": objects,
            # Alias para quem lia "visuals" na v1.
            "visuals": [
                {
                    "id": obj["id"],
                    "label": obj["label"],
                    "type": obj["type"],
                    "position": {
                        f: (obj.get("position") or {}).get(f)
                        for f in ("x", "y", "width", "height")
                    },
                }
                for obj in objects
            ],
            "document": page["document"],
            "diagnostics": page["diagnostics"],
        })
    # Imagem/fundo EMBUTIDO: cada recurso com arquivo vai dentro do
    # JSON em base64, com nome, tipo, tamanho e sha256, para a
    # exportação sair completa sozinha. Sem arquivo, vai só o aviso.
    resources = []
    report_root = report_dir.expanduser().resolve()
    for resource in data["resources"]:
        exported_resource = dict(resource)
        file_path = report_root / resource["path"]
        if (
            resource.get("file_present")
            and not resource.get("is_base_theme")
            and file_path.is_file()
        ):
            content = file_path.read_bytes()
            exported_resource.update({
                "size": len(content),
                "content_type": (
                    mimetypes.guess_type(resource["name"])[0]
                    or resource.get("content_type")
                ),
                "content_encoding": "base64",
                "content_base64": base64.b64encode(content).decode("ascii"),
                "sha256": hashlib.sha256(content).hexdigest(),
                "embedded_in_export": True,
            })
        else:
            exported_resource.update({
                "content_encoding": None,
                "content_base64": None,
                "sha256": None,
                "embedded_in_export": False,
            })
        resources.append(exported_resource)
    return {
        "format": COMPLETE_FORMAT,
        "version": COMPLETE_VERSION,
        "complete": True,
        "coordinate_unit": "px",
        "report": data["report"],
        "instructions": (
            "Exportação completa: constam TODOS os objetos do BI "
            "(páginas, visuais de qualquer tipo de gráfico — donut, "
            "linha, área, mapa, tabela, matriz, funil, cascata, "
            "medidor, KPI, personalizado etc. —, grupos e filhos, "
            "bookmarks, tema e recursos), porque vai o documento "
            "completo de cada objeto. Edite posição, texto, cor, "
            "ação e opções; mantenha os IDs. Imagem/fundo vai "
            "EMBUTIDO neste JSON, em base64 em "
            "resources[].content_base64 (com nome, tipo e tamanho); "
            "importar recria o arquivo do recurso no projeto e o "
            "registro em report.json. Recurso registrado sem arquivo "
            "consta com aviso, sem conteúdo — exceto o tema base do "
            "Power BI (BaseThemes/...): o arquivo dele fica no "
            "Desktop, não na pasta do projeto, está tudo certo e ele "
            "não vai embutido. Objeto removido desta "
            "lista é excluído ao importar; objeto novo com document "
            "válido é criado."
        ),
        "counts": data["counts"],
        "diagnostics": data["diagnostics"],
        "report_document": data["report_document"],
        "theme_collection": data["theme_collection"],
        "theme": data["theme"],
        "pages_meta": data["pages_meta"],
        "active_page": data["active_page"],
        "pages": pages,
        "bookmarks": data["bookmarks"],
        "bookmarks_meta": data["bookmarks_meta"],
        "resources": resources,
    }


def _safe_name(name: Any, what: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError(f"Nome inválido para {what}: {name!r} (use letras, números, _ ou -).")
    return name


def _safe_resource_path(report_dir: Path, raw_path: Any) -> tuple[Path, str]:
    """Caminho de recurso dentro de StaticResources/, sem fuga."""
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError(f"Caminho de recurso inválido: {raw_path!r}")
    pure = PurePosixPath(raw_path.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise ValueError(f"Caminho de recurso inválido: {raw_path!r}")
    if pure.parts[0] != "StaticResources" or len(pure.parts) < 2:
        raise ValueError(
            "Recurso fora de StaticResources/: "
            f"{raw_path!r}"
        )
    return report_dir.joinpath(*pure.parts), pure.as_posix()


def _guess_resource_type(name: str, declared: Any) -> str:
    if isinstance(declared, str) and declared:
        return declared
    suffix = PurePosixPath(name).suffix.casefold()
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".bmp", ".webp"):
        return "Image"
    if suffix == ".json":
        return "CustomTheme"
    return "Image"


def _restore_resources(
    report_dir: Path,
    document: dict[str, Any],
    notes: list[str],
) -> tuple[int, dict[str, Any]]:
    """Recria arquivo (base64 embutido) e registro de cada recurso.

    Devolve (quantidade recriada, report.json pronto para gravar).
    Conteúdo inválido levanta erro ANTES de gravar qualquer coisa.
    Recurso sem conteúdo embutido (exportação antiga ou arquivo
    que já faltava) consta como aviso, sem arquivo fingido. O tema
    base (BaseThemes/...) nunca é recriado: o arquivo fica no
    Power BI Desktop e está tudo certo.
    """
    prepared: list[tuple[dict[str, Any], Path, str, bytes | None]] = []
    for resource in document.get("resources") or []:
        if not isinstance(resource, dict) or not resource.get("path"):
            continue
        target, relative = _safe_resource_path(report_dir, resource["path"])
        content: bytes | None = None
        encoded = resource.get("content_base64")
        if encoded == "" and resource.get("size") == 0:
            content = b""
        elif isinstance(encoded, str) and encoded:
            try:
                content = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError(
                    f"Conteúdo embutido inválido do recurso "
                    f"{relative}: {error}"
                ) from error
            declared_size = resource.get("size")
            if isinstance(declared_size, int) and declared_size != len(content):
                raise ValueError(
                    f"Tamanho não bate no recurso {relative}: "
                    f"JSON diz {declared_size}, conteúdo tem {len(content)}."
                )
            declared_hash = resource.get("sha256")
            if isinstance(declared_hash, str) and declared_hash and (
                hashlib.sha256(content).hexdigest() != declared_hash
            ):
                raise ValueError(
                    f"Conteúdo embutido não confere (sha256) no recurso {relative}."
                )
        prepared.append((resource, target, relative, content))

    # report.json: parte do documento exportado (ou do atual) e
    # garante o registro de cada recurso recriado.
    report = copy.deepcopy(document.get("report_document")) or {}
    if not report:
        current = report_dir / "definition" / "report.json"
        if current.is_file():
            try:
                report = _read_json(current)
            except (OSError, ValueError):
                report = {}
    packages = report.setdefault("resourcePackages", [])
    if not isinstance(packages, list):
        packages = []
        report["resourcePackages"] = packages

    restored = 0
    for resource, target, relative, content in prepared:
        if resource.get("is_base_theme") or _is_base_theme_path(
            resource.get("package_path") or relative
        ):
            notes.append(f"{BASE_THEME_NOTE} ({relative})")
            continue
        if content is None:
            if not target.is_file():
                notes.append(
                    "Recurso sem conteúdo embutido e sem arquivo no "
                    f"projeto (nada foi fingido): {relative}"
                )
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        restored += 1
        notes.append(
            f"Recurso recriado do JSON (base64): {relative} "
            f"({len(content)} bytes)."
        )
        if resource.get("registered") is False:
            continue
        parts = PurePosixPath(relative).parts
        package_name = str(resource.get("package") or (parts[1] if len(parts) > 2 else "RegisteredResources"))
        package_path = str(
            resource.get("package_path") or ("/".join(parts[2:]) if len(parts) > 2 else parts[-1])
        )
        package = next(
            (entry for entry in packages
             if isinstance(entry, dict) and entry.get("name") == package_name),
            None,
        )
        if package is None:
            package = {
                "name": package_name,
                "type": resource.get("package_type") or package_name,
                "items": [],
            }
            packages.append(package)
        items = package.setdefault("items", [])
        item_name = (
            resource.get("registered_name")
            or PurePosixPath(package_path).stem
        )
        item = next(
            (entry for entry in items
             if isinstance(entry, dict) and entry.get("path") == package_path),
            None,
        )
        entry_data = {
            "name": item_name,
            "path": package_path,
            "type": _guess_resource_type(
                str(resource.get("name") or package_path),
                resource.get("type"),
            ),
        }
        if item is None:
            items.append(entry_data)
        else:
            item.update(entry_data)
    return restored, report

def apply_complete_document(
    report_dir: Path, document: dict[str, Any]
) -> dict[str, Any]:
    """Grava a exportação v2 de volta nos arquivos PBIR.

    Cria/atualiza página, objeto e bookmark listados; exclui objeto
    e bookmark que sumiram da lista completa. Imagem/fundo embutido
    em base64 é recriado em StaticResources/ com o registro em
    report.json (o backup ZIP é feito por quem chama, na tela).
    Recurso sem conteúdo embutido e sem arquivo vira aviso, não
    arquivo fingido. O tema base (BaseThemes/...) não é recriado:
    o arquivo fica no Desktop e está tudo certo.
    """
    if document.get("format") != COMPLETE_FORMAT or document.get("version") != COMPLETE_VERSION:
        raise ValueError("Este arquivo não é uma exportação completa v2 do StudioBI.")
    report_dir = report_dir.expanduser().resolve()
    definition = report_dir / "definition"
    pages_root = definition / "pages"
    pages_root.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    written = {"pages": 0, "objects": 0, "bookmarks": 0, "deleted": 0, "resources": 0}

    incoming_pages = document.get("pages")
    if not isinstance(incoming_pages, list) or not incoming_pages:
        raise ValueError("A exportação completa precisa conter as páginas.")

    # Valida IDs e duplicados de tudo antes de gravar qualquer
    # coisa: falhar na 2ª página não pode deixar a 1ª reescrita.
    _seen_pages: set[str] = set()
    for _page in incoming_pages:
        if not isinstance(_page, dict):
            raise ValueError("Página inválida na exportação completa.")
        _pid = _safe_name(_page.get("id"), "página")
        if _pid in _seen_pages:
            raise ValueError(f"Página duplicada na exportação: {_pid}")
        _seen_pages.add(_pid)
        _seen_objs: set[str] = set()
        for _obj in _page.get("objects") or []:
            if not isinstance(_obj, dict) or not isinstance(_obj.get("document"), dict):
                continue
            _oid = _safe_name(_obj.get("id"), "objeto")
            if _oid in _seen_objs:
                raise ValueError(f"Objeto duplicado na exportação: {_oid}")
            _seen_objs.add(_oid)
    for _bm in document.get("bookmarks") or []:
        if isinstance(_bm, dict) and isinstance(_bm.get("document"), dict):
            _safe_name(_bm.get("id"), "bookmark")

    # Recursos: valida o base64 de todos antes de gravar
    # página/objeto, recria os arquivos e prepara o report.json.
    written["resources"], _report_document = _restore_resources(
        report_dir, document, notes
    )

    page_order: list[str] = []
    for page in incoming_pages:
        if not isinstance(page, dict):
            raise ValueError("Página inválida na exportação completa.")
        page_id = _safe_name(page.get("id"), "página")
        page_order.append(page_id)
        folder = pages_root / page_id
        folder.mkdir(parents=True, exist_ok=True)
        page_doc = copy.deepcopy(page.get("document")) or {}
        page_doc["name"] = page_id
        if page.get("name"):
            page_doc["displayName"] = page["name"]
        for field, key in (("width", "width"), ("height", "height"),
                           ("display_option", "displayOption"),
                           ("visibility", "visibility")):
            if page.get(field) is not None:
                page_doc[key] = page[field]
        page_doc.setdefault("$schema",
            "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json")
        page_doc.setdefault("displayOption", "FitToPage")
        _write_json(folder / "page.json", page_doc)
        written["pages"] += 1

        visuals_dir = folder / "visuals"
        visuals_dir.mkdir(parents=True, exist_ok=True)
        keep: set[str] = set()
        for obj in page.get("objects") or []:
            if not isinstance(obj, dict):
                continue
            doc = obj.get("document")
            if not isinstance(doc, dict):
                notes.append(
                    f"Objeto {obj.get('id')} sem document: mantido só no "
                    "inventário, não gravado (era diagnóstico)."
                )
                if isinstance(obj.get("id"), str):
                    keep.add(obj["id"])
                continue
            obj_id = _safe_name(obj.get("id"), "objeto")
            doc = copy.deepcopy(doc)
            doc["name"] = obj_id
            # Posição editada fora do document também vale.
            position = obj.get("position")
            if isinstance(position, dict):
                current = doc.setdefault("position", {})
                for field in ("x", "y", "z", "width", "height", "tabOrder"):
                    if position.get(field) is not None:
                        current[field] = position[field]
            if "is_hidden" in obj:
                if obj["is_hidden"]:
                    doc["isHidden"] = True
                else:
                    doc.pop("isHidden", None)
            if "parent_group" in obj:
                if obj["parent_group"]:
                    doc["parentGroupName"] = obj["parent_group"]
                else:
                    doc.pop("parentGroupName", None)
            # Campo legível editado no JSON (diferente do que o
            # document diz) também vale.
            _derived_name = visual_name(doc, obj_id)
            if obj.get("name") and obj["name"] != _derived_name:
                _apply_visible_name(doc, str(obj["name"]))
            elif obj.get("title") and obj["title"] != visual_title(doc):
                _apply_visible_name(doc, str(obj["title"]))
            if obj.get("text") and obj["text"] != visual_text(doc):
                _vtype = str((doc.get("visual") or {}).get("visualType") or "")
                if _vtype in ("textbox", "actionButton", "basicShape", "shape"):
                    _apply_visible_name(doc, str(obj["text"]))
            _visual = doc.get("visual") if isinstance(doc.get("visual"), dict) else None
            if _visual is not None:
                _container = _visual.setdefault("visualContainerObjects", {})
                for _field, _card, _prop in (
                    ("background", "background", "color"),
                    ("border", "border", "color"),
                    ("title_color", "title", "fontColor"),
                ):
                    _current = _unliteral(_props(_container, _card).get(_prop))
                    if obj.get(_field) and obj[_field] != _current:
                        _set_props(_container, _card, {
                            _prop: _literal_color(str(obj[_field])),
                        })
                _action = obj.get("action")
                if isinstance(_action, dict) and _action.get("type"):
                    _cur_action = visual_action(doc) or {}
                    if _action.get("type") != _cur_action.get("type") or any(
                        _action.get(k) != _cur_action.get(k)
                        for k in ("bookmark", "navigationSection", "webUrl",
                                  "drillthroughSection")
                        if _action.get(k) is not None
                    ):
                        _props_action = {
                            "show": _literal("true"),
                            "type": _literal_text(str(_action["type"])),
                        }
                        for _k in ("bookmark", "navigationSection", "webUrl",
                                   "drillthroughSection"):
                            if _action.get(_k):
                                _props_action[_k] = _literal_text(str(_action[_k]))
                        _container["visualLink"] = [{"properties": _props_action}]
            _write_json(visuals_dir / obj_id / "visual.json", doc)
            keep.add(obj_id)
            written["objects"] += 1
        for existing in list(visuals_dir.iterdir()):
            if existing.is_dir() and existing.name not in keep:
                shutil.rmtree(existing)
                written["deleted"] += 1
                notes.append(f"Objeto excluído (sumiu da lista completa): {existing.name}")

    # Páginas que sumiram da lista completa são excluídas.
    for existing in list(pages_root.iterdir()):
        if existing.is_dir() and existing.name not in page_order:
            shutil.rmtree(existing)
            written["deleted"] += 1
            notes.append(f"Página excluída (sumiu da lista completa): {existing.name}")

    pages_meta = copy.deepcopy(document.get("pages_meta")) or {}
    pages_meta["$schema"] = pages_meta.get(
        "$schema",
        "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
    )
    pages_meta["pageOrder"] = page_order
    active = document.get("active_page")
    pages_meta["activePageName"] = active if active in page_order else page_order[0]
    _write_json(pages_root / "pages.json", pages_meta)

    bookmarks = document.get("bookmarks") or []
    bookmarks_dir = definition / "bookmarks"
    if True:  # sincroniza mesmo com lista vazia (remover todos)
        bookmarks_dir.mkdir(parents=True, exist_ok=True)
        keep_bm: set[str] = set()
        for bookmark in bookmarks:
            if not isinstance(bookmark, dict) or not isinstance(bookmark.get("document"), dict):
                notes.append(f"Bookmark {bookmark.get('id')} sem document: não gravado.")
                continue
            bm_id = _safe_name(bookmark.get("id"), "bookmark")
            doc = copy.deepcopy(bookmark["document"])
            doc["name"] = bm_id
            if bookmark.get("label"):
                doc["displayName"] = bookmark["label"]
            if isinstance(bookmark.get("options"), dict):
                doc["options"] = bookmark["options"]
            _write_json(bookmarks_dir / f"{bm_id}.bookmark.json", doc)
            keep_bm.add(bm_id)
            written["bookmarks"] += 1
        for existing in list(bookmarks_dir.glob("*.bookmark.json")):
            if existing.name.removesuffix(".bookmark.json") not in keep_bm:
                existing.unlink()
                written["deleted"] += 1
                notes.append(f"Bookmark excluído: {existing.name}")
        meta = copy.deepcopy(document.get("bookmarks_meta")) or {}
        meta.setdefault(
            "$schema",
            "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/bookmarksMetadata/1.0.0/schema.json",
        )
        def _prune(items):
            kept = []
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                if item.get("children"):
                    item = {**item, "children": _prune(item["children"])}
                    if item["children"] or item.get("name") in keep_bm:
                        kept.append(item)
                elif item.get("name") in keep_bm:
                    kept.append(item)
            return kept
        meta["items"] = _prune(meta.get("items"))
        def _listed(items):
            names = set()
            for item in items or []:
                if isinstance(item, dict):
                    if item.get("name"):
                        names.add(item["name"])
                    names |= _listed(item.get("children"))
            return names
        for bm in sorted(keep_bm - _listed(meta["items"])):
            meta["items"].append({"name": bm})
        _write_json(bookmarks_dir / "bookmarks.json", meta)

    # Tema: grava o documento do tema no recurso registrado dele
    # (o arquivo já foi recriado do base64; isto aplica edição do
    # documento do tema feita no JSON).
    theme = document.get("theme")
    if isinstance(theme, dict) and isinstance(theme.get("document"), dict):
        if theme.get("path") and _is_base_theme_path(theme["path"]):
            notes.append("Tema base não é gravado por cima: arquivo fica no Desktop.")
        elif theme.get("path"):
            theme_path, theme_relative = _safe_resource_path(
                report_dir, theme["path"]
            )
            _write_json(theme_path, theme["document"])
            notes.append(f"Tema gravado em {theme_relative}.")
        else:
            notes.append("Tema sem caminho no JSON: não gravado.")

    # report.json com o registro dos recursos recriados.
    if _report_document:
        _write_json(definition / "report.json", _report_document)
    return {"written": written, "notes": notes}


def parse_complete_document(content: bytes) -> dict[str, Any]:
    try:
        document = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"JSON inválido: {error}") from error
    if not isinstance(document, dict):
        raise ValueError("O JSON deve conter um objeto.")
    return document


# ---------------------------------------------------------------- edição

def _visual_path(report_dir: Path, page_id: str, object_id: str) -> Path:
    visuals = (
        report_dir / "definition" / "pages" / _safe_name(page_id, "página")
        / "visuals"
    )
    direct = visuals / _safe_name(object_id, "objeto") / "visual.json"
    if direct.is_file() or not visuals.is_dir():
        return direct
    # name interno pode diferir do nome da pasta: procura pelo name.
    for folder in sorted(visuals.iterdir()):
        candidate = folder / "visual.json"
        if not candidate.is_file():
            continue
        try:
            if _read_json(candidate).get("name") == object_id:
                return candidate
        except (OSError, ValueError):
            continue
    return direct


def rename_entries(report_dir: Path) -> list[dict[str, Any]]:
    """Lista corrida de tudo que tem nome visível, para renomear.

    Páginas, peças de todas as páginas (grupo e filhos incluídos) e
    botões de mostrar/esconder. O nome interno/ID vai junto só para
    a ferramenta saber onde gravar; renomear nunca muda esse código,
    então botão, interação e referência continuam ligados.
    """
    data = inventory(report_dir)
    page_names = {page["id"]: page["name"] for page in data["pages"]}
    entries: list[dict[str, Any]] = []
    for page in data["pages"]:
        entries.append({
            "key": f"page:{page['id']}",
            "kind": "page",
            "page_id": page["id"],
            "page_name": page["name"],
            "id": page["id"],
            "type": "page",
            "name": page["name"],
            "editable": page.get("document") is not None,
            "diagnostic": "; ".join(page.get("diagnostics") or []),
            "position": None,
            "is_hidden": page.get("visibility") == "HiddenInViewMode",
            "parent_group": None,
        })
        for obj in page["objects"]:
            entries.append({
                "key": f"object:{page['id']}:{obj['id']}",
                "kind": "object",
                "page_id": page["id"],
                "page_name": page["name"],
                "id": obj["id"],
                "type": obj["type"],
                "name": obj.get("name") or obj["label"],
                "editable": obj.get("document") is not None,
                "diagnostic": obj.get("diagnostic") or "",
                "position": obj.get("position"),
                "is_hidden": bool(obj.get("is_hidden")),
                "parent_group": obj.get("parent_group"),
                "action": obj.get("action"),
            })
    for bookmark in data["bookmarks"]:
        document = bookmark.get("document") or {}
        state = document.get("explorationState") or {}
        active = state.get("activeSection")
        entries.append({
            "key": f"bookmark:{bookmark['id']}",
            "kind": "bookmark",
            "page_id": active if isinstance(active, str) else "",
            "page_name": page_names.get(active, "") if isinstance(active, str) else "",
            "id": bookmark["id"],
            "type": "bookmark",
            "name": bookmark["label"],
            "editable": bookmark.get("document") is not None,
            "diagnostic": bookmark.get("diagnostic") or "",
            "position": None,
            "is_hidden": False,
            "parent_group": None,
        })
    return entries


def _apply_visible_name(document: dict[str, Any], new_name: str) -> None:
    """Grava o nome onde o Power BI guarda o nome visível."""
    group = document.get("visualGroup")
    if isinstance(group, dict):
        group["displayName"] = new_name
        return
    visual = document.setdefault("visual", {})
    visual_type = str(visual.get("visualType") or "")
    objects = visual.setdefault("objects", {})
    if visual_type == "textbox":
        general = _props(objects, "general")
        paragraphs = general.get("paragraphs")
        if isinstance(paragraphs, list) and paragraphs:
            first_run = None
            for paragraph in paragraphs:
                if not isinstance(paragraph, dict):
                    continue
                for run in paragraph.get("textRuns") or []:
                    if isinstance(run, dict):
                        if first_run is None:
                            first_run = run
                        else:
                            run["value"] = ""
            if first_run is not None:
                first_run["value"] = new_name
                return
        _set_props(objects, "general", {
            "paragraphs": [{
                "textRuns": [{
                    "value": new_name,
                    "textStyle": {
                        "fontFamily": "Segoe UI",
                        "fontSize": "18pt",
                        "color": "#14245A",
                    },
                }],
                "horizontalTextAlignment": "left",
            }]
        })
        return
    if visual_type in ("actionButton", "basicShape", "shape",
                       "pageNavigator", "bookmarkNavigator"):
        # Renomear não liga texto que estava desligado.
        current_show = _unliteral(_props(objects, "text").get("show"))
        _set_props(objects, "text", {
            "show": _literal("false" if current_show is False else "true"),
            "text": _literal_text(new_name),
        })
        return
    container = visual.setdefault("visualContainerObjects", {})
    current = _props(container, "title")
    show = _unliteral(current.get("show"))
    # Imagem nomeada não ganha título desenhado por cima dela: o
    # nome fica guardado e aparece nas listas do Power BI.
    if visual_type == "image" and show is None:
        show = False
    _set_props(container, "title", {
        "show": _literal("true" if show is not False else "false"),
        "text": _literal_text(new_name),
    })


def rename_many(
    report_dir: Path, changes: list[dict[str, Any]]
) -> dict[str, Any]:
    """Renomeia vários elementos de uma vez, validando tudo antes.

    Nome vazio ou repetido (na mesma página, entre páginas ou entre
    botões de mostrar/esconder) recusa o lote inteiro sem gravar
    nada. Só o nome visível muda: código interno, arquivo e
    referência de botão/interação ficam como estão.
    """
    report_dir = report_dir.expanduser().resolve()
    entries = {entry["key"]: entry for entry in rename_entries(report_dir)}
    wanted: dict[str, str] = {}
    for change in changes:
        key = str(change.get("key") or "")
        entry = entries.get(key)
        if entry is None:
            raise ValueError("Um dos elementos da lista não existe mais. Atualize a página e tente de novo.")
        if not entry["editable"]:
            raise ValueError(
                f"“{entry['name']}” não dá para renomear por aqui: "
                "o arquivo dele está incompleto. Nada foi gravado."
            )
        new_name = str(change.get("name") or "").strip()
        if not new_name:
            raise ValueError(
                f"O nome de “{entry['name']}” ficou vazio. "
                "Escreva um nome ou volte ao nome atual. Nada foi gravado."
            )
        if new_name != entry["name"]:
            wanted[key] = new_name
    if not wanted:
        return {"count": 0, "changes": []}

    def scope(entry: dict[str, Any]) -> tuple[str, str]:
        if entry["kind"] == "object":
            return ("object", entry["page_id"])
        return (entry["kind"], "")

    final_names: dict[tuple[str, str], dict[str, str]] = {}
    for key, entry in entries.items():
        final = wanted.get(key, entry["name"])
        final_names.setdefault(scope(entry), {})[key] = final
    for key, new_name in wanted.items():
        entry = entries[key]
        twins = [
            other for other_key, other in final_names[scope(entry)].items()
            if other_key != key and other.casefold() == new_name.casefold()
        ]
        if twins:
            where = (
                f"na página {entry['page_name']}"
                if entry["kind"] == "object" and entry["page_name"]
                else "na lista"
            )
            raise ValueError(
                f"Já existe “{new_name}” {where}. "
                "Use um nome diferente para não confundir. Nada foi gravado."
            )

    documents: dict[Path, dict[str, Any]] = {}

    def load(path: Path) -> dict[str, Any]:
        if path not in documents:
            documents[path] = _read_json(path)
        return documents[path]

    applied = []
    for key, new_name in wanted.items():
        entry = entries[key]
        if entry["kind"] == "page":
            path = (
                report_dir / "definition" / "pages"
                / _safe_name(entry["id"], "página") / "page.json"
            )
            load(path)["displayName"] = new_name
        elif entry["kind"] == "bookmark":
            path = (
                report_dir / "definition" / "bookmarks"
                / f"{_safe_name(entry['id'], 'bookmark')}.bookmark.json"
            )
            load(path)["displayName"] = new_name
        else:
            path = _visual_path(report_dir, entry["page_id"], entry["id"])
            _apply_visible_name(load(path), new_name)
        applied.append({
            "key": key, "kind": entry["kind"], "type": entry["type"],
            "page_name": entry["page_name"],
            "old": entry["name"], "new": new_name,
        })
    for path, document in documents.items():
        _write_json(path, document)
    return {"count": len(applied), "changes": applied}


def edit_object(
    report_dir: Path, page_id: str, object_id: str, changes: dict[str, Any]
) -> str:
    """Edita um objeto qualquer e grava no visual.json dele."""
    path = _visual_path(report_dir, page_id, object_id)
    if not path.is_file():
        raise FileNotFoundError(f"Objeto não encontrado: {object_id}")
    document = _read_json(path)
    visual = document.setdefault("visual", {}) if "visualGroup" not in document else None
    for field in ("x", "y", "z", "width", "height", "tabOrder"):
        value = changes.get(field)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
        ):
            raise ValueError(f"Campo {field} precisa ser número.")
    if (changes.get("width") or 1) <= 0 or (changes.get("height") or 1) <= 0:
        raise ValueError("Largura e altura precisam ser positivas.")
    if changes.get("parent_group"):
        if changes["parent_group"] == object_id:
            raise ValueError("Uma peça não pode ficar dentro dela mesma.")
        data = inventory(report_dir)
        page = next((pg for pg in data["pages"] if pg["id"] == page_id), None)
        group_ids = {
            obj["id"] for obj in (page or {}).get("objects", [])
            if obj["type"] == "visualGroup"
        }
        if changes["parent_group"] not in group_ids:
            raise ValueError("Esse grupo não existe nesta página.")
    if isinstance(document.get("visualGroup"), dict) and any(
        changes.get(field)
        for field in ("background", "border", "title", "title_color",
                      "text", "fill", "action_type")
    ):
        raise ValueError(
            "Grupo não tem fundo/título/texto próprio aqui; "
            "mude as peças de dentro dele."
        )

    position = document.setdefault("position", {})
    for field in ("x", "y", "z", "width", "height", "tabOrder"):
        if changes.get(field) is not None:
            position[field] = changes[field]
    if "is_hidden" in changes:
        if changes["is_hidden"]:
            document["isHidden"] = True
        else:
            document.pop("isHidden", None)
    if "parent_group" in changes:
        if changes["parent_group"]:
            document["parentGroupName"] = _safe_name(changes["parent_group"], "grupo")
        else:
            document.pop("parentGroupName", None)

    group = document.get("visualGroup")
    if isinstance(group, dict):
        if changes.get("label"):
            group["displayName"] = changes["label"]
        if changes.get("group_mode") in ("ScaleMode", "ScrollMode"):
            group["groupMode"] = changes["group_mode"]
    elif isinstance(visual, dict):
        container = visual.setdefault("visualContainerObjects", {})
        # Só grava o que foi pedido: cor nova não reseta largura,
        # raio, transparência nem liga título que estava desligado.
        if changes.get("background"):
            _set_props(container, "background", {
                "show": _literal("true"),
                "color": _literal_color(changes["background"]),
            })
        if changes.get("border") or changes.get("border_width") is not None \
                or changes.get("radius") is not None:
            props = {"show": _literal("true")}
            if changes.get("border"):
                props["color"] = _literal_color(changes["border"])
            if changes.get("border_width") is not None:
                props["width"] = _literal(f"{float(changes['border_width']):g}D")
            if changes.get("radius") is not None:
                props["radius"] = _literal(f"{float(changes['radius']):g}D")
            _set_props(container, "border", props)
        if changes.get("title") is not None or changes.get("title_color") \
                or changes.get("title_show") is not None:
            props = {}
            if changes.get("title") is not None:
                props["text"] = _literal_text(str(changes["title"]))
                if changes.get("title_show") is None:
                    props["show"] = _literal("true")
            if changes.get("title_color"):
                props["fontColor"] = _literal_color(changes["title_color"])
            if changes.get("title_show") is not None:
                props["show"] = _literal(
                    "true" if changes["title_show"] else "false"
                )
            _set_props(container, "title", props)

        visual_type = visual.get("visualType")
        objects = visual.setdefault("objects", {})
        if changes.get("text") is not None and visual_type not in (
            "textbox", "actionButton", "basicShape", "shape",
            "pageNavigator", "bookmarkNavigator",
        ):
            raise ValueError("Texto escrito só vale para texto, botão e forma.")
        if changes.get("text") is not None:
            if visual_type == "textbox":
                # Troca só o texto, preservando fonte, tamanho, cor,
                # negrito e alinhamento que já estavam no arquivo.
                general = _props(objects, "general")
                paragraphs = general.get("paragraphs")
                first_style: dict[str, Any] = {}
                alignment = "left"
                if isinstance(paragraphs, list) and paragraphs:
                    first = paragraphs[0] if isinstance(paragraphs[0], dict) else {}
                    alignment = first.get("horizontalTextAlignment") or "left"
                    runs = first.get("textRuns") or []
                    if runs and isinstance(runs[0], dict):
                        first_style = dict(runs[0].get("textStyle") or {})
                if not first_style:
                    first_style = {
                        "fontFamily": "Segoe UI",
                        "fontSize": f"{int(changes.get('font_size', 18))}pt",
                        "color": changes.get("text_color") or "#FFFFFF",
                    }
                else:
                    if changes.get("font_size") is not None:
                        first_style["fontSize"] = f"{int(changes['font_size'])}pt"
                    if changes.get("text_color"):
                        first_style["color"] = changes["text_color"]
                _set_props(objects, "general", {
                    "paragraphs": [{
                        "textRuns": [{
                            "value": changes["text"],
                            "textStyle": first_style,
                        }],
                        "horizontalTextAlignment": alignment,
                    }]
                })
            else:
                # Botão/forma/navegador: texto no card text.
                _set_props(objects, "text", {
                    "show": _literal("true"),
                    "text": _literal_text(str(changes["text"])),
                })
                if changes.get("text_color"):
                    _set_props(objects, "text", {
                        "fontColor": _literal_color(changes["text_color"]),
                    })
        if visual_type in ("basicShape", "shape"):
            if changes.get("fill"):
                _set_props(objects, "fill", {
                    "show": _literal("true"),
                    "fillColor": _literal_color(changes["fill"]),
                })
            if changes.get("shape_type"):
                _set_props(objects, "general", {
                    "shapeType": _literal_text(str(changes["shape_type"])),
                })
        if changes.get("action_type"):
            action_type = changes["action_type"]
            props = {
                "show": _literal("true"),
                "type": _literal_text(str(action_type)),
            }
            target = changes.get("action_target") or ""
            if action_type == "Bookmark":
                props["bookmark"] = _literal_text(_safe_name(target, "bookmark"))
            elif action_type == "PageNavigation":
                props["navigationSection"] = _literal_text(_safe_name(target, "página"))
            elif action_type == "Drillthrough":
                props["drillthroughSection"] = _literal_text(
                    _safe_name(target, "página")
                )
            elif action_type == "WebUrl":
                props["webUrl"] = _literal_text(str(target))
            existing = container.get("visualLink")
            if isinstance(existing, list) and existing and isinstance(existing[0], dict):
                merged = dict(existing[0])
                merged_props = dict(merged.get("properties") or {})
                for stale in ("bookmark", "navigationSection", "webUrl",
                              "drillthroughSection"):
                    merged_props.pop(stale, None)
                merged_props.update(props)
                merged["properties"] = merged_props
                container["visualLink"] = [merged]
            else:
                container["visualLink"] = [{"properties": props}]
        elif changes.get("action_type") == "":
            container.pop("visualLink", None)

    _write_json(path, document)
    return f"Objeto {object_id} atualizado no projeto."


def _schema_of(report_dir: Path) -> str:
    for path in sorted(report_dir.glob("definition/pages/*/visuals/*/visual.json")):
        try:
            schema = _read_json(path).get("$schema")
        except (OSError, ValueError):
            continue
        if isinstance(schema, str):
            return schema
    return (
        "https://developer.microsoft.com/json-schemas/fabric/item/report/"
        "definition/visualContainer/2.2.0/schema.json"
    )


def _new_id(report_dir: Path, prefix: str) -> str:
    existing = {
        path.parent.name
        for path in report_dir.glob("definition/pages/*/visuals/*/visual.json")
    }
    while True:
        candidate = f"{prefix}{uuid.uuid4().hex[:12]}"
        if candidate not in existing:
            return candidate


# --- Kit V35 Vidro -------------------------------------------------
# Componentes do vídeo que o Power BI consegue de verdade, gravados
# como objetos PBIR agrupados (forma + texto + botão com ação).
# O que o BI não faz: vidro desfocado, animação circular ao trocar
# de página e hover que levanta o cartão. Aproximação: fundo branco
# semitransparente, borda clara, canto bem redondo, sombra do tema.
_V35 = {
    "navy": "#101E4A", "navy2": "#16265C", "blue": "#2F6BFF",
    "mint": "#19C39C", "amber": "#FFB13B", "lilac": "#7C6CF0",
    "ink": "#14245A", "muted": "#7C86AD", "line": "#D9DFF5",
    "white": "#FFFFFF",
}


def _kit_doc(report_dir, page_id, group_id, z, visual_type,
             x, y, width, height, *, objects=None, background=None,
             transparency=0, border=None, radius=24, action=None):
    object_id = _new_id(report_dir, "studiobi")
    container: dict[str, Any] = {
        "title": [{"properties": {"show": _literal("false")}}],
        "visualHeader": [{"properties": {"show": _literal("false")}}],
    }
    if background:
        container["background"] = [{"properties": {
            "show": _literal("true"),
            "color": _literal_color(background),
            "transparency": _literal(f"{transparency}D"),
        }}]
    if border:
        container["border"] = [{"properties": {
            "show": _literal("true"),
            "color": _literal_color(border),
            "width": _literal("1D"),
            "radius": _literal(f"{radius}D"),
        }}]
    if action:
        container["visualLink"] = [{"properties": {
            "show": _literal("true"),
            "type": _literal("'PageNavigation'"),
            "navigationSection": _literal_text(str(action)),
        }}]
    if visual_type == "image":
        # Foto/logo do kit também nasce transparente: sem isto o
        # fundo branco do tema vira caixa atrás da imagem.
        if not isinstance(objects, dict):
            objects = {}
        holder = {"objects": objects, "visualContainerObjects": container}
        _transparent_image(holder)
        objects = holder["objects"]
        container = holder["visualContainerObjects"]
    document = {
        "$schema": _schema_of(report_dir),
        "name": object_id,
        "position": {"x": x, "y": y, "z": z, "width": width,
                     "height": height, "tabOrder": z},
        "parentGroupName": group_id,
        "annotations": [{"name": "studiobi:componente", "value": "kit_v35"}],
        "visual": {
            "visualType": visual_type,
            "objects": objects or {},
            "visualContainerObjects": container,
        },
    }
    _write_json(_visual_path(report_dir, page_id, object_id), document)
    return object_id


def _kit_text(report_dir, page_id, group_id, z, x, y, width, height,
              runs, *, align="left"):
    """runs: [(texto, fonte, tamanho_pt, cor, itálico, negrito)]"""
    objects: dict[str, Any] = {}
    _set_props(objects, "general", {"paragraphs": [{
        "textRuns": [{
            "value": value,
            "textStyle": {
                "fontFamily": font, "fontSize": f"{size}pt",
                "color": color, "italic": italic, "bold": bold,
            },
        } for value, font, size, color, italic, bold in runs],
        "horizontalTextAlignment": align,
    }]})
    return _kit_doc(report_dir, page_id, group_id, z, "textbox",
                    x, y, width, height, objects=objects)


def _kit_shape(report_dir, page_id, group_id, z, x, y, width, height,
               fill, *, shape="rectangle", transparency=0, line=None):
    objects: dict[str, Any] = {}
    _set_props(objects, "general", {"shapeType": _literal_text(str(shape))})
    _set_props(objects, "fill", {
        "show": _literal("true"), "fillColor": _literal_color(fill),
        "transparency": _literal(f"{transparency}D"),
    })
    _set_props(objects, "line", {
        "show": _literal("true" if line else "false"),
        **({"lineColor": _literal_color(line)} if line else {}),
    })
    return _kit_doc(report_dir, page_id, group_id, z, "basicShape",
                    x, y, width, height, objects=objects)


def _create_kit(report_dir, page_id, kind, *, text, resource_name,
                data, page, max_z):
    """Nasce o kit inteiro agrupado; ele arrasta/junta como um só."""
    label = text or CREATABLE[kind]
    page_w = int(page.get("width") or 1920)
    page_h = int(page.get("height") or 1080)
    group_id = _new_id(report_dir, "studiobi")
    _write_json(_visual_path(report_dir, page_id, group_id), {
        "$schema": _schema_of(report_dir),
        "name": group_id,
        "position": {"x": 24, "y": 24, "z": int(max_z) + 1000,
                     "width": 320, "height": 200,
                     "tabOrder": int(max_z) + 1000},
        "annotations": [{"name": "studiobi:componente", "value": kind}],
        "visualGroup": {"displayName": label, "groupMode": "ScaleMode",
                        "objects": {}},
    })
    z = int(max_z) + 1001

    def nxt():
        nonlocal z
        z += 1
        return z

    sans, serif = "Segoe UI", "Georgia"
    if kind == "kit_menu_lateral":
        height = max(page_h - 48, 320)
        _kit_shape(report_dir, page_id, group_id, nxt(), 24, 24, 96,
                   height, _V35["navy"])
        _kit_shape(report_dir, page_id, group_id, nxt(), 48, 48, 48, 48,
                   _V35["blue"], shape="oval")
        _kit_text(report_dir, page_id, group_id, nxt(), 48, 58, 48, 30,
                  [("✦", sans, 16, _V35["white"], False, True)],
                  align="center")
        icons = ["⌂", "▦", "◔", "👥", "⚙"]
        for index, target in enumerate(data["pages"][:5]):
            top = 140 + index * 84
            if top + 64 > height:
                break
            active = target["id"] == page_id
            if active:
                _kit_shape(report_dir, page_id, group_id, nxt(), 40, top,
                           64, 64, _V35["blue"], shape="oval")
            objects: dict[str, Any] = {}
            _set_props(objects, "shape",
                       {"tileShape": _literal("'rectangle'")})
            _set_props(objects, "fill", {
                "show": _literal("false"),
                "fillColor": _literal_color(_V35["navy"]),
            })
            _set_props(objects, "text", {
                "show": _literal("true"),
                "text": _literal_text(str(icons[index])),
                "fontColor": _literal_color(_V35["white"]),
                "fontSize": _literal("16D"),
            })
            _set_props(objects, "outline", {"show": _literal("false")})
            _kit_doc(report_dir, page_id, group_id, nxt(), "actionButton",
                     40, top, 64, 64, objects=objects,
                     action=target["id"])
        _kit_shape(report_dir, page_id, group_id, nxt(), 48,
                   24 + height - 84, 48, 48, _V35["mint"], shape="oval")
    elif kind == "kit_boas_vindas":
        name = text or "você"
        _kit_text(report_dir, page_id, group_id, nxt(), 160, 36, 900, 84,
                  [("Welcome Back, ", sans, 40, _V35["ink"], False, True),
                   (name, serif, 42, _V35["blue"], True, False)])
        _kit_text(report_dir, page_id, group_id, nxt(), 162, 122, 700, 34,
                  [("Aqui está o resumo de hoje · valores do seu modelo",
                    sans, 13, _V35["muted"], False, False)])
        # Busca e avatar do topo, como no vídeo (forma + texto).
        _kit_shape(report_dir, page_id, group_id, nxt(),
                   page_w - 560, 44, 380, 56, _V35["white"],
                   transparency=20, line=_V35["line"])
        _kit_text(report_dir, page_id, group_id, nxt(),
                   page_w - 532, 60, 320, 30,
                  [("⌕  Buscar…", sans, 13, _V35["muted"], False, False)])
        _kit_shape(report_dir, page_id, group_id, nxt(),
                   page_w - 140, 40, 64, 64, _V35["lilac"], shape="oval")
        _kit_text(report_dir, page_id, group_id, nxt(),
                   page_w - 140, 58, 64, 30,
                  [("●", sans, 14, _V35["white"], False, True)],
                  align="center")
    elif kind == "kit_kpi_vidro":
        _kit_shape(report_dir, page_id, group_id, nxt(), 160, 190, 380,
                   190, _V35["white"], transparency=28, line=_V35["line"])
        _kit_shape(report_dir, page_id, group_id, nxt(), 188, 216, 52, 52,
                   _V35["blue"], shape="oval")
        _kit_text(report_dir, page_id, group_id, nxt(), 188, 228, 52, 30,
                  [("◔", sans, 15, _V35["white"], False, True)],
                  align="center")
        _kit_text(report_dir, page_id, group_id, nxt(), 256, 222, 260, 30,
                  [(label.upper(), sans, 11, _V35["muted"], False, True)])
        _kit_text(report_dir, page_id, group_id, nxt(), 188, 282, 260, 56,
                  [("1.284", sans, 34, _V35["ink"], False, True)])
        _kit_text(report_dir, page_id, group_id, nxt(), 188, 340, 260, 28,
                  [("▲ 12% no período · exemplo", sans, 11,
                    _V35["mint"], False, True)])
        # Mini gráfico de barras dentro do cartão.
        for index, bar_h in enumerate((18, 30, 24, 42, 36)):
            _kit_shape(report_dir, page_id, group_id, nxt(),
                       420 + index * 20, 356 - bar_h, 13, bar_h,
                       _V35["blue"])
    elif kind == "kit_painel_escuro":
        x = max(page_w - 520, 640)
        _kit_shape(report_dir, page_id, group_id, nxt(), x, 190, 460, 420,
                   _V35["navy"])
        _kit_text(report_dir, page_id, group_id, nxt(), x + 32, 218, 396,
                  32, [("MONITOR · DESTAQUE", sans, 11, "#8FA3E8",
                        False, True)])
        _kit_text(report_dir, page_id, group_id, nxt(), x + 32, 254, 396,
                  60, [("98,6%", sans, 36, _V35["white"], False, True)])
        # Linha de pulso: segmentos finos em verde-menta.
        points = [(0, 70), (52, 70), (76, 26), (104, 104), (128, 70),
                  (196, 70), (220, 20), (248, 110), (272, 70), (396, 70)]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            _kit_shape(report_dir, page_id, group_id, nxt(),
                       x + 32 + x1, 350 + min(y1, y2),
                       max(x2 - x1, 4), max(abs(y2 - y1), 4),
                       _V35["mint"])
        for index, (name, value) in enumerate(
                (("Hoje", "1.284"), ("Semana", "8.412"), ("Meta", "92%"))):
            top = 500 + index * 0
            _kit_text(report_dir, page_id, group_id, nxt(),
                      x + 32 + index * 140, top, 130, 28,
                      [(name.upper(), sans, 10, "#8FA3E8", False, True)])
            _kit_text(report_dir, page_id, group_id, nxt(),
                      x + 32 + index * 140, top + 26, 130, 36,
                      [(value, sans, 20, _V35["white"], False, True)])
    elif kind == "kit_anel_percentual":
        _kit_shape(report_dir, page_id, group_id, nxt(), 160, 420, 340,
                   300, _V35["white"], transparency=28, line=_V35["line"])
        _kit_text(report_dir, page_id, group_id, nxt(), 188, 446, 284, 32,
                  [(label, sans, 15, _V35["ink"], False, True)])
        # Anel: círculo cheio + miolo branco + % no centro. O arco
        # exato quem faz é rosca/medidor ligado ao dado; aqui nasce
        # o desenho pronto para trocar pelo visual do modelo.
        _kit_shape(report_dir, page_id, group_id, nxt(), 240, 500, 180,
                   180, _V35["mint"], shape="oval")
        _kit_shape(report_dir, page_id, group_id, nxt(), 266, 526, 128,
                   128, _V35["white"], shape="oval")
        _kit_text(report_dir, page_id, group_id, nxt(), 266, 566, 128, 48,
                  [("85%", sans, 26, _V35["ink"], False, True)],
                  align="center")
    elif kind == "kit_cartao_pessoa":
        _kit_shape(report_dir, page_id, group_id, nxt(), 560, 420, 340,
                   300, _V35["white"], transparency=28, line=_V35["line"])
        if resource_name:
            objects = {}
            _set_props(objects, "general", {"imageUrl": {"expr": {
                "ResourcePackageItem": {
                    "PackageName": "RegisteredResources",
                    "PackageType": 1, "ItemName": resource_name,
                }}}})
            _kit_doc(report_dir, page_id, group_id, nxt(), "image",
                     676, 448, 108, 108, objects=objects)
        else:
            _kit_shape(report_dir, page_id, group_id, nxt(), 676, 448, 108,
                       108, _V35["lilac"], shape="oval")
            _kit_text(report_dir, page_id, group_id, nxt(), 676, 486, 108,
                      40, [("👤", sans, 24, _V35["white"], False, True)],
                      align="center")
        _kit_text(report_dir, page_id, group_id, nxt(), 588, 572, 284, 36,
                  [(label, sans, 17, _V35["ink"], False, True)],
                  align="center")
        _kit_text(report_dir, page_id, group_id, nxt(), 588, 610, 284, 30,
                  [("Equipe · ★★★★★ 4,9", sans, 12, _V35["muted"],
                    False, False)], align="center")
        _kit_shape(report_dir, page_id, group_id, nxt(), 660, 652, 140, 44,
                   _V35["blue"])
        _kit_text(report_dir, page_id, group_id, nxt(), 660, 662, 140, 28,
                  [("Ver perfil", sans, 12, _V35["white"], False, True)],
                  align="center")
    return group_id


def create_object(
    report_dir: Path,
    page_id: str,
    kind: str,
    *,
    text: str = "",
    resource_name: str = "",
    action_type: str = "",
    action_target: str = "",
    fill: str = "#151A2D",
    text_color: str = "#FFFFFF",
) -> str:
    """Cria componente básico clicando numa lista (texto/forma/botão/
    imagem de recurso existente/índice/grupo)."""
    if kind not in CREATABLE:
        raise ValueError(f"Componente não criável: {kind}")
    report_dir = report_dir.expanduser().resolve()
    page_folder = report_dir / "definition" / "pages" / _safe_name(page_id, "página")
    if not (page_folder / "page.json").is_file():
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    data = inventory(report_dir)
    page = next(p for p in data["pages"] if p["id"] == page_id)
    max_z = max(
        [(obj.get("position") or {}).get("z") or 0 for obj in page["objects"]],
        default=0,
    )
    if kind.startswith("kit_"):
        return _create_kit(
            report_dir, page_id, kind, text=text,
            resource_name=resource_name, data=data, page=page,
            max_z=max_z,
        )
    object_id = _new_id(report_dir, "studiobi")
    document: dict[str, Any] = {
        "$schema": _schema_of(report_dir),
        "name": object_id,
        "position": {
            "x": 40, "y": 40, "z": int(max_z) + 1000,
            "width": 260, "height": 80, "tabOrder": int(max_z) + 1000,
        },
        "annotations": [{"name": "studiobi:componente", "value": kind}],
    }
    label = text or CREATABLE[kind]
    if kind == "visualGroup":
        document["visualGroup"] = {
            "displayName": label,
            "groupMode": "ScaleMode",
            "objects": {},
        }
    else:
        visual: dict[str, Any] = {"visualType": kind, "objects": {},
                                  "visualContainerObjects": {}}
        document["visual"] = visual
        objects = visual["objects"]
        if kind == "textbox":
            _set_props(objects, "general", {
                "paragraphs": [{
                    "textRuns": [{
                        "value": label,
                        "textStyle": {"fontFamily": "Segoe UI",
                                      "fontSize": "18pt", "color": text_color},
                    }],
                    "horizontalTextAlignment": "left",
                }]
            })
        elif kind == "basicShape":
            _set_props(objects, "general", {"shapeType": _literal("'rectangle'")})
            _set_props(objects, "fill", {
                "show": _literal("true"), "fillColor": _literal_color(fill),
            })
            _set_props(objects, "text", {
                "show": _literal("true"), "text": _literal_text(str(label)),
                "fontColor": _literal_color(text_color),
            })
        elif kind == "actionButton":
            _set_props(objects, "shape", {"tileShape": _literal("'rectangle'")})
            _set_props(objects, "fill", {
                "show": _literal("true"), "fillColor": _literal_color(fill),
            })
            _set_props(objects, "text", {
                "show": _literal("true"), "text": _literal_text(str(label)),
                "fontColor": _literal_color(text_color),
                "fontSize": _literal("12D"),
            })
            _set_props(objects, "outline", {
                "show": _literal("true"), "lineColor": _literal_color(text_color),
                "weight": _literal("1D"),
            })
        elif kind == "image":
            if not resource_name:
                raise ValueError("Escolha um recurso de imagem já registrado.")
            _set_props(objects, "general", {
                "imageUrl": {
                    "expr": {
                        "ResourcePackageItem": {
                            "PackageName": "RegisteredResources",
                            "PackageType": 1,
                            "ItemName": resource_name,
                        }
                    }
                }
            })
            _transparent_image(visual)
        elif kind in ("pageNavigator", "bookmarkNavigator"):
            _set_props(objects, "layout", {"orientation": _literal("'vertical'")})
            _set_props(objects, "text", {
                "show": _literal("true"),
                "fontColor": _literal_color(text_color),
            })
            _set_props(objects, "fill", {
                "show": _literal("true"), "fillColor": _literal_color(fill),
            })
        if action_type:
            # Reusa a gravação de ação do edit_object depois de criar.
            pass
    _write_json(_visual_path(report_dir, page_id, object_id), document)
    if action_type:
        edit_object(report_dir, page_id, object_id, {
            "action_type": action_type, "action_target": action_target,
        })
    return object_id


# --- Colar SVG ------------------------------------------------------
# Lugarzinho para colar o código SVG que outra IA gerou (logo da
# empresa, ícone, desenho): valida, sobe como recurso registrado e
# coloca o objeto de imagem na página. SVG é desenho feito de
# código, então antes de gravar conferimos que é desenho mesmo —
# nada de script, evento de clique ou link para fora do projeto.
_SVG_FORBIDDEN_TAGS = {
    "script", "foreignobject", "iframe", "object", "embed", "link",
    "meta", "base", "form", "input",
}
_SVG_MAX_BYTES = 5 * 1024 * 1024
# Fundo que a própria ferramenta gera; não é desenho que ele subiu.
_SVG_TOOL_BACKGROUNDS = {"fundoexecutivo.svg"}


def _svg_local_name(tag: Any) -> str:
    return str(tag).rsplit("}", 1)[-1].rsplit(":", 1)[-1].casefold()


def _svg_length(value: Any) -> float | None:
    """Comprimento SVG (260, 260px, 20mm...) em px; % não resolve."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(
        r"\s*([0-9]*\.?[0-9]+)\s*(px|pt|pc|mm|cm|in)?\s*", value
    )
    if not match:
        return None
    number = float(match.group(1))
    factor = {
        None: 1.0, "px": 1.0, "pt": 96 / 72, "pc": 16.0,
        "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0,
    }[match.group(2)]
    return number * factor


def _svg_reference_problem(value: str) -> str | None:
    """None se a referência é interna; senão, o que foi achado."""
    target = value.strip()
    if not target or target.startswith("#"):
        return None
    if re.match(r"data:image/(png|jpe?g|gif|webp|svg\+xml)[;,]", target, re.I):
        return None
    return f"link para fora do desenho: {target[:80]}"


def validate_svg(svg_text: str) -> dict[str, Any]:
    """Valida o SVG colado e devolve o desenho pronto para gravar.

    Aceita com ou sem declaração XML. Recusa (ValueError dizendo o
    que achou) script, evento, link externo e o que não for SVG.
    viewBox ausente é inferido de width/height (ou 300x150) e
    gravado no desenho, junto do xmlns se faltar.
    """
    if not isinstance(svg_text, str) or not svg_text.strip():
        raise ValueError("Cole o código SVG na caixa para eu conferir.")
    text = svg_text.strip().lstrip("\ufeff")
    if len(text.encode("utf-8")) > _SVG_MAX_BYTES:
        raise ValueError("Esse SVG passa de 5 MB — grande demais para subir.")
    problems: list[str] = []
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        problems.append("declaração DOCTYPE/ENTITY (não é desenho, é risco)")
    if re.search(r"<\?xml-stylesheet", text, re.I):
        problems.append("folha de estilo externa (xml-stylesheet)")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(
            f"Isso não é um SVG válido: o código não fecha direito ({error})."
        ) from error
    if _svg_local_name(root.tag) != "svg":
        raise ValueError(
            "Isso não é um SVG: o código precisa começar com <svg ...> "
            f"e o que veio começa com <{_svg_local_name(root.tag)}>.",
        )
    for element in root.iter():
        tag = _svg_local_name(element.tag)
        if tag in _SVG_FORBIDDEN_TAGS:
            problems.append(f"elemento <{tag}> dentro do desenho")
        for attr, value in element.attrib.items():
            name = _svg_local_name(attr)
            if name.startswith("on") and len(name) > 2:
                problems.append(f"evento {name} em <{tag}>")
            if name in ("href", "src"):
                problem = _svg_reference_problem(str(value))
                if problem:
                    problems.append(problem)
            if name == "style":
                for target in re.findall(r"url\(\s*['\"]?([^'\")]+)", str(value)):
                    problem = _svg_reference_problem(target)
                    if problem:
                        problems.append(problem)
                if re.search(r"expression\s*\(|javascript:", str(value), re.I):
                    problems.append(f"código escondido no estilo de <{tag}>")
        if tag == "style" and element.text:
            if re.search(r"@import", element.text, re.I):
                problems.append("importação de estilo externo (@import)")
            for target in re.findall(r"url\(\s*['\"]?([^'\")]+)", element.text):
                problem = _svg_reference_problem(target)
                if problem:
                    problems.append(problem)
    if problems:
        unique = list(dict.fromkeys(problems))
        raise ValueError(
            "Não subi esse SVG porque achei: " + "; ".join(unique[:6])
            + ". Peça para a IA gerar só o desenho, sem script nem link."
        )

    width = _svg_length(root.get("width"))
    height = _svg_length(root.get("height"))
    view_box = None
    raw_view_box = root.get("viewBox") or root.get("viewbox")
    if isinstance(raw_view_box, str):
        numbers: list[float] = []
        if re.fullmatch(r"[\d\s,.\-+eE]+", raw_view_box.strip()):
            try:
                numbers = [
                    float(part)
                    for part in re.split(r"[\s,]+", raw_view_box.strip())
                    if part
                ]
            except ValueError:
                numbers = []
        if (
            len(numbers) == 4
            and all(number == number and abs(number) != float("inf")
                    for number in numbers)
            and numbers[2] > 0 and numbers[3] > 0
        ):
            view_box = numbers
    if view_box is None:
        view_box = [0.0, 0.0, width or 300.0, height or 150.0]
    if width is None:
        width = view_box[2]
    if height is None:
        height = view_box[3]

    # Grava xmlns/viewBox que faltarem, sem reescrever o desenho dele.
    opening = re.search(r"<svg\b[^>]*>", text, re.I)
    if opening:
        tag_text = opening.group(0)
        additions = ""
        if not re.search(r"\bxmlns\s*=", tag_text):
            additions += ' xmlns="http://www.w3.org/2000/svg"'
        if not re.search(r"\bviewBox\s*=", tag_text):
            additions += (
                f' viewBox="{view_box[0]:g} {view_box[1]:g} '
                f'{view_box[2]:g} {view_box[3]:g}"'
            )
        if additions:
            if tag_text.endswith("/>"):
                new_tag = tag_text[:-2].rstrip() + additions + "/>"
            else:
                new_tag = tag_text[:-1].rstrip() + additions + ">"
            text = text[:opening.start()] + new_tag + text[opening.end():]
    return {
        "svg": text,
        "width": width,
        "height": height,
        "view_box": view_box,
        "size": len(text.encode("utf-8")),
    }


# Presets rápidos de cor principal: ele clica e o desenho inteiro
# troca, sem abrir o código. Azul hoje, roxo amanhã, amarelo depois.
SVG_COLOR_PRESETS: dict[str, str] = {
    "Azul": "#2563EB",
    "Roxo": "#7C3AED",
    "Amarelo": "#FACC15",
    "Verde neon": "#39FF14",
    "Vermelho": "#EF4444",
}

_SVG_NAMED_COLORS = {
    "black": "#000000", "silver": "#C0C0C0", "gray": "#808080",
    "grey": "#808080", "white": "#FFFFFF", "maroon": "#800000",
    "red": "#FF0000", "purple": "#800080", "fuchsia": "#FF00FF",
    "magenta": "#FF00FF", "green": "#008000", "lime": "#00FF00",
    "olive": "#808000", "yellow": "#FFFF00", "navy": "#000080",
    "blue": "#0000FF", "teal": "#008080", "aqua": "#00FFFF",
    "cyan": "#00FFFF", "orange": "#FFA500", "pink": "#FFC0CB",
    "gold": "#FFD700", "brown": "#A52A2A", "violet": "#EE82EE",
    "indigo": "#4B0082", "coral": "#FF7F50", "salmon": "#FA8072",
    "khaki": "#F0E68C", "beige": "#F5F5DC", "ivory": "#FFFFF0",
    "turquoise": "#40E0D0", "skyblue": "#87CEEB",
    "royalblue": "#4169E1", "darkblue": "#00008B",
    "darkgreen": "#006400", "darkred": "#8B0000",
    "lightblue": "#ADD8E6", "lightgreen": "#90EE90",
    "hotpink": "#FF69B4", "deeppink": "#FF1493",
    "limegreen": "#32CD32", "forestgreen": "#228B22",
    "steelblue": "#4682B4", "slategray": "#708090",
    "slategrey": "#708090", "dimgray": "#696969",
    "dimgrey": "#696969", "whitesmoke": "#F5F5F5",
    "rebeccapurple": "#663399",
}

# Só estes atributos carregam cor do desenho. id/href/class ficam de
# fora para um "#abc" de referência de gradiente não virar "cor".
_SVG_COLOR_ATTRS = (
    "fill", "stroke", "stop-color", "color", "flood-color",
    "lighting-color", "background", "background-color",
    "border-color", "outline-color", "text-decoration-color",
    "caret-color", "column-rule-color",
)
_SVG_COLOR_TOKEN = re.compile(
    r"#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{4}\b"
    r"|#[0-9a-fA-F]{3}\b"
    r"|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}"
    r"(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)"
    r"|\b(?:" + "|".join(sorted(_SVG_NAMED_COLORS, key=len, reverse=True)) + r")\b",
    re.I,
)
_SVG_ATTR_VALUE = re.compile(
    r"\b(" + "|".join(_SVG_COLOR_ATTRS + ("style",)) +
    r")\s*=\s*(\"[^\"]*\"|'[^']*')",
    re.I,
)
_SVG_STYLE_BLOCK = re.compile(
    r"(<style\b[^>]*>)(.*?)(</style\s*>)", re.I | re.S
)


def _normalize_svg_color(token: str) -> str | None:
    """Token de cor do desenho -> #RRGGBB maiúsculo (ou None)."""
    raw = token.strip()
    if raw.startswith("#"):
        digits = raw[1:]
        if len(digits) in (3, 4):
            digits = "".join(char * 2 for char in digits[:3])
        elif len(digits) == 8:
            digits = digits[:6]
        elif len(digits) != 6:
            return None
        return "#" + digits.upper()
    match = re.fullmatch(
        r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})"
        r"(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)",
        raw, re.I,
    )
    if match:
        parts = [min(255, int(match.group(index))) for index in (1, 2, 3)]
        return "#%02X%02X%02X" % tuple(parts)
    return _SVG_NAMED_COLORS.get(raw.casefold())


def _svg_color_segments(svg_text: str) -> list[tuple[int, int]]:
    """Trechos do código onde cor pode morar: atributo de cor/estilo
    e bloco <style>. Texto visível e id/href ficam de fora."""
    segments: list[tuple[int, int]] = []
    for match in _SVG_ATTR_VALUE.finditer(svg_text):
        quoted = match.group(2)
        start = match.start(2) + 1
        segments.append((start, start + len(quoted) - 2))
    for match in _SVG_STYLE_BLOCK.finditer(svg_text):
        segments.append((match.start(2), match.end(2)))
    return sorted(segments)


def svg_colors(svg_text: str) -> list[dict[str, Any]]:
    """Cores que o desenho usa, da mais usada para a menos usada.

    Cada uma vira um seletor de cor na tela: trocar ali troca a cor
    no desenho inteiro, sem ele mexer no código. A primeira cor
    "viva" (não cinza/preto/branco) é a principal, alvo dos presets.
    """
    counts: dict[str, int] = {}
    order: dict[str, int] = {}
    for start, end in _svg_color_segments(svg_text):
        segment = re.sub(
            r"url\([^)]*\)", "", svg_text[start:end], flags=re.I
        )
        for token in _SVG_COLOR_TOKEN.findall(segment):
            color = _normalize_svg_color(token)
            if color is None:
                continue
            if color not in order:
                order[color] = len(order)
            counts[color] = counts.get(color, 0) + 1
    ranked = sorted(counts, key=lambda c: (-counts[c], order[c]))

    def vivid(color: str) -> bool:
        parts = [int(color[index:index + 2], 16) for index in (1, 3, 5)]
        return max(parts) - min(parts) > 30

    principal = next((c for c in ranked if vivid(c)), ranked[0] if ranked else None)
    return [
        {"color": color, "count": counts[color],
         "principal": color == principal}
        for color in ranked
    ]


def svg_preset_mapping(svg_text: str, preset_color: str) -> dict[str, str]:
    """Preset de cor principal levando os tons dela junto.

    Emblema amarelo tem o amarelo principal, o degradê claro e o
    texto em outro amarelo: trocar só o principal deixaria o resto
    amarelo. Cores vivas da mesma família (matiz perto) giram para
    o matiz do preset mantendo claro/escuro; neutro (preto, branco,
    cinza) não mexe.
    """
    import colorsys

    preset = _normalize_svg_color(preset_color)
    colors = svg_colors(svg_text)
    principal = next(
        (item["color"] for item in colors if item["principal"]), None
    )
    if not preset or not principal:
        return {}
    if preset == principal:
        return {}

    def hls(color: str) -> tuple[float, float, float]:
        parts = [int(color[index:index + 2], 16) / 255
                 for index in (1, 3, 5)]
        return colorsys.rgb_to_hls(*parts)

    principal_hue, _, principal_sat = hls(principal)
    preset_hue, _, _ = hls(preset)
    mapping: dict[str, str] = {}
    for item in colors:
        color = item["color"]
        hue, lightness, saturation = hls(color)
        if saturation < 0.12:
            continue
        distance = abs(hue - principal_hue)
        distance = min(distance, 1 - distance)
        if color != principal and distance > 0.125:  # ~45 graus
            continue
        if color == principal:
            mapping[color] = preset
            continue
        red, green, blue = colorsys.hls_to_rgb(
            preset_hue, lightness, max(saturation, principal_sat * 0.7)
        )
        mapping[color] = "#%02X%02X%02X" % (
            round(red * 255), round(green * 255), round(blue * 255)
        )
    return mapping


def replace_svg_colors(
    svg_text: str, mapping: dict[str, str]
) -> str:
    """Troca cores do desenho inteiro de uma vez, sem efeito dominó.

    Azul->roxo e roxo->amarelo no mesmo salvar não podem se
    contaminar: cada cor vira um marcador temporário e só no fim
    entra a cor nova. Alfa de #RRGGBBAA é preservado.
    """
    normalized: dict[str, str] = {}
    for old, new in mapping.items():
        old_color = _normalize_svg_color(str(old))
        new_color = _normalize_svg_color(str(new))
        if old_color and new_color and old_color != new_color:
            normalized[old_color] = new_color
    if not normalized:
        return svg_text
    placeholders = {
        color: f"\x00studiobi-cor-{index}\x00"
        for index, color in enumerate(normalized)
    }

    def swap_segment(segment: str) -> str:
        # url(#gradiente) não é cor: protege antes de trocar.
        protected: list[str] = []

        def keep(match: re.Match[str]) -> str:
            protected.append(match.group(0))
            return f"\x00studiobi-url-{len(protected) - 1}\x00"

        segment = re.sub(r"url\([^)]*\)", keep, segment, flags=re.I)

        def replace(match: re.Match[str]) -> str:
            token = match.group(0)
            color = _normalize_svg_color(token)
            if color is None or color not in placeholders:
                return token
            alpha = ""
            if token.startswith("#") and len(token) == 9:
                alpha = token[7:].upper()
            elif token.startswith("#") and len(token) == 5:
                alpha = token[4] * 2
            return placeholders[color] + alpha

        segment = _SVG_COLOR_TOKEN.sub(replace, segment)
        for index, original in enumerate(protected):
            segment = segment.replace(
                f"\x00studiobi-url-{index}\x00", original
            )
        return segment

    pieces: list[str] = []
    cursor = 0
    for start, end in _svg_color_segments(svg_text):
        if start < cursor:  # trecho dentro de outro já tratado
            continue
        pieces.append(svg_text[cursor:start])
        pieces.append(swap_segment(svg_text[start:end]))
        cursor = end
    pieces.append(svg_text[cursor:])
    text = "".join(pieces)
    for color, placeholder in placeholders.items():
        text = text.replace(placeholder, normalized[color])
    return text


def _svg_file_name(name: str) -> str:
    """Nome que ele deu -> arquivo seguro (Logo da Empresa.svg)."""
    raw = str(name or "").strip()
    if raw.casefold().endswith(".svg"):
        raw = raw[:-4]
    slug = unicodedata.normalize("NFKD", raw)
    slug = slug.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", slug).strip("-_")
    return f"{slug or 'Desenho'}.svg"


def _register_resource(report_dir: Path, file_name: str) -> None:
    """Registra o arquivo em report.json como imagem do projeto."""
    report_path = report_dir / "definition" / "report.json"
    report: dict[str, Any] = {}
    if report_path.is_file():
        report = _read_json(report_path)
    packages = report.setdefault("resourcePackages", [])
    if not isinstance(packages, list):
        packages = []
        report["resourcePackages"] = packages
    package = next(
        (entry for entry in packages
         if isinstance(entry, dict) and entry.get("name") == "RegisteredResources"),
        None,
    )
    if package is None:
        package = {
            "name": "RegisteredResources",
            "type": "RegisteredResources",
            "items": [],
        }
        packages.append(package)
    items = package.setdefault("items", [])
    item = next(
        (entry for entry in items
         if isinstance(entry, dict) and entry.get("path") == file_name),
        None,
    )
    if item is None:
        items.append({"name": file_name, "path": file_name, "type": "Image"})
    else:
        # Nome registrado pode diferir do arquivo (logo123): quem
        # aponta para ele quebraria se renomeasse aqui.
        item["path"] = file_name
        item["type"] = "Image"
        item.setdefault("name", file_name)
    _write_json(report_path, report)


def place_svg_image(
    report_dir: Path,
    page_id: str,
    file_name: str,
    *,
    x: float = 40,
    y: float = 40,
    width: float = 260,
    height: float = 160,
) -> str:
    """Coloca um SVG já subido na página, como objeto de imagem."""
    report_dir = report_dir.expanduser().resolve()
    page_folder = report_dir / "definition" / "pages" / _safe_name(page_id, "página")
    if not (page_folder / "page.json").is_file():
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    resource = (
        report_dir / "StaticResources" / "RegisteredResources" / file_name
    )
    if not resource.is_file():
        raise FileNotFoundError(f"SVG não encontrado no projeto: {file_name}")
    if width <= 0 or height <= 0:
        raise ValueError("Largura e altura precisam ser maiores que zero.")
    data = inventory(report_dir)
    page = next((p for p in data["pages"] if p["id"] == page_id), None)
    max_z = max(
        [(obj.get("position") or {}).get("z") or 0
         for obj in (page or {}).get("objects") or []],
        default=0,
    )
    object_id = _new_id(report_dir, "studiobi")
    label = PurePosixPath(file_name).stem
    objects: dict[str, Any] = {}
    _set_props(objects, "general", {
        "imageUrl": {
            "expr": {
                "ResourcePackageItem": {
                    "PackageName": "RegisteredResources",
                    "PackageType": 1,
                    "ItemName": file_name,
                }
            }
        }
    })
    document: dict[str, Any] = {
        "$schema": _schema_of(report_dir),
        "name": object_id,
        "position": {
            "x": float(x), "y": float(y), "z": int(max_z) + 1000,
            "width": float(width), "height": float(height),
            "tabOrder": int(max_z) + 1000,
        },
        "annotations": [
            {"name": "studiobi:componente", "value": "image"},
            {"name": "studiobi:svg", "value": file_name},
        ],
        "visual": {
            "visualType": "image",
            "objects": objects,
            "visualContainerObjects": {
                "title": [{"properties": {
                    "show": _literal("false"),
                    "text": _literal_text(str(label)),
                }}],
                "visualHeader": [{"properties": {
                    "show": _literal("false"),
                }}],
            },
        },
    }
    _transparent_image(document["visual"])
    _write_json(_visual_path(report_dir, page_id, object_id), document)
    return object_id


def upload_svg(
    report_dir: Path,
    page_id: str,
    svg_text: str,
    *,
    name: str = "Desenho",
    x: float = 40,
    y: float = 40,
    width: float = 260,
    height: float = 160,
) -> dict[str, Any]:
    """Sobe o SVG colado e já coloca o objeto na página escolhida.

    Valida antes de gravar qualquer coisa. Mesmo nome com desenho
    diferente ganha sufixo, para não trocar o desenho de objeto que
    já usa o arquivo antigo.
    """
    checked = validate_svg(svg_text)
    report_dir = report_dir.expanduser().resolve()
    page_folder = report_dir / "definition" / "pages" / _safe_name(page_id, "página")
    if not (page_folder / "page.json").is_file():
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    resources_dir = report_dir / "StaticResources" / "RegisteredResources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    file_name = _svg_file_name(name)
    target = resources_dir / file_name
    counter = 2
    while target.is_file() and target.read_text(
        encoding="utf-8-sig", errors="replace"
    ).strip() != checked["svg"]:
        stem = PurePosixPath(_svg_file_name(name)).stem
        file_name = f"{stem}-{counter}.svg"
        target = resources_dir / file_name
        counter += 1
    target.write_text(checked["svg"], encoding="utf-8")
    _register_resource(report_dir, file_name)
    object_id = place_svg_image(
        report_dir, page_id, file_name,
        x=x, y=y, width=width, height=height,
    )
    return {
        "file_name": file_name,
        "object_id": object_id,
        "page_id": page_id,
        "size": checked["size"],
        "width": checked["width"],
        "height": checked["height"],
    }


def update_uploaded_svg(
    report_dir: Path,
    file_name: str,
    svg_text: str,
) -> dict[str, Any]:
    """Substitui o desenho de um SVG já subido, no mesmo arquivo.

    Vale para todas as páginas que usam esse SVG (o objeto aponta
    para o arquivo), mantendo posição e tamanho de cada objeto.
    Mesma validação de segurança do colar: script/link externo não
    entra nem editando.
    """
    checked = validate_svg(svg_text)
    report_dir = report_dir.expanduser().resolve()
    safe_name = PurePosixPath(str(file_name)).name
    if safe_name != str(file_name) or not safe_name.casefold().endswith(".svg"):
        raise ValueError(f"Nome de SVG inválido: {file_name}")
    target = (
        report_dir / "StaticResources" / "RegisteredResources" / safe_name
    )
    if not target.is_file():
        raise FileNotFoundError(f"SVG não encontrado no projeto: {safe_name}")
    target.write_text(checked["svg"], encoding="utf-8")
    _register_resource(report_dir, safe_name)
    # Quem já usa esse desenho também fica transparente: trocar o
    # arquivo sem desligar o fundo do quadro mantinha a caixa
    # branca do tema atrás do logo novo.
    for visual_path in report_dir.glob(
        "definition/pages/*/visuals/*/visual.json"
    ):
        try:
            document = _read_json(visual_path)
        except (OSError, ValueError):
            continue
        visual = document.get("visual")
        if not isinstance(visual, dict) or visual.get("visualType") != "image":
            continue
        general = _props(visual.get("objects") or {}, "general")
        item = (((general.get("imageUrl") or {}).get("expr") or {})
                .get("ResourcePackageItem") or {})
        if item.get("ItemName") != safe_name:
            continue
        _transparent_image(visual)
        _write_json(visual_path, document)
    return {
        "file_name": safe_name,
        "size": checked["size"],
        "width": checked["width"],
        "height": checked["height"],
        "colors": svg_colors(checked["svg"]),
    }


def list_uploaded_svgs(report_dir: Path) -> list[dict[str, Any]]:
    """SVGs já no projeto, para reaproveitar sem colar de novo."""
    report_dir = report_dir.expanduser().resolve()
    data = inventory(report_dir)
    uploaded: list[dict[str, Any]] = []
    for resource in data["resources"]:
        name = str(resource.get("name") or "")
        if (
            not name.casefold().endswith(".svg")
            or name.casefold() in _SVG_TOOL_BACKGROUNDS
            or not resource.get("file_present")
            or resource.get("package") != "RegisteredResources"
        ):
            continue
        path = report_dir / str(resource["path"])
        entry: dict[str, Any] = {
            "name": name,
            "path": resource["path"],
            "size": resource.get("size"),
            "registered": bool(resource.get("registered")),
            "svg": None,
            "diagnostic": None,
        }
        try:
            checked = validate_svg(path.read_text(encoding="utf-8-sig"))
            entry.update({
                "svg": checked["svg"],
                "width": checked["width"],
                "height": checked["height"],
                "colors": svg_colors(checked["svg"]),
            })
        except (OSError, ValueError) as error:
            entry["diagnostic"] = str(error)
        uploaded.append(entry)
    return uploaded


def duplicate_object(report_dir: Path, page_id: str, object_id: str) -> str:
    path = _visual_path(report_dir, page_id, object_id)
    if not path.is_file():
        raise FileNotFoundError(f"Objeto não encontrado: {object_id}")
    document = _read_json(path)
    new_id = _new_id(report_dir, "studiobi")
    document["name"] = new_id
    position = document.setdefault("position", {})
    position["x"] = float(position.get("x") or 0) + 24
    position["y"] = float(position.get("y") or 0) + 24
    position["z"] = int(position.get("z") or 0) + 1
    _write_json(_visual_path(report_dir, page_id, new_id), document)
    if isinstance(document.get("visualGroup"), dict):
        # Grupo duplicado leva os filhos junto, apontando para a cópia.
        data = inventory(report_dir)
        page = next((pg for pg in data["pages"] if pg["id"] == page_id), None)
        for obj in (page or {}).get("objects", []):
            if obj.get("parent_group") == object_id and obj.get("document"):
                child = copy.deepcopy(obj["document"])
                child_id = _new_id(report_dir, "studiobi")
                child["name"] = child_id
                child["parentGroupName"] = new_id
                _write_json(_visual_path(report_dir, page_id, child_id), child)
    return new_id


def delete_object(report_dir: Path, page_id: str, object_id: str) -> str:
    folder = _visual_path(report_dir, page_id, object_id).parent
    if not folder.is_dir():
        raise FileNotFoundError(f"Objeto não encontrado: {object_id}")
    # Filhos de grupo excluído voltam para a página, não somem junto.
    data = inventory(report_dir)
    page = next((p for p in data["pages"] if p["id"] == page_id), None)
    freed = 0
    if page:
        for obj in page["objects"]:
            if obj.get("parent_group") == object_id:
                edit_object(report_dir, page_id, obj["id"], {"parent_group": ""})
                freed += 1
    shutil.rmtree(folder)
    return f"Objeto {object_id} excluído" + (
        f"; {freed} filho(s) liberado(s) do grupo." if freed else "."
    )


def edit_page(report_dir: Path, page_id: str, changes: dict[str, Any]) -> str:
    folder = report_dir / "definition" / "pages" / _safe_name(page_id, "página")
    page_file = folder / "page.json"
    if not page_file.is_file():
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    document = _read_json(page_file)
    if changes.get("name"):
        document["displayName"] = changes["name"]
    for field in ("width", "height"):
        if changes.get(field):
            document[field] = int(changes[field])
    if changes.get("display_option"):
        document["displayOption"] = changes["display_option"]
    if "visibility" in changes:
        if changes["visibility"]:
            document["visibility"] = changes["visibility"]
        else:
            document.pop("visibility", None)
    if changes.get("background_color"):
        objects = document.setdefault("objects", {})
        _set_props(objects, "background", {
            "show": _literal("true"),
            "color": _literal_color(changes["background_color"]),
        })
    _write_json(page_file, document)

    if changes.get("order") is not None:
        order, active, meta = _page_order(report_dir)
        if page_id in order:
            order.remove(page_id)
            order.insert(max(0, min(int(changes["order"]), len(order))), page_id)
            meta = meta or {}
            meta.setdefault(
                "$schema",
                "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
            )
            meta["pageOrder"] = order
            if active:
                meta["activePageName"] = active
            _write_json(
                report_dir / "definition" / "pages" / "pages.json", meta
            )
    return f"Página {page_id} atualizada."


def create_bookmark(
    report_dir: Path, page_id: str, display_name: str
) -> str:
    """Bookmark novo capturando mostrar/esconder atual da página,
    com dados desligados para não resetar filtro do leitor."""
    data = inventory(report_dir)
    page = next((p for p in data["pages"] if p["id"] == page_id), None)
    if page is None:
        raise FileNotFoundError(f"Página não encontrada: {page_id}")
    bookmark_id = _new_id(report_dir, "bookmark")
    visual_containers = {}
    groups = {}
    for obj in page["objects"]:
        if not obj.get("document"):
            continue
        if obj["type"] == "visualGroup":
            groups[obj["id"]] = {"isHidden": bool(obj["is_hidden"])}
        else:
            state: dict[str, Any] = {}
            if obj["is_hidden"]:
                state["singleVisual"] = {"display": {"mode": "hidden"}}
            visual_containers[obj["id"]] = state
    document = {
        "$schema": (
            "https://developer.microsoft.com/json-schemas/fabric/item/report/"
            "definition/bookmark/2.1.0/schema.json"
        ),
        "name": bookmark_id,
        "displayName": display_name or "Novo bookmark",
        "options": {"suppressData": True},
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
        "annotations": [{"name": "studiobi:bookmark", "value": "v1"}],
    }
    folder = report_dir / "definition" / "bookmarks"
    folder.mkdir(parents=True, exist_ok=True)
    _write_json(folder / f"{bookmark_id}.bookmark.json", document)
    meta_file = folder / "bookmarks.json"
    meta = _read_json(meta_file) if meta_file.is_file() else {
        "$schema": (
            "https://developer.microsoft.com/json-schemas/fabric/item/report/"
            "definition/bookmarksMetadata/1.0.0/schema.json"
        ),
        "items": [],
    }
    meta.setdefault("items", []).append({"name": bookmark_id})
    _write_json(meta_file, meta)
    return bookmark_id


def edit_bookmark(
    report_dir: Path, bookmark_id: str, changes: dict[str, Any]
) -> str:
    folder = report_dir / "definition" / "bookmarks"
    path = folder / f"{_safe_name(bookmark_id, 'bookmark')}.bookmark.json"
    if not path.is_file():
        raise FileNotFoundError(f"Bookmark não encontrado: {bookmark_id}")
    document = _read_json(path)
    if changes.get("label"):
        document["displayName"] = changes["label"]
    options = document.setdefault("options", {})
    for key in ("suppressData", "suppressDisplay", "suppressActiveSection",
                "applyOnlyToTargetVisuals"):
        if key in changes:
            options[key] = bool(changes[key])
    _write_json(path, document)
    return f"Bookmark {bookmark_id} atualizado."


def delete_bookmark(report_dir: Path, bookmark_id: str) -> str:
    folder = report_dir / "definition" / "bookmarks"
    path = folder / f"{_safe_name(bookmark_id, 'bookmark')}.bookmark.json"
    if not path.is_file():
        raise FileNotFoundError(f"Bookmark não encontrado: {bookmark_id}")
    path.unlink()
    meta_file = folder / "bookmarks.json"
    if meta_file.is_file():
        meta = _read_json(meta_file)
        def prune(items: Any) -> list[Any]:
            kept = []
            for item in items or []:
                if isinstance(item, dict):
                    if item.get("name") == bookmark_id:
                        continue
                    if isinstance(item.get("children"), list):
                        item = {**item, "children": prune(item["children"])}
                kept.append(item)
            return kept
        meta["items"] = prune(meta.get("items"))
        _write_json(meta_file, meta)
    return f"Bookmark {bookmark_id} excluído."


def coverage(data: dict[str, Any]) -> dict[str, Any]:
    """Conta honesta: o que consta, o que é editável, o que é só leitura."""
    objects = [obj for page in data["pages"] for obj in page["objects"]]
    editable = [obj for obj in objects if obj.get("document")]
    return {
        "pages": data["counts"]["pages"],
        "objects_total": len(objects),
        "objects_editable": len(editable),
        "objects_diagnostic_only": len(objects) - len(editable),
        "types": sorted({obj["type"] for obj in objects}),
        "bookmarks": data["counts"]["bookmarks"],
        "resources": data["counts"]["resources"],
        "read_only": [
            "consulta/dado do visual (campo e medida são do modelo, não do layout)",
            "objeto sem visual.json ou ilegível (consta com diagnóstico)",
        ],
    }
