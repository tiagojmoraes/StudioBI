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
import uuid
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


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _literal(value: str) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": value}}}


def _literal_color(color: str) -> dict[str, Any]:
    if not _COLOR_RE.fullmatch(color):
        raise ValueError(f"Cor inválida (use #RRGGBB): {color}")
    return {"solid": {"color": _literal(f"'{color}'")}}


def _unliteral(value: Any) -> Any:
    """Desembrulha expr.Literal ('texto', 14D, true) para valor Python."""
    if isinstance(value, dict):
        expr = value.get("expr")
        if isinstance(expr, dict) and isinstance(expr.get("Literal"), dict):
            raw = expr["Literal"].get("Value")
            if isinstance(raw, str):
                if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
                    return raw[1:-1]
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
    order = [name for name in data.get("pageOrder") or [] if isinstance(name, str)]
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
            (entry or {}).get("type") in ("CustomTheme", "BaseTheme")
        ):
            try:
                document = _read_json(path)
            except (OSError, ValueError):
                document = None
            if document is not None and theme is None:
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
    if pure.parts[0] != "StaticResources" or len(pure.parts) < 3:
        raise ValueError(
            "Recurso fora de StaticResources/<pacote>/<arquivo>: "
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
        if isinstance(encoded, str) and encoded:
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
        parts = PurePosixPath(relative).parts
        package_name = str(resource.get("package") or parts[1])
        package_path = str(
            resource.get("package_path") or "/".join(parts[2:])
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
            obj_id = _safe_name(obj.get("id"), "objeto")
            doc = obj.get("document")
            if not isinstance(doc, dict):
                notes.append(
                    f"Objeto {obj_id} sem document: mantido só no inventário, "
                    "não gravado (era diagnóstico, ex.: pasta sem visual.json)."
                )
                keep.add(obj_id)
                continue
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
    if bookmarks or document.get("bookmarks_meta"):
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
        if not meta.get("items"):
            meta["items"] = [{"name": bm} for bm in sorted(keep_bm)]
        _write_json(bookmarks_dir / "bookmarks.json", meta)

    # Tema: grava o documento do tema no recurso registrado dele
    # (o arquivo já foi recriado do base64; isto aplica edição do
    # documento do tema feita no JSON).
    theme = document.get("theme")
    if isinstance(theme, dict) and isinstance(theme.get("document"), dict):
        if theme.get("path"):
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
    return (
        report_dir / "definition" / "pages" / _safe_name(page_id, "página")
        / "visuals" / _safe_name(object_id, "objeto") / "visual.json"
    )


def edit_object(
    report_dir: Path, page_id: str, object_id: str, changes: dict[str, Any]
) -> str:
    """Edita um objeto qualquer e grava no visual.json dele."""
    path = _visual_path(report_dir, page_id, object_id)
    if not path.is_file():
        raise FileNotFoundError(f"Objeto não encontrado: {object_id}")
    document = _read_json(path)
    visual = document.setdefault("visual", {}) if "visualGroup" not in document else None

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
        if changes.get("background"):
            _set_props(container, "background", {
                "show": _literal("true"),
                "color": _literal_color(changes["background"]),
            })
        if changes.get("border"):
            _set_props(container, "border", {
                "show": _literal("true"),
                "color": _literal_color(changes["border"]),
                "width": _literal(f"{float(changes.get('border_width', 2)):g}D"),
                "radius": _literal(f"{float(changes.get('radius', 12)):g}D"),
            })
        if changes.get("title") is not None or changes.get("title_color"):
            props: dict[str, Any] = {"show": _literal("true")}
            if changes.get("title") is not None:
                props["text"] = _literal(f"'{changes['title']}'")
            if changes.get("title_color"):
                props["fontColor"] = _literal_color(changes["title_color"])
            _set_props(container, "title", props)

        visual_type = visual.get("visualType")
        objects = visual.setdefault("objects", {})
        if changes.get("text") is not None:
            if visual_type == "textbox":
                _set_props(objects, "general", {
                    "paragraphs": [{
                        "textRuns": [{
                            "value": changes["text"],
                            "textStyle": {
                                "fontFamily": "Segoe UI",
                                "fontSize": f"{int(changes.get('font_size', 18))}pt",
                                "color": changes.get("text_color") or "#FFFFFF",
                            },
                        }],
                        "horizontalTextAlignment": "left",
                    }]
                })
            else:
                # Botão/forma/navegador: texto no card text.
                _set_props(objects, "text", {
                    "show": _literal("true"),
                    "text": _literal(f"'{changes['text']}'"),
                })
                if changes.get("text_color"):
                    _set_props(objects, "text", {
                        "fontColor": _literal_color(changes["text_color"]),
                    })
        if visual_type in ("basicShape", "shape") and changes.get("fill"):
            _set_props(objects, "fill", {
                "show": _literal("true"),
                "fillColor": _literal_color(changes["fill"]),
            })
            if changes.get("shape_type"):
                _set_props(objects, "general", {
                    "shapeType": _literal(f"'{changes['shape_type']}'"),
                })
        if changes.get("action_type"):
            action_type = changes["action_type"]
            props = {
                "show": _literal("true"),
                "type": _literal(f"'{action_type}'"),
            }
            target = changes.get("action_target") or ""
            if action_type == "Bookmark":
                props["bookmark"] = _literal(f"'{_safe_name(target, 'bookmark')}'")
            elif action_type == "PageNavigation":
                props["navigationSection"] = _literal(f"'{_safe_name(target, 'página')}'")
            elif action_type == "WebUrl":
                props["webUrl"] = _literal(f"'{target}'")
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
            "navigationSection": _literal(f"'{action}'"),
        }}]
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
    _set_props(objects, "general", {"shapeType": _literal(f"'{shape}'")})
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
                "text": _literal(f"'{icons[index]}'"),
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
                "show": _literal("true"), "text": _literal(f"'{label}'"),
                "fontColor": _literal_color(text_color),
            })
        elif kind == "actionButton":
            _set_props(objects, "shape", {"tileShape": _literal("'rectangle'")})
            _set_props(objects, "fill", {
                "show": _literal("true"), "fillColor": _literal_color(fill),
            })
            _set_props(objects, "text", {
                "show": _literal("true"), "text": _literal(f"'{label}'"),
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
            "color": _literal_color(changes["background_color"]),
            "transparency": _literal("0D"),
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
