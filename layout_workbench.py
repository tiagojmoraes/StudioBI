import base64
import html
import json
import mimetypes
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
        "muted": "#9AA3C7",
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

def _concept(
    label: str,
    tagline: str,
    principal: tuple[str, str],
    secundaria: tuple[str, str],
    impacto: tuple[str, str],
    *,
    surface: str,
    foreground: str,
    card_foreground: str,
    muted: str,
    card_muted: str,
    header: str,
    secondary: str,
    colors: list[str],
    title_color: str,
    border_color: str,
    title_font: str = "Segoe UI Semibold",
    number_font: str = "Segoe UI Bold",
    radius: int = 14,
    apoio: tuple[str, str] | None = None,
    note: str | None = None,
    accent_color: str | None = None,
    legend_color: str | None = None,
    on_principal: str | None = None,
    glass: bool = False,
    surface_transparency: int = 0,
    border_width: int = 2,
) -> dict[str, Any]:
    """Conceito pronto na regra 60/30/10.

    60% principal sustenta a página, 30% secundária respira nos
    cartões/menu e 10% impacto chama o olho no destaque. Quem clica
    não escolhe cor nenhuma: tema, fundo, cartão, barras, título e
    letra já vêm combinando; alterar depois é opcional.
    """
    return {
        "label": label,
        "tagline": tagline,
        "concept": True,
        "principal": {"name": principal[0], "color": principal[1], "pct": 60},
        "secundaria": {"name": secundaria[0], "color": secundaria[1], "pct": 30},
        "impacto": {"name": impacto[0], "color": impacto[1], "pct": 10},
        "apoio": (
            {"name": apoio[0], "color": apoio[1]} if apoio else None
        ),
        "note": note,
        # Normalmente o destaque é o impacto (10%). No JBT o azul
        # predomina nos 60% e também assina o destaque nos quadros
        # claros; o grafite dos 10% fica no texto e no detalhe.
        "accent": accent_color or impacto[1],
        "legend_color": legend_color,
        # Texto/chamada sobre o fundo principal (60%): no JBT o
        # fundo é azul, então a chamada vai clara para ler.
        "on_principal": on_principal,
        "colors": colors,
        "background": principal[1],
        "surface": surface,
        "foreground": foreground,
        "card_foreground": card_foreground,
        "muted": muted,
        "card_muted": card_muted,
        "header": header,
        "secondary": secondary,
        "title_color": title_color,
        "border_color": border_color,
        "title_font": title_font,
        "number_font": number_font,
        "radius": radius,
        # Vidro no Power BI é aproximação honesta: fundo branco
        # semitransparente + borda clara fina + canto bem redondo.
        # Desfoque de verdade (backdrop blur) o BI não faz.
        "glass": glass,
        "surface_transparency": surface_transparency,
        "border_width": border_width,
    }


CONCEPTS: dict[str, dict[str, Any]] = {
    # Padrão JBT (hoje JBT Marel), paleta pesquisada na internet:
    # azul vivo liderando, branco e grafite, cara corporativa limpa
    # e espaçosa. Não há hex oficial publicado pela empresa; os
    # tons são interpretação pública da marca. O amarelo da marca
    # antiga entra só como apoio pequeno, no fim da lista de cores.
    # Pedido do Tiago: azul a 60%, e o azul da empresa de verdade.
    # O fundo predominante é o azul vivo publicado da marca,
    # #145BFF, sem trocar por azul-marinho inventado. Os quadros
    # brancos por cima são os 30% para leitura, e o grafite (10)
    # fica no texto corrido e no detalhe. Os tons de apoio das
    # séries derivam do #145BFF, clareando o mesmo azul.
    "jbt": _concept(
        "JBT",
        "Azul vivo da empresa predominando, quadros brancos por "
        "cima e grafite só no texto. Tons da marca atual, sem hex "
        "oficial publicado.",
        ("Azul Vivo JBT", "#145BFF"),
        ("Branco", "#FFFFFF"),
        ("Grafite", "#333333"),
        apoio=("Amarelo da marca antiga", "#FFC400"),
        note="Tons da marca atual; sem hex oficial publicado.",
        accent_color="#145BFF",
        legend_color="#145BFF",
        on_principal="#FFFFFF",
        surface="#FFFFFF",
        foreground="#FFFFFF",
        card_foreground="#333333",
        muted="#DCE8FF",
        card_muted="#666666",
        header="#145BFF",
        secondary="#FFFFFF",
        colors=["#145BFF", "#6FA8FF", "#3871FF", "#A8C2FF",
                "#333333", "#7A8699", "#FFC400", "#C7CEDA"],
        title_color="#145BFF",
        border_color="#B9D2FF",
        radius=12,
        border_width=1,
    ),
    # Inspirado no dashboard do vídeo (V35): lavanda claríssima,
    # cartões de vidro, menu/painel azul-marinho, anéis coloridos.
    "v35_vidro": _concept(
        "V35 Vidro",
        "Lavanda claríssima, cartão de vidro e marinho com azul vivo. "
        "Peças prontas na aba Peças prontas.",
        ("Lavanda Claríssima", "#EEF0FA"),
        ("Branco Vidro", "#FFFFFF"),
        ("Azul Vivo", "#2F6BFF"),
        apoio=("Verde-Menta", "#19C39C"),
        surface="#FFFFFF",
        foreground="#14245A",
        card_foreground="#14245A",
        muted="#7C86AD",
        card_muted="#7C86AD",
        header="#101E4A",
        secondary="#16265C",
        colors=["#2F6BFF", "#19C39C", "#FFB13B", "#7C6CF0",
                "#38BDF8", "#16265C", "#F472B6", "#94A3C8"],
        title_color="#14245A",
        border_color="#D9DFF5",
        radius=24,
        glass=True,
        surface_transparency=28,
        border_width=1,
    ),
    "cyberpunk_neon": _concept(
        "Cyberpunk",
        "Neon no escuro, impacto ciano e rosa de apoio.",
        ("Fundo Noite", "#090B14"),
        ("Azul Profundo", "#151A2D"),
        ("Ciano Neon", "#00F0FF"),
        apoio=("Rosa Neon", "#FF2BD6"),
        surface="#151A2D",
        foreground="#F4F7FF",
        card_foreground="#F4F7FF",
        muted="#9AA3C7",
        card_muted="#9AA3C7",
        header="#090B14",
        secondary="#1C1033",
        colors=["#00F0FF", "#FF2BD6", "#A855F7", "#39FF14",
                "#FFE600", "#FF6B00", "#4D7CFE", "#00C2A8"],
        title_color="#00F0FF",
        border_color="#00F0FF",
        radius=12,
    ),
    "bitola": _concept(
        "Bitola",
        "Verde locomotiva sustenta, cinza fumaça respira, âmbar acende.",
        ("Verde Locomotiva", "#17241F"),
        ("Cinza Fumaça", "#D8D5CE"),
        ("Âmbar Lanterna", "#FFB13B"),
        surface="#D8D5CE",
        foreground="#EDEBE4",
        card_foreground="#17241F",
        muted="#A8B3A6",
        card_muted="#5C665C",
        header="#17241F",
        secondary="#22332B",
        colors=["#FFB13B", "#2E4A3A", "#7A9B76", "#C97B2D",
                "#8FA998", "#5C665C", "#E8C87A", "#3E5C4B"],
        title_color="#17241F",
        border_color="#FFB13B",
        title_font="Georgia",
        number_font="Segoe UI Bold",
    ),
    "mira": _concept(
        "Mira",
        "Branco alvo, verde oliva firme e magenta no ponto.",
        ("Branco Alvo", "#F3F2EE"),
        ("Verde Oliva", "#3A4426"),
        ("Magenta", "#D1246F"),
        surface="#FFFFFF",
        foreground="#2A2E22",
        card_foreground="#2A2E22",
        muted="#6B7160",
        card_muted="#6B7160",
        header="#3A4426",
        secondary="#3A4426",
        colors=["#D1246F", "#3A4426", "#7A8B57", "#E56AA0",
                "#A8B08A", "#55663A", "#8C1D4E", "#C9CDB8"],
        title_color="#3A4426",
        border_color="#C9CDB8",
        title_font="Georgia",
    ),
    "deslize": _concept(
        "Deslize",
        "Cinza calçada, chumbo firme e verde lima elétrico.",
        ("Cinza Calçada", "#E6E7E4"),
        ("Cinza Chumbo", "#3A3F45"),
        ("Verde Lima", "#B4E800"),
        surface="#FFFFFF",
        foreground="#262A2E",
        card_foreground="#262A2E",
        muted="#6E747A",
        card_muted="#6E747A",
        header="#3A3F45",
        secondary="#3A3F45",
        colors=["#7FB800", "#3A3F45", "#B4E800", "#7C858E",
                "#4E7A00", "#A9B0B7", "#2A2E33", "#D3E88A"],
        title_color="#262A2E",
        border_color="#B4E800",
    ),
    "vektor": _concept(
        "Vektor",
        "Azul comando, névoa de aço e âmbar latão.",
        ("Azul Comando", "#10243E"),
        ("Névoa de Aço", "#E2E7ED"),
        ("Âmbar Latão", "#E0A24A"),
        surface="#E2E7ED",
        foreground="#EEF2F7",
        card_foreground="#10243E",
        muted="#9FB0C4",
        card_muted="#5A6B80",
        header="#10243E",
        secondary="#1B3557",
        colors=["#E0A24A", "#1B4F7A", "#5B8DB8", "#C47F2E",
                "#8FA9C4", "#33526E", "#EBC287", "#6E7F92"],
        title_color="#10243E",
        border_color="#E0A24A",
    ),
    "norte": _concept(
        "Norte",
        "Café tostado, areia linho e ferrugem seca.",
        ("Café Tostado", "#2B211C"),
        ("Areia Linho", "#E7DACA"),
        ("Ferrugem Seca", "#B5563A"),
        surface="#E7DACA",
        foreground="#F3EAD9",
        card_foreground="#2B211C",
        muted="#B8A48E",
        card_muted="#7A6753",
        header="#2B211C",
        secondary="#3D2E26",
        colors=["#B5563A", "#6B4A33", "#C98A5E", "#8A5A44",
                "#D9B98F", "#7A6753", "#9C3F27", "#A68B6B"],
        title_color="#2B211C",
        border_color="#B5563A",
        title_font="Georgia",
    ),
    "ferro": _concept(
        "Ferro",
        "Grafite aço, cinza névoa e ocre forja.",
        ("Grafite Aço", "#252A2F"),
        ("Cinza Névoa", "#D8DBDF"),
        ("Ocre Forja", "#C8892F"),
        surface="#D8DBDF",
        foreground="#EFF1F3",
        card_foreground="#252A2F",
        muted="#A6ADB5",
        card_muted="#626A72",
        header="#252A2F",
        secondary="#333A41",
        colors=["#C8892F", "#3E4A54", "#7C8A94", "#A66A1F",
                "#98A4AC", "#565F68", "#E0B26A", "#6B7680"],
        title_color="#252A2F",
        border_color="#C8892F",
    ),
    "lucid_air": _concept(
        "Lucid Air",
        "Azul gelo e vidro fluido, impacto azul céu.",
        ("Azul Gelo", "#DCEAF7"),
        ("Névoa Branca", "#F4F9FF"),
        ("Azul Céu", "#3E8FE0"),
        apoio=("Lilás Suave", "#9B8CF2"),
        surface="#F4F9FF",
        foreground="#23405E",
        card_foreground="#23405E",
        muted="#6E8AA8",
        card_muted="#6E8AA8",
        header="#BFD9F2",
        secondary="#C9DEF5",
        colors=["#3E8FE0", "#9B8CF2", "#5FB8C9", "#7FB2E8",
                "#B7A6F5", "#4A7FB5", "#8FD0D9", "#6E9BD8"],
        title_color="#23405E",
        border_color="#A9CBEF",
        radius=20,
    ),
    "executivo": _concept(
        "Executivo",
        "Névoa clara, marinho sóbrio e dourado contido.",
        ("Névoa Clara", "#F2F3F5"),
        ("Marinho", "#1B2A44"),
        ("Dourado Contido", "#B48C3C"),
        surface="#FFFFFF",
        foreground="#1B2A44",
        card_foreground="#1B2A44",
        muted="#68738A",
        card_muted="#68738A",
        header="#1B2A44",
        secondary="#1B2A44",
        colors=["#B48C3C", "#1B2A44", "#4A648C", "#8A6D2F",
                "#7C8DA6", "#33465E", "#D3B978", "#5A6B80"],
        title_color="#1B2A44",
        border_color="#D8DCE3",
        title_font="Georgia",
    ),
    "clean": _concept(
        "Clean",
        "Branco leve, verde água claro e impacto verde água.",
        ("Branco", "#FAFBFC"),
        ("Verde Água Claro", "#E8F0EE"),
        ("Verde Água", "#00968C"),
        surface="#FFFFFF",
        foreground="#22333A",
        card_foreground="#22333A",
        muted="#6E8288",
        card_muted="#6E8288",
        header="#E8F0EE",
        secondary="#E8F0EE",
        colors=["#00968C", "#35B5A8", "#F2A93B", "#5B8DB8",
                "#7FC8BC", "#3E6E8E", "#A8D8D0", "#687F8C"],
        title_color="#22333A",
        border_color="#CFE3DE",
        radius=16,
    ),
}

# Conceitos primeiro na lista; paletas antigas continuam valendo
# (aplicar_design e projetos já salvos usam essas chaves).
PALETTES = {
    **CONCEPTS,
    **{key: value for key, value in PALETTES.items() if key not in CONCEPTS},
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
    # Quem manda é o tipo real do visual; nome de pasta é ID e
    # pode conter "card"/"slicer" por acaso.
    kind = visual_type.casefold()
    if "slicer" in kind:
        return "filter"
    if "card" in kind:
        return "card"
    if kind in ("textbox", "basicshape", "shape", "image", "actionbutton",
                "pagenavigator", "bookmarknavigator", "visualgroup"):
        return "component"
    if "table" in kind or "matrix" in kind or kind == "pivottable":
        return "table"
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


# dataColors do tema base do Power BI (CY24SU10), para projeto sem
# tema custom: é com estas cores que o BI pinta as séries e resolve
# referência de tema (ThemeDataColor) quando não há tema próprio.
DEFAULT_DATA_COLORS = [
    "#118DFF", "#12239E", "#E66C37", "#6B007B", "#E044A7",
    "#744EC2", "#D9B300", "#D64550", "#197278", "#1AAB40",
]

_THEME_CACHE: dict[str, tuple[tuple, dict[str, Any]]] = {}


def _theme_document(report_dir: Path | None) -> dict[str, Any]:
    """Tema custom ativo do projeto ({} se não houver).

    O carimbo inclui o arquivo do tema: aplicar conceito regrava o
    tema sem tocar no report.json, e a prévia tem que reler.
    """
    if report_dir is None:
        return {}
    report_file = report_dir / "definition" / "report.json"
    try:
        report = _read_json(report_file)
    except (OSError, ValueError):
        return {}
    custom = ((report.get("themeCollection") or {}).get("customTheme") or {})
    name = custom.get("name")
    if not isinstance(name, str) or not name:
        return {}
    theme_file = (
        report_dir / "StaticResources" / "RegisteredResources" / Path(name).name
    )
    try:
        stat = theme_file.stat()
        stamp = (report_file.stat().st_mtime, stat.st_mtime, stat.st_size)
    except OSError:
        return {}
    cached = _THEME_CACHE.get(str(report_dir))
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        theme = _read_json(theme_file)
    except (OSError, ValueError):
        theme = {}
    if not isinstance(theme, dict):
        theme = {}
    _THEME_CACHE[str(report_dir)] = (stamp, theme)
    return theme


def _theme_colors(report_dir: Path | None) -> list[str]:
    """dataColors que o BI usa neste projeto, para resolver cor de tema.

    Com tema custom, são as cores dele; sem, as do tema base do
    Power BI. Voltar lista vazia fazia a prévia cair na paleta da
    sessão e pintar o projeto recém-aberto com cor de outro.
    """
    if report_dir is None:
        return []
    theme = _theme_document(report_dir)
    colors = [
        c for c in theme.get("dataColors") or []
        if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c)
    ]
    return colors or list(DEFAULT_DATA_COLORS)


def _theme_style_value(
    theme: dict[str, Any], scope: str, card: str, prop: str
) -> Any:
    styles = ((theme.get("visualStyles") or {}).get(scope) or {}).get("*") or {}
    for entry in styles.get(card) or []:
        if isinstance(entry, dict) and prop in entry:
            return _format_value(entry[prop])
    return None


def project_palette(report_dir: Path) -> dict[str, Any]:
    """Paleta como está no arquivo: tema do projeto, não da sessão.

    Projeto recém-aberto tem que aparecer com as cores dele. Antes a
    prévia pintava tudo com a paleta escolhida na sessão (o padrão
    Cyberpunk ou o último conceito), então trocar de projeto trazia
    as cores do projeto anterior.
    """
    theme = _theme_document(report_dir)
    colors = _theme_colors(report_dir)
    text_classes = theme.get("textClasses") or {}

    def text_class(name: str, prop: str) -> Any:
        entry = text_classes.get(name)
        return entry.get(prop) if isinstance(entry, dict) else None

    surface = (
        _theme_style_value(theme, "*", "background", "color")
        or theme.get("background")
        or "#FFFFFF"
    )
    card_foreground = (
        theme.get("foreground")
        or theme.get("firstLevelElements")
        or text_class("label", "color")
        or "#252423"
    )
    muted = (
        theme.get("secondLevelElements")
        or theme.get("foregroundNeutralSecondary")
        or text_class("label", "color")
        or "#605E5C"
    )
    # Fundo da página: estilo "page" do tema; sem ele, branco (é o
    # padrão do BI). A cor/imagem gravada na página vence isto no
    # canvas, página a página.
    page_background = (
        _theme_style_value(theme, "page", "background", "color")
        or "#FFFFFF"
    )
    return {
        "label": "Como está no arquivo",
        "accent": theme.get("tableAccent") or colors[0],
        "colors": colors,
        "background": page_background,
        "surface": surface,
        "foreground": text_class("title", "color") or card_foreground,
        "card_foreground": card_foreground,
        "muted": muted,
        "card_muted": muted,
        "header": theme.get("secondaryBackground") or page_background,
        "secondary": theme.get("secondaryBackground") or surface,
        "title_color": (
            _theme_style_value(theme, "*", "title", "fontColor")
            or card_foreground
        ),
        "border_color": (
            _theme_style_value(theme, "*", "border", "color") or "#E1DFDD"
        ),
        "title_font": (
            _theme_style_value(theme, "*", "title", "fontFamily")
            or text_class("header", "fontFace")
            or "Segoe UI Semibold"
        ),
        "number_font": text_class("callout", "fontFace") or "Segoe UI Bold",
        "radius": _theme_style_value(theme, "*", "border", "radius") or 8,
    }


def _shade(hex_color: str, percent: float) -> str:
    """Percent do ThemeDataColor: positivo clareia, negativo escurece."""
    try:
        rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, IndexError):
        return hex_color
    if percent > 0:
        rgb = [round(c + (255 - c) * percent) for c in rgb]
    else:
        rgb = [round(c * (1 + percent)) for c in rgb]
    return "#" + "".join(f"{max(0, min(255, c)):02X}" for c in rgb)


def _format_value(value: Any, theme_colors: list[str] | None = None) -> Any:
    """Literal PBIR (expr.Literal / solid.color) ou valor puro -> Python.

    Referência de tema (ThemeDataColor) e expressão calculada não têm
    valor fixo para a prévia: voltam None e quem desenha usa a paleta.
    """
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
            return _format_value(solid["color"], theme_colors)
        theme_color = (value.get("expr") or {}).get("ThemeDataColor")
        if isinstance(theme_color, dict) and theme_colors:
            color_id = theme_color.get("ColorId")
            if isinstance(color_id, int) and 0 <= color_id < len(theme_colors):
                percent = theme_color.get("Percent") or 0
                return _shade(theme_colors[color_id], float(percent))
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return None


def _card_props(container: Any, card: str) -> list[dict[str, Any]]:
    if isinstance(container, dict):
        entries = container.get(card)
        if isinstance(entries, list):
            return [
                entry["properties"]
                for entry in entries
                if isinstance(entry, dict)
                and isinstance(entry.get("properties"), dict)
            ]
    return []


def _image_data_uri(
    document: dict[str, Any], report_dir: Path | None
) -> tuple[str, str] | None:
    """Imagem do objeto (recurso registrado) como data URI p/ o canvas.

    O objeto de imagem aponta para o arquivo em
    StaticResources/RegisteredResources via ResourcePackageItem.
    Sem arquivo (ou grande demais), volta None e o canvas mostra o
    bloco genérico, sem quebrar.
    """
    if report_dir is None:
        return None
    visual = document.get("visual") or {}
    objects = visual.get("objects") or {}
    general = _card_props(objects, "general")
    image_url = general[0].get("imageUrl") if general else None
    item_name = None
    if isinstance(image_url, dict):
        expr = image_url.get("expr")
        if isinstance(expr, dict):
            item = expr.get("ResourcePackageItem")
            if isinstance(item, dict):
                item_name = item.get("ItemName")
    if not isinstance(item_name, str) or not item_name:
        return None
    return _resource_data_uri(report_dir, item_name)


def _resource_data_uri(
    report_dir: Path, item_name: str
) -> tuple[str, str] | None:
    """Arquivo de RegisteredResources como data URI, com nome seguro."""
    safe_name = Path(item_name).name
    if safe_name != item_name or not safe_name:
        return None
    path = report_dir / "StaticResources" / "RegisteredResources" / safe_name
    try:
        if not path.is_file() or path.stat().st_size > 5 * 1024 * 1024:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    mime = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    if safe_name.casefold().endswith(".svg"):
        mime = "image/svg+xml"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}", safe_name


def _page_background(
    page: dict[str, Any], report_dir: Path
) -> dict[str, Any]:
    """Fundo gravado na página: cor, imagem e transparência.

    O fundo que o Studio grava é imagem (FundoExecutivo.svg) apontada
    em objects.background; ler só a cor fazia a página abrir sem o
    fundo dela e a prévia pintar com a paleta da sessão.
    """
    theme_colors = _theme_colors(report_dir)
    props = (_card_props(page.get("objects") or {}, "background") or [{}])[0]
    result: dict[str, Any] = {
        "color": _format_value(props.get("color"), theme_colors),
        "image": None,
        "image_name": None,
        "transparency": _format_value(props.get("transparency"), theme_colors),
    }
    image = props.get("image")
    item_name = None
    if isinstance(image, dict):
        inner = image.get("image") or {}
        url = inner.get("url") or {}
        item = (url.get("expr") or {}).get("ResourcePackageItem") or {}
        item_name = item.get("ItemName")
        if not item_name:
            item_name = _format_value(inner.get("name"), theme_colors)
    if isinstance(item_name, str) and item_name:
        loaded = _resource_data_uri(report_dir, item_name)
        if loaded is not None:
            result["image"], result["image_name"] = loaded
    return result


CARD_TYPES = {"cardVisual", "card", "multiRowCard", "kpi", "gauge"}


# Respiro do cartão de número, gravado explicitamente (tema +
# visual.json) para o BI não somar os padrões dele em camadas —
# desde nov/2025 o padding padrão do cartão novo é 12px e ele
# soma com o padding do contêiner e o cellPadding do layout.
# Conta do cartão de 220x88 do Tiago, de cima para baixo:
#   padding do contêiner 4 + título 10pt (linha de 16px)
#   + respiro 4 + padding do cartão 8 + linha do número
#   + padding do cartão 8 + padding do contêiner 4 = 44 + número
# Na largura: contêiner 12+12 + cartão 8+8 + barrinha 4 + vão 8
# = 52px que não são número. A prévia desenha com estes mesmos
# números (layout_canvas.py); mudar aqui exige mudar lá.
CARD_CONTAINER_PADDING = {"top": 4, "bottom": 4, "left": 12, "right": 12}
CARD_PADDING_UNIFORM = 8
CARD_ACCENT_WIDTH = 4
CARD_ACCENT_GAP = 8
CARD_TITLE_LINE = 16  # 10pt em Segoe, linha de 1.2
CARD_TITLE_GAP = 4


def _card_value_size(width: float, height: float) -> int:
    """Tamanho (pt) do número que CABE no cartão, sem truncar.

    O Power BI não encolhe o número sozinho. A conta usa o respiro
    gravado acima e mede a largura do valor mais comprido que a
    unidade automática produz ("890,00 Mil", 10 caracteres) em
    Segoe negrito (~0,52em por caractere). Cartão de 220x88:
    altura libera (88-44)/1,49 = 29pt, largura libera
    (220-52)/6,93 = 24pt — manda a largura, grava 24pt e
    "59,71 Mi" (8 caracteres) ocupa ~133 dos 168px úteis.
    """
    chrome_height = (
        CARD_CONTAINER_PADDING["top"] + CARD_TITLE_LINE + CARD_TITLE_GAP
        + 2 * CARD_PADDING_UNIFORM + CARD_CONTAINER_PADDING["bottom"]
    )
    chrome_width = (
        CARD_CONTAINER_PADDING["left"] + CARD_CONTAINER_PADDING["right"]
        + 2 * CARD_PADDING_UNIFORM + CARD_ACCENT_WIDTH + CARD_ACCENT_GAP
    )
    by_height = (height - chrome_height) / (1.333 * 1.12)
    by_width = (width - chrome_width) / (10 * 0.52 * 1.333)
    return max(12, min(32, int(min(by_height, by_width))))


def _format_from(
    container: Any,
    objects: Any,
    visual_type: str,
    theme_colors: list[str],
    document: dict[str, Any] | None = None,
    report_dir: Path | None = None,
) -> dict[str, Any]:
    """Extrai a formatação de um conjunto de cards (visual ou tema)."""
    fmt: dict[str, Any] = {}

    def take(key: str, props: dict[str, Any], *names: str) -> None:
        for name in names:
            value = _format_value(props.get(name), theme_colors)
            if value is not None and value != "":
                fmt[key] = value
                return

    def first(source: Any, card: str) -> dict[str, Any]:
        entries = _card_props(source, card)
        return entries[0] if entries else {}

    background = first(container, "background")
    take("background", background, "color")
    take("background_show", background, "show")
    take("background_transparency", background, "transparency")
    border = first(container, "border")
    take("border", border, "color")
    take("border_show", border, "show")
    take("border_width", border, "width")
    take("radius", border, "radius")
    title = first(container, "title")
    take("title_show", title, "show")
    take("title_color", title, "fontColor")
    take("title_size", title, "fontSize")
    take("title_font", title, "fontFamily")
    take("title_align", title, "alignment")

    legend = first(objects, "legend")
    take("legend_show", legend, "show")
    take("legend_position", legend, "position")
    take("legend_color", legend, "labelColor", "fontColor")
    take("legend_size", legend, "fontSize")
    take("legend_font", legend, "fontFamily")
    labels = first(objects, "labels")
    take("labels_show", labels, "show")
    take("labels_color", labels, "color", "fontColor")
    take("labels_size", labels, "fontSize")
    take("labels_font", labels, "fontFamily")
    take("labels_style", labels, "labelStyle")
    take("labels_position", labels, "labelPosition", "position")
    # Rosca: o tamanho do furo fica em slices.innerRadiusRatio
    # (percentual do raio de fora). Pizza não tem furo: quem manda
    # é o tipo do visual, não este valor.
    slices = first(objects, "slices")
    take("inner_radius_ratio", slices, "innerRadiusRatio", "innerRadius")
    for prefix, card in (("axis", "valueAxis"), ("cat_axis", "categoryAxis")):
        axis = first(objects, card)
        take(f"{prefix}_color", axis, "labelColor", "fontColor")
        take(f"{prefix}_size", axis, "fontSize")
        take(f"{prefix}_font", axis, "fontFamily")
        if prefix == "axis":
            take("grid_show", axis, "gridlineShow")
            take("grid_color", axis, "gridlineColor")

    series = [
        color
        for props in _card_props(objects, "dataPoint")
        for color in [_format_value(props.get("fill"), theme_colors)]
        if isinstance(color, str) and color
    ]
    if series:
        fmt["series_colors"] = series
    for props in _card_props(objects, "dataPoint"):
        take("slice_border_color", props, "borderColor")
        take("slice_border_size", props, "borderSize")
        take("slice_border_show", props, "borderShow")
        if "slice_border_color" in fmt:
            break

    # "value"/"label" existem no cartão e no filtro com sentidos
    # diferentes: quem decide é o tipo do visual.
    visual_type = visual_type.casefold()

    def merged(card: str) -> dict[str, Any]:
        # Cartão novo guarda duas entradas: a primeira liga/desliga
        # e a segunda (selector id "default") carrega fonte/cor.
        # Ler só a primeira fazia a prévia ignorar a fonte gravada.
        combined: dict[str, Any] = {}
        for props in _card_props(objects, card):
            combined.update(props)
        return combined

    value = merged("value")
    label = merged("label")
    if "card" in visual_type or visual_type in ("kpi", "gauge"):
        # Cartão antigo/multiRow/gauge: o número mora em "labels" e
        # o nome em "categoryLabels" (value/label são do cartão
        # novo e o BI ignora neles). KPI: número em "indicator".
        legacy_value = merged("labels") or merged("indicator")
        if legacy_value and not value:
            value = legacy_value
        legacy_label = merged("categoryLabels")
        if legacy_label and not label:
            label = legacy_label
        take("value_color", value, "fontColor", "color")
        take("value_size", value, "fontSize")
        take("value_font", value, "fontFamily")
        take("card_label_color", label, "fontColor", "color")
        take("card_label_size", label, "fontSize")
        take("card_label_font", label, "fontFamily")
        take("card_label_show", label, "show")
        accent = merged("accentBar")
        take("accent_show", accent, "show")
        take("accent_color", accent, "color")
        take("accent_position", accent, "position")
        take("accent_width", accent, "width")
    if "slicer" in visual_type:
        # listSlicer usa label/search, slicer antigo usa header/items.
        filter_label = first(objects, "header") or label
        take("filter_label_color", filter_label, "fontColor")
        take("filter_label_size", filter_label, "textSize", "fontSize")
        take("filter_label_font", filter_label, "fontFamily")
        filter_value = first(objects, "items") or value
        take("filter_value_color", filter_value, "fontColor")
        take("filter_value_size", filter_value, "textSize", "fontSize")
        take("filter_value_font", filter_value, "fontFamily")
        # Caixa suspensa é dropdownButton; search/selectionBox são
        # a busca e a caixa de seleção da lista. Pílula do item
        # selecionado vem de pills (listSlicer) ou items (antigo).
        box = (first(objects, "dropdownButton")
               or first(objects, "selectionBox")
               or first(objects, "search"))
        take("filter_box_background", box, "backgroundColor")
        take("filter_box_border", box, "borderColor")
        take("filter_box_radius", box, "cornerRadius")
        take("filter_arrow_color", box, "iconColor")
        pill = first(objects, "pills") or first(objects, "items")
        take("filter_pill_background", pill, "backgroundColor")
        take("filter_pill_color", pill, "fontColor")
        take("filter_pill_radius", pill, "cornerRadius")
        general = first(objects, "general")
        take("filter_mode", general, "mode", "slicerMode", "orientation")
    # Forma/texto/botão (kit de componentes): a prévia desenha o
    # objeto como ele é, não como bloco genérico da paleta.
    general = first(objects, "general")
    take("shape_type", general, "shapeType")
    paragraphs = general.get("paragraphs")
    if isinstance(paragraphs, list) and paragraphs:
        runs = []
        for paragraph in paragraphs:
            if not isinstance(paragraph, dict):
                continue
            fmt["text_align"] = paragraph.get("horizontalTextAlignment")
            for run in paragraph.get("textRuns", []):
                if not isinstance(run, dict):
                    continue
                style = run.get("textStyle") or {}
                size = style.get("fontSize")
                runs.append({
                    "value": run.get("value", ""),
                    "font": style.get("fontFamily"),
                    "size": float(str(size).removesuffix("pt"))
                    if isinstance(size, str) and size.endswith("pt") else None,
                    "color": style.get("color"),
                    "italic": bool(style.get("italic")),
                    "bold": bool(style.get("bold")),
                })
        if runs:
            fmt["text_runs"] = runs
    fill = first(objects, "fill")
    take("fill_show", fill, "show")
    take("shape_fill", fill, "fillColor")
    take("shape_transparency", fill, "transparency")
    line = first(objects, "line")
    take("line_show", line, "show")
    take("line_color", line, "lineColor")
    text_card = first(objects, "text")
    take("obj_text", text_card, "text")
    take("obj_text_color", text_card, "fontColor")
    take("obj_text_size", text_card, "fontSize")
    take("obj_text_font", text_card, "fontFamily")
    # Imagem de verdade no canvas: o desenho/foto do recurso
    # registrado, não um bloco escrito "Imagem".
    if visual_type == "image" and document is not None:
        image = _image_data_uri(document, report_dir)
        if image is not None:
            fmt["image_src"], fmt["image_name"] = image
    return fmt


# Peça desenhada não ganha fundo/borda/título de quadro do tema:
# ela já nasce pintada e o BI não põe caixa de gráfico nela.
# Imagem fica FORA desta lista de propósito: o BI aplica sim o
# fundo do tema ("*") nela, e era isso que virava caixa branca
# atrás do logo transparente enquanto a prévia mostrava limpo.
_NO_THEME_CONTAINER = {
    "textbox", "basicShape", "shape", "actionButton",
    "pageNavigator", "bookmarkNavigator", "visualGroup",
}


def _theme_format(
    theme: dict[str, Any], visual_type: str, theme_colors: list[str]
) -> dict[str, Any]:
    """Formatação padrão que o tema do projeto aplica neste tipo.

    Quadro sem formatação própria no visual.json não é quadro sem
    cor: o BI pinta com o visualStyles do tema (o "*" e o do tipo).
    Ignorar isto fazia a prévia cair na paleta da sessão.
    """
    styles = theme.get("visualStyles") or {}
    container: dict[str, list[dict[str, Any]]] = {}
    objects: dict[str, list[dict[str, Any]]] = {}
    container_cards = {"background", "border", "title", "subTitle", "visualHeader"}
    for scope in ("*", visual_type):
        cards = ((styles.get(scope) or {}).get("*") or {})
        if not isinstance(cards, dict):
            continue
        for card, entries in cards.items():
            if not isinstance(entries, list):
                continue
            if visual_type in _NO_THEME_CONTAINER and card in container_cards:
                continue
            target = container if card in container_cards else objects
            merged = target.setdefault(card, [])
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                entry = dict(entry)
                selector_id = entry.pop("$id", None)
                match = next(
                    (
                        item for item in merged
                        if (item.get("selector") or {}).get("id") == selector_id
                    ),
                    None,
                )
                if match is None:
                    match = {"properties": {}}
                    if selector_id is not None:
                        match["selector"] = {"id": selector_id}
                    merged.append(match)
                match["properties"].update(entry)
    return _format_from(container, objects, visual_type, theme_colors)


def _visual_format(
    document: dict[str, Any], report_dir: Path | None = None
) -> dict[str, Any]:
    """Formatação como o BI mostra: tema do projeto + visual.json.

    Lê fundo/borda/título de visualContainerObjects e legenda, rótulos,
    eixos, cor da série, valor do cartão e caixa do filtro de objects.
    O que o quadro não grava vem do tema gravado no projeto; o que o
    quadro grava vence o tema, como no Power BI.
    """
    visual = document.get("visual") or {}
    visual_type = str(visual.get("visualType") or "")
    theme_colors = _theme_colors(report_dir)
    fmt = _theme_format(_theme_document(report_dir), visual_type, theme_colors)
    fmt.update(_format_from(
        visual.get("visualContainerObjects") or {},
        visual.get("objects") or {},
        visual_type,
        theme_colors,
        document,
        report_dir,
    ))
    return fmt


def _load_pages(report_dir: Path) -> list[dict[str, Any]]:
    """Todas as páginas e TODOS os objetos, na ordem de pages.json.

    Grupo, filho de grupo, texto, forma, botão, navegador e tipo
    desconhecido entram na lista. Pasta sem visual.json ou ilegível
    entra como objeto de diagnóstico, nunca some silenciosamente.
    """
    pages_root = report_dir / "definition" / "pages"
    if not pages_root.is_dir():
        raise FileNotFoundError(f"Não encontrei as páginas PBIR em: {pages_root}")

    order: list[str] = []
    active_page = None
    pages_meta_file = pages_root / "pages.json"
    if pages_meta_file.is_file():
        try:
            meta = _read_json(pages_meta_file)
            order = [n for n in meta.get("pageOrder") or [] if isinstance(n, str)]
            active_page = meta.get("activePageName")
        except (OSError, ValueError):
            order = []
    folders = {path.name: path for path in pages_root.iterdir() if path.is_dir()}
    ordered = [name for name in order if name in folders]
    ordered += [name for name in sorted(folders) if name not in ordered]

    pages: list[dict[str, Any]] = []
    for folder_name in ordered:
        page_folder = folders[folder_name]
        page_file = page_folder / "page.json"
        page: dict[str, Any] = {}
        diagnostics: list[str] = []
        if page_file.is_file():
            try:
                page = _read_json(page_file)
            except (OSError, ValueError) as error:
                diagnostics.append(f"page.json ilegível: {error}")
        else:
            diagnostics.append("Pasta de página sem page.json.")
        try:
            width = int(page.get("width", CANVAS_WIDTH))
            height = int(page.get("height", CANVAS_HEIGHT))
        except (TypeError, ValueError):
            width, height = CANVAS_WIDTH, CANVAS_HEIGHT
            diagnostics.append("Dimensões inválidas; usando padrão do canvas.")
        if width <= 0 or height <= 0:
            width, height = CANVAS_WIDTH, CANVAS_HEIGHT

        visuals: list[dict[str, Any]] = []
        visuals_dir = page_folder / "visuals"
        visual_folders = (
            sorted(path for path in visuals_dir.iterdir() if path.is_dir())
            if visuals_dir.is_dir() else []
        )
        for visual_folder in visual_folders:
            visual_file = visual_folder / "visual.json"
            if not visual_file.is_file():
                visuals.append({
                    "path": visual_file,
                    "folder": visual_folder.name,
                    "type": "semVisualJson",
                    "label": visual_folder.name,
                    "kind": "component",
                    "position": {"x": 0, "y": 0, "width": 120, "height": 60},
                    "parent_group": None,
                    "is_hidden": False,
                    "diagnostic": "Pasta de visual sem visual.json.",
                    "document": None,
                })
                continue
            try:
                document = _read_json(visual_file)
            except (OSError, ValueError) as error:
                visuals.append({
                    "path": visual_file,
                    "folder": visual_folder.name,
                    "type": "visualJsonIlegivel",
                    "label": visual_folder.name,
                    "kind": "component",
                    "position": {"x": 0, "y": 0, "width": 120, "height": 60},
                    "parent_group": None,
                    "is_hidden": False,
                    "diagnostic": f"visual.json ilegível: {error}",
                    "document": None,
                })
                continue
            visual_object = document.get("visual") or {}
            group = document.get("visualGroup")
            if isinstance(group, dict):
                visual_type = "visualGroup"
                label = str(group.get("displayName") or visual_folder.name)
            else:
                visual_type = str(visual_object.get("visualType") or "semTipo")
                label = _visual_label(visual_object, visual_type)
                # Texto/botão: o rótulo é o texto visível.
                try:
                    from objects_workbench import visual_text
                    text = visual_text(document)
                    if text:
                        label = text
                except Exception:
                    pass
            raw_position = document.get("position") or {}
            position = {}
            for field, default in (("x", 0), ("y", 0), ("width", 120), ("height", 60)):
                value = raw_position.get(field, default)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    value = default
                position[field] = value
            # Posição é a do arquivo, sem cortar: objeto fora da
            # página (menu recolhido), maior que a página (fundo) e
            # filho de grupo (posição relativa) são legítimos no
            # Power BI. Cortar aqui fazia salvar gravar cortado.
            position["width"] = max(1, position["width"])
            position["height"] = max(1, position["height"])
            for field in ("z", "tabOrder"):
                if isinstance(raw_position.get(field), (int, float)):
                    position[field] = raw_position[field]
            visuals.append({
                "path": visual_file,
                "folder": visual_folder.name,
                "type": visual_type,
                "label": label,
                "kind": _visual_kind(visual_folder.name, visual_type),
                "position": position,
                "parent_group": document.get("parentGroupName"),
                "is_hidden": bool(document.get("isHidden")),
                "diagnostic": None,
                "format": _visual_format(document, report_dir),
                "document": document,
            })

        background_detail = _page_background(page, report_dir)
        pages.append({
            "path": page_file,
            "folder": page_folder,
            "name": str(page.get("displayName", page_folder.name)),
            "width": width,
            "height": height,
            "display_option": page.get("displayOption"),
            "visibility": page.get("visibility"),
            "background": background_detail["color"],
            "background_detail": background_detail,
            "active": folder_name == active_page,
            "diagnostics": diagnostics,
            "visuals": visuals,
        })
    if not pages:
        raise FileNotFoundError(f"Não encontrei páginas em: {pages_root}")
    return pages


def project_summary(report_dir: Path) -> list[dict[str, Any]]:
    pages = _load_pages(report_dir)
    palette = project_palette(report_dir)
    return [
        {
            "name": page["name"],
            "id": page["folder"].name,
            "visual_count": len(page["visuals"]),
            "visual_types": sorted(
                {visual["type"] for visual in page["visuals"] if visual["type"]}
            ),
            "display_option": page.get("display_option"),
            "visibility": page.get("visibility"),
            "background": page.get("background"),
            "background_detail": page.get("background_detail") or {},
            "palette": palette,
            "active": page.get("active", False),
            "diagnostics": page.get("diagnostics", []),
            "visuals": [
                {
                    "id": visual["folder"],
                    "label": visual["label"],
                    "category": visual["kind"],
                    "type": visual["type"],
                    "parent_group": visual.get("parent_group"),
                    "is_hidden": visual.get("is_hidden", False),
                    "diagnostic": visual.get("diagnostic"),
                    "position": {
                        key: visual["position"].get(key)
                        for key in ("x", "y", "width", "height", "z", "tabOrder")
                    },
                    "format": visual.get("format") or {},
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
    # Filho de grupo tem posição relativa ao grupo e objeto
    # escondido costuma ser menu/janela: organizar não mexe neles,
    # senão desmonta o grupo e traz o escondido para a página.
    visuals = [
        item for item in page["visuals"]
        if not item.get("parent_group") and not item.get("is_hidden")
        and item.get("document") is not None
    ]
    def _reading_order(items):
        return sorted(items, key=lambda v: (
            v["position"].get("y", 0), v["position"].get("x", 0),
            v["position"].get("tabOrder") or 0,
        ))
    filters = _reading_order([i for i in visuals if i["kind"] == "filter"])
    cards = _reading_order([i for i in visuals if i["kind"] == "card"])
    charts = _reading_order([i for i in visuals if i["kind"] == "chart"])
    positions: dict[Path, dict[str, int]] = {}

    # O fundo (pattern) não entra na conta do lugar: posição é só da
    # arrumação, margem e espaçamento. Trocar o fundo não pode mover
    # quadro nenhum, nem mudar o resultado de organizar depois.
    header_height = min(116, round(height * 0.19))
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
        filter_y = round(height * 0.08)
        filter_height = 42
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

    for position in positions.values():
        if (
            position["x"] < 0 or position["y"] < 0
            or position["x"] + position["width"] > width + 1
            or position["y"] + position["height"] > height + 1
        ):
            raise ValueError(
                "Não cabe tudo organizado nesta página com essa margem "
                "e esse espaço. Diminua a margem/espaço ou arrume na mão."
            )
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
                key: visual["position"].get(key, 0)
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
        position["x"] = round(position["x"])
        position["y"] = round(position["y"])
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
            # Fora da página e maior que a página são legítimos
            # (menu recolhido, fundo, filho de grupo): só tamanho
            # precisa ser positivo.
            if values["width"] <= 0 or values["height"] <= 0:
                raise ValueError(
                    f"O visual {visual_id} precisa de largura e altura positivas."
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
        temporary = visual_path.with_suffix(".json.tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(visual_path)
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
    elif palette.get("glass"):
        background_parts = (
            '<defs><linearGradient id="vidro" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{palette["background"]}"/>'
            '<stop offset="0.55" stop-color="#F7F8FE"/>'
            f'<stop offset="1" stop-color="{palette["background"]}"/>'
            '</linearGradient></defs>'
            f'<rect width="{width}" height="{height}" fill="url(#vidro)"/>'
            f'<circle cx="{width * 0.82:.0f}" cy="{height * 0.08:.0f}" '
            f'r="{height * 0.42:.0f}" fill="{palette["accent"]}" fill-opacity="0.10"/>'
            f'<circle cx="{width * 0.08:.0f}" cy="{height * 0.92:.0f}" '
            f'r="{height * 0.38:.0f}" fill="{palette["colors"][1]}" fill-opacity="0.10"/>'
            f'<circle cx="{width * 0.45:.0f}" cy="{height * 0.55:.0f}" '
            f'r="{height * 0.30:.0f}" fill="{palette["colors"][3]}" fill-opacity="0.07"/>'
            f'<text id="report-title" x="24" y="36" fill="{palette["foreground"]}" '
            'font-family="Segoe UI,Arial,sans-serif" font-size="18" '
            f'font-weight="700">{{html.escape(title)}}</text>'
        ).replace("{html.escape(title)}", html.escape(title))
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
        label = {
            "filter": "Filtro", "card": "Indicador", "chart": "Gráfico",
            "table": "Tabela", "component": "Peça",
        }.get(visual["kind"], "Quadro")
        # Fundo muda só o fundo: filtro não ganha cor nova por causa
        # do desenho de fundo escolhido.
        fill = palette["surface"]
        text_color = palette.get("card_foreground", palette["foreground"])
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


def _solid(color: str) -> dict[str, Any]:
    return {"solid": {"color": color}}


def _literal(value: str) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": value}}}


def _literal_color(color: str) -> dict[str, Any]:
    return {"solid": {"color": _literal(f"'{color}'")}}


# Fonte do jeito que o Power BI grava: pilha completa com reserva
# sem serifa. Só "Segoe UI Bold" (nome curto) o Desktop não casa com
# a fonte e cai na serifada padrão — era o número serifado do cartão.
FONT_STACKS = {
    "Segoe UI": "'Segoe UI', wf_segoe-ui_normal, helvetica, arial, sans-serif",
    "Segoe UI Bold": "'Segoe UI', wf_segoe-ui_normal, helvetica, arial, sans-serif",
    "Segoe UI Semibold": (
        "'Segoe UI Semibold', wf_segoe-ui_semibold, helvetica, arial, sans-serif"
    ),
    "Segoe UI Light": "'Segoe UI Light', wf_segoe-ui_light, helvetica, arial, sans-serif",
}


def _font_stack(name: str) -> str:
    if "," in name:  # já é a pilha completa
        return name
    return FONT_STACKS.get(name, f"'{name}', helvetica, arial, sans-serif")


def _literal_font(name: str) -> dict[str, Any]:
    stack = _font_stack(name)
    return _literal("'" + stack.replace("'", "''") + "'")


def _on_color(color: str) -> str:
    """Texto legível sobre a cor de impacto (claro ou escuro)."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#14181F" if lum > 0.45 else "#FFFFFF"


def _element_styles(palette: dict[str, Any], accent_color: str) -> dict[str, Any]:
    """Formatação de TODOS os elementos, por tipo de visual.

    Nomes de card/propriedade conferidos no esquema oficial
    reportThemeSchema-2.159.json (microsoft/powerbi-desktop-samples):
    listSlicer usa label/value/search/pills/selectionBox (não
    header/items, que são do slicer antigo); cardVisual usa
    value/label/accentBar/divider/cardCalloutArea; gráficos usam
    labels/legend/categoryAxis/valueAxis/dataPoint. Aplicar o
    conceito tem que mudar a cara inteira (~90%), não só o fundo.
    """
    fg = palette.get("card_foreground", palette["foreground"])
    muted = palette.get("card_muted", palette["muted"])
    surface = palette["surface"]
    principal = palette["background"]
    title_color = palette.get("title_color", accent_color)
    legend_color = palette.get("legend_color") or fg
    border_color = palette.get("border_color", accent_color)
    title_font = palette.get("title_font", "Segoe UI Semibold")
    number_font = palette.get("number_font", "Segoe UI Bold")
    radius = int(palette.get("radius", 12))
    transparency = int(palette.get("surface_transparency", 0))
    on_accent = _on_color(accent_color)
    container = {
        "background": [{"show": True, "color": _solid(surface),
                        "transparency": transparency}],
        "border": [
            {"show": True, "color": _solid(border_color),
             "width": int(palette.get("border_width", 2)), "radius": radius}
        ],
        "title": [
            {
                "show": True,
                "fontColor": _solid(title_color),
                "fontSize": 13,
                "fontFamily": title_font,
            }
        ],
        "subTitle": [
            {
                "show": True,
                "fontColor": _solid(muted),
                "fontSize": 10,
                "fontFamily": "Segoe UI",
            }
        ],
        "visualHeader": [{"show": False}],
    }
    axis = lambda grid: [
        {
            "show": True,
            "labelColor": _solid(muted),
            "titleColor": _solid(fg),
            "titleFontFamily": "Segoe UI Semibold",
            "titleFontSize": 10,
            "showAxisTitle": False,
            "gridlineShow": grid,
            "gridlineColor": _solid(muted),
            "gridlineTransparency": 65,
            "gridlineThickness": 1,
            "fontSize": 10,
            "fontFamily": "Segoe UI",
        }
    ]
    chart = {
        **container,
        "labels": [
            {
                "show": True,
                "color": _solid(fg),
                "fontSize": 10,
                "fontFamily": "Segoe UI Semibold",
            }
        ],
        "legend": [
            {
                "show": True,
                "position": "Bottom",
                "labelColor": _solid(legend_color),
                "fontSize": 10,
                "fontFamily": "Segoe UI",
                "showTitle": False,
            }
        ],
        "categoryAxis": axis(False),
        "valueAxis": axis(True),
        # Sem fill aqui: a cor da série vem dos dataColors (1ª =
        # impacto). Fill no tema pintaria todas as séries iguais.
        "dataPoint": [
            {
                "borderShow": True,
                "borderColor": _solid(surface),
                "borderSize": 1,
            }
        ],
    }
    slicer = {
        **container,
        "label": [
            {
                "show": True,
                "fontColor": _solid(title_color),
                "fontSize": 10,
                "fontFamily": "Segoe UI Semibold",
                "bold": True,
            }
        ],
        # Opções da lista aberta: cada opção é um botão com
        # estado (normal/selecionada/passar o mouse) e quem manda
        # nela é value/background/outline COM $id do estado.
        # Entrada única sem $id o BI não aplica nas opções: a
        # lista abria serifada, enorme e truncada mesmo com a
        # fonte certa gravada. 11pt cabe nome inteiro na largura
        # real do filtro (239px: "Planta Araraquara" ~120px).
        "value": [
            {
                "$id": state,
                "show": True,
                "fontColor": _solid(
                    on_accent if state == "selection:selected" else fg
                ),
                "fontSize": 11,
                "fontFamily": (
                    "Segoe UI Semibold"
                    if state == "selection:selected" else "Segoe UI"
                ),
                "bold": state == "selection:selected",
                "textWrap": False,
            }
            for state in (
                "default", "selection:unselected",
                "selection:selected", "interaction:hover",
            )
        ],
        # Fundo de cada opção (mesmo card do fundo do quadro no
        # tema: a entrada sem $id é o quadro, as com $id são as
        # opções). Selecionada na cor de impacto, igual à pílula.
        "background": [
            *container["background"],
            *[
                {
                    "$id": state,
                    "show": True,
                    "color": _solid(
                        accent_color
                        if state == "selection:selected"
                        else border_color
                        if state == "interaction:hover"
                        else surface
                    ),
                    "transparency": 0,
                }
                for state in (
                    "default", "selection:unselected",
                    "selection:selected", "interaction:hover",
                )
            ],
        ],
        "search": [
            {
                "backgroundShow": True,
                "backgroundColor": _solid(surface),
                "fontColor": _solid(fg),
                "fontSize": 11,
                "fontFamily": "Segoe UI",
                "borderShow": True,
                "borderColor": _solid(border_color),
                "cornerRadius": radius,
                "accentBarShow": True,
                "accentBarColor": _solid(accent_color),
                "iconColor": _solid(muted),
            }
        ],
        # Item selecionado = pílula na cor de impacto (10%).
        "pills": [
            {
                "backgroundShow": True,
                "backgroundColor": _solid(accent_color),
                "fontColor": _solid(on_accent),
                "fontSize": 11,
                "fontFamily": "Segoe UI Semibold",
                "bold": True,
                "borderShow": True,
                "borderColor": _solid(accent_color),
                "cornerRadius": 999,
            }
        ],
        "selectionBox": [
            {
                "backgroundShow": True,
                "backgroundColor": _solid(surface),
                "fontColor": _solid(fg),
                "fontSize": 11,
                "fontFamily": "Segoe UI",
                "borderShow": True,
                "borderColor": _solid(border_color),
                "borderWidth": 1,
                "cornerRadius": radius,
                "accentBarShow": True,
                "accentBarColor": _solid(accent_color),
            }
        ],
        # dropdownButton não tem borderShow/borderColor no
        # esquema; gravar seria propriedade recusada.
        "dropdownButton": [
            {
                "backgroundShow": True,
                "backgroundColor": _solid(surface),
                "cornerRadius": radius,
                "iconColor": _solid(accent_color),
            }
        ],
        # Caixa da lista aberta: fundo, borda e respiro interno.
        # Sem respiro as opções encostam na borda da caixa.
        "dropdownMenu": [
            {
                "backgroundShow": True,
                "backgroundColor": _solid(surface),
                "backgroundTransparency": 0,
                "borderShow": True,
                "borderColor": _solid(border_color),
                "borderTransparency": 0,
                "borderWidth": 1,
                "cornerRadius": radius,
                "paddingUniform": 6,
            }
        ],
        "accentBar": [
            {
                "show": True,
                "color": _solid(accent_color),
                "position": "Top",
                "width": 4,
            }
        ],
        # Contorno de cada opção, por estado: sem isto a lista
        # abria com caixa preta grossa em volta de cada nome.
        "outline": [
            {
                "$id": state,
                "show": True,
                "lineColor": _solid(
                    accent_color
                    if state in ("selection:selected", "interaction:hover")
                    else border_color
                ),
                "weight": 1,
                "transparency": 0,
            }
            for state in (
                "default", "selection:unselected",
                "selection:selected", "interaction:hover",
            )
        ],
    }
    # Cartão: UM rótulo só (o título do quadro, 10pt) e o número
    # embaixo, como a prévia desenha. Antes empilhava título 13pt +
    # barrinha no topo + rótulo + divisor + valor 32pt fixo: num
    # cartão baixo o BI cortava o rótulo e truncava o número, e a
    # prévia (que encolhia) prometia outra coisa. Barrinha vai na
    # esquerda, sem empurrar o conteúdo para baixo; divisor sai.
    # O tamanho do número gravado em cada quadro é calculado pelo
    # tamanho dele em _apply_element_objects; aqui vai o teto.
    card_title = [
        {
            "show": True,
            "fontColor": _solid(muted),
            "fontSize": 10,
            "fontFamily": "Segoe UI Semibold",
            "alignment": "left",
            "titleWrap": False,
        }
    ]
    # Cartão NOVO (cardVisual): value/label/accentBar/outline têm
    # duas entradas — a primeira liga/desliga, a segunda
    # ($id "default") carrega fonte/cor. Uma entrada só fazia o BI
    # ignorar a fonte e manter a antiga (serifada, enorme).
    card = {
        **container,
        "title": card_title,
        # Respiro explícito: sem isto o BI soma padding do
        # contêiner + padding padrão do cartão (12px) + cellPadding
        # e o número perde largura até truncar, mesmo com a fonte
        # certa. "*" é o card do paddingUniform no tema oficial.
        "*": [
            {"$id": "default", "paddingUniform": CARD_PADDING_UNIFORM},
        ],
        "layout": [
            {"cellPadding": 0},
        ],
        # FORMA numa camada só: quem desenha a caixa é o contêiner
        # (fundo, borda e canto gravados no quadro, igual à prévia).
        # O tile interno do cartão novo tem forma/preenchimento/
        # contorno/sombra próprios — sem desligar, o BI desenha uma
        # segunda caixa dentro da primeira, com canto e borda
        # diferentes dos da prévia. Aqui o tile fica transparente,
        # sem contorno e sem sombra, com o mesmo canto do quadro.
        "shapeCustomRectangle": [
            {
                "$id": "default",
                "tileShape": "rectangleRounded",
                "rectangleRoundedCurve": radius,
            },
        ],
        "fillCustom": [
            {"show": False},
            {
                "$id": "default",
                "show": False,
                "fillColor": _solid(surface),
                "transparency": 100,
            },
        ],
        "shadowCustom": [
            {"show": False},
            {"$id": "default", "show": False},
        ],
        "value": [
            {"show": True},
            {
                "$id": "default",
                "show": True,
                "fontSize": 28,
                "fontFamily": number_font,
                "fontColor": _solid(fg),
                "bold": True,
                "horizontalAlignment": "left",
                "textWrap": False,
                "labelDisplayUnits": 0,
                "labelPrecision": 2,
            },
        ],
        "label": [
            {"show": True},
            {
                "$id": "default",
                "show": True,
                "fontSize": 10,
                "fontFamily": "Segoe UI Semibold",
                "fontColor": _solid(muted),
                "position": "aboveValue",
                "textWrap": False,
            },
        ],
        "accentBar": [
            {"show": True},
            {
                "$id": "default",
                "show": True,
                "color": _solid(accent_color),
                "position": "Left",
                "width": 4,
            },
        ],
        "divider": [
            {"show": False},
            {
                "$id": "default",
                "show": False,
                "color": _solid(accent_color),
                "width": 1,
            },
        ],
        # Contorno do tile desligado: a borda da forma é a do
        # contêiner, uma só, como a prévia desenha.
        "outline": [
            {"show": False},
            {
                "$id": "default",
                "show": False,
                "lineColor": _solid(border_color),
                "weight": 1,
            },
        ],
    }
    # Cartão ANTIGO e multiRow: o número mora em "labels" e o nome
    # em "categoryLabels". Gravar value/label neles era escrever
    # onde o BI não lê — o cartão ficava como estava.
    legacy_labels = [
        {
            "color": _solid(fg),
            "fontSize": 28,
            "fontFamily": number_font,
            "bold": True,
            "labelDisplayUnits": 0,
            "labelPrecision": 2,
        }
    ]
    legacy_category = [
        {
            "show": True,
            "color": _solid(muted),
            "fontSize": 10,
            "fontFamily": "Segoe UI Semibold",
        }
    ]
    card_legacy = {
        **container,
        "title": card_title,
        "labels": legacy_labels,
        "categoryLabels": legacy_category,
    }
    multi_row = {
        **card_legacy,
        "cardTitle": [
            {
                "color": _solid(muted),
                "fontSize": 10,
                "fontFamily": "Segoe UI Semibold",
            }
        ],
        "card": [
            {
                "outlineColor": _solid(border_color),
                "outlineWeight": 1,
                "barShow": True,
                "barColor": _solid(accent_color),
                "barWeight": 4,
                "cardPadding": 12,
                "cardBackground": _solid(surface),
            }
        ],
    }
    kpi = {
        **container,
        "title": card_title,
        "indicator": [
            {
                "fontSize": 28,
                "fontFamily": number_font,
                "fontColor": _solid(fg),
            }
        ],
        "categoryLabels": legacy_category,
    }
    gauge = {
        **container,
        "title": card_title,
        "labels": legacy_labels,
        "categoryLabels": legacy_category,
    }
    pie = {
        **container,
        "labels": [
            {
                "show": True,
                "color": _solid(fg),
                "fontSize": 10,
                "fontFamily": "Segoe UI Semibold",
                "labelStyle": "Data value, percent of total",
            }
        ],
        "legend": [
            {
                "show": True,
                "position": "Right",
                "labelColor": _solid(legend_color),
                "fontSize": 10,
                "fontFamily": "Segoe UI",
                "showTitle": False,
            }
        ],
        # Fatias vêm dos dataColors; aqui só o respiro entre elas.
        "dataPoint": [
            {
                "borderShow": True,
                "borderColor": _solid(surface),
                "borderSize": 2,
            }
        ],
    }
    styles = {
        "*": {
            "*": {
                **container,
                "labels": chart["labels"],
                "legend": chart["legend"],
                "categoryAxis": chart["categoryAxis"],
                "valueAxis": chart["valueAxis"],
            }
        },
        "page": {
            "*": {
                "background": [
                    {"color": _solid(principal), "transparency": 0}
                ],
                "outspace": [{"color": _solid(principal), "transparency": 0}],
                "outspacePane": [
                    {
                        "backgroundColor": _solid(principal),
                        "foregroundColor": _solid(palette["foreground"]),
                        "border": True,
                        "borderColor": _solid(border_color),
                        "checkboxAndApplyColor": _solid(accent_color),
                        "inputBoxColor": _solid(surface),
                        "fontFamily": "Segoe UI",
                        "titleSize": 13,
                        "headerSize": 11,
                        "searchTextSize": 11,
                        "transparency": 0,
                    }
                ],
                "filterCard": [
                    {
                        "backgroundColor": _solid(surface),
                        "foregroundColor": _solid(fg),
                        "border": True,
                        "borderColor": _solid(border_color),
                        "inputBoxColor": _solid(surface),
                        "fontFamily": "Segoe UI",
                        "textSize": 11,
                        "transparency": 0,
                    }
                ],
            }
        },
        # Imagem/SVG transparente: sem este estilo o "*" acima
        # pinta fundo branco atrás de logo/desenho transparente.
        # border não tem transparency no esquema do tema
        # (só show/color/width/radius); fundo tem.
        "image": {"*": {
            "background": [{"show": False, "transparency": 100}],
            "border": [{"show": False}],
            "title": [{"show": False}],
            "visualHeader": [{"show": False}],
        }},
        "listSlicer": {"*": slicer},
        # Slicer antigo usa header/items (esquema visual-slicer).
        "slicer": {
            "*": {
                **container,
                "header": [
                    {
                        "show": True,
                        "background": _solid(surface),
                        "fontColor": _solid(title_color),
                        "textSize": 11,
                        "fontFamily": "Segoe UI Semibold",
                        "bold": True,
                    }
                ],
                "items": [
                    {
                        "background": _solid(surface),
                        "fontColor": _solid(fg),
                        "textSize": 11,
                        "fontFamily": "Segoe UI",
                        "padding": 6,
                    }
                ],
                "general": [
                    {
                        "outlineColor": _solid(border_color),
                        "outlineWeight": 1,
                    }
                ],
            }
        },
        "cardVisual": {"*": card},
        "pieChart": {"*": pie},
        "donutChart": {"*": pie},
        "clusteredBarChart": {
            "*": {**chart, "layout": [{"clusteredGapSize": 60}]}
        },
        "clusteredColumnChart": {
            "*": {**chart, "layout": [{"clusteredGapSize": 60}]}
        },
        "barChart": {"*": chart},
        "columnChart": {"*": chart},
        "lineChart": {"*": chart},
        "areaChart": {"*": chart},
        "scatterChart": {"*": chart},
        "stackedBarChart": {"*": chart},
        "stackedColumnChart": {"*": chart},
        "hundredPercentStackedBarChart": {"*": chart},
        "hundredPercentStackedColumnChart": {"*": chart},
        "lineStackedColumnComboChart": {"*": chart},
        "lineClusteredColumnComboChart": {"*": chart},
        "waterfallChart": {"*": chart},
        "funnel": {"*": chart},
        "treemap": {"*": chart},
        "ribbonChart": {"*": chart},
        "map": {"*": chart},
        "filledMap": {"*": chart},
        "card": {"*": card_legacy},
        "multiRowCard": {"*": multi_row},
        "kpi": {"*": kpi},
        "gauge": {"*": gauge},
        "advancedSlicerVisual": {"*": slicer},
        "tableEx": {"*": {**container,
            "values": [{"fontColor": _solid(fg), "fontFamily": "Segoe UI"}],
            "columnHeaders": [{
                "fontColor": _solid(title_color),
                "backgroundColor": _solid(surface),
                "fontFamily": "Segoe UI Semibold",
            }],
            "grid": [{"gridColor": _solid(border_color)}],
        }},
        "pivotTable": {"*": {**container,
            "values": [{"fontColor": _solid(fg), "fontFamily": "Segoe UI"}],
            "columnHeaders": [{
                "fontColor": _solid(title_color),
                "backgroundColor": _solid(surface),
                "fontFamily": "Segoe UI Semibold",
            }],
            "rowHeaders": [{
                "fontColor": _solid(fg), "fontFamily": "Segoe UI",
            }],
            "grid": [{"gridColor": _solid(border_color)}],
        }},
    }
    # Fonte no tema também vai na pilha completa: nome curto
    # ("Segoe UI") o BI não casa e cai na serifada — era a lista
    # do filtro abrindo serifada mesmo com a fonte "certa".
    def _stack_fonts(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("fontFamily", "titleFontFamily") \
                        and isinstance(value, str):
                    node[key] = _font_stack(value)
                else:
                    _stack_fonts(value)
        elif isinstance(node, list):
            for item in node:
                _stack_fonts(item)

    _stack_fonts(styles)
    return styles


def build_theme(palette_key: str, accent_color: str) -> dict[str, Any]:
    """Tema completo do relatório: é isto que o Power BI lê ao abrir.

    Não é enfeite do canvas do Studio: dataColors pinta as séries,
    visualStyles calibra TODOS os elementos por tipo (filtro,
    cartão, pizza, barras/colunas, página e painel de filtros).
    """
    palette = PALETTES[palette_key]
    colors = [accent_color, *[c for c in palette["colors"] if c != palette["accent"]]]
    while len(colors) < 8:
        colors.append(palette["colors"][len(colors) % len(palette["colors"])])
    fg = palette.get("card_foreground", palette["foreground"])
    muted = palette.get("card_muted", palette["muted"])
    surface = palette["surface"]
    title_font = palette.get("title_font", "Segoe UI Semibold")
    number_font = palette.get("number_font", "Segoe UI Bold")
    return {
        "name": f"Tema{palette['label'].replace(' ', '')}",
        "dataColors": colors,
        "background": surface,
        "secondaryBackground": palette["secondary"],
        "foreground": fg,
        "firstLevelElements": fg,
        "secondLevelElements": muted,
        "thirdLevelElements": palette["secondary"],
        "fourthLevelElements": muted,
        "tableAccent": accent_color,
        "good": "#39FF14",
        "neutral": "#FFE600",
        "bad": "#FF3B5C",
        "maximum": colors[1] if len(colors) > 1 else accent_color,
        "center": accent_color,
        "minimum": palette["background"],
        "null": muted,
        "textClasses": {
            "callout": {"fontSize": 28, "fontFace": number_font, "color": fg},
            "title": {"fontSize": 20, "fontFace": title_font, "color": palette["foreground"]},
            "header": {"fontSize": 11, "fontFace": "Segoe UI Semibold", "color": fg},
            "label": {"fontSize": 10, "fontFace": "Segoe UI", "color": muted},
            "largeLabel": {"fontSize": 14, "fontFace": "Segoe UI", "color": fg},
            "smallLabel": {"fontSize": 9, "fontFace": "Segoe UI", "color": muted},
            "semiboldLabel": {"fontSize": 10, "fontFace": "Segoe UI Semibold", "color": fg},
            "boldLabel": {"fontSize": 10, "fontFace": "Segoe UI Bold", "color": fg},
        },
        "visualStyles": _element_styles(palette, accent_color),
    }


def _update_theme(
    report_dir: Path,
    palette_key: str,
    accent_color: str,
) -> None:
    theme = build_theme(palette_key, accent_color)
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
    existing_collection = report.get("themeCollection") or {}
    report["themeCollection"] = {
        "baseTheme": existing_collection.get("baseTheme") or {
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
    report_json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    _register_resources(
        report_dir, ((THEME_NAME, "CustomTheme"), (BACKGROUND_NAME, "Image"))
    )


def _register_resources(
    report_dir: Path, entries: tuple[tuple[str, str], ...]
) -> None:
    """Registra arquivo(s) em RegisteredResources, sem tocar no tema.

    Gravar só o fundo usa isto com a imagem do fundo apenas: tema,
    cor de quadro e posição ficam como estavam.
    """
    report_json_path = report_dir / "definition" / "report.json"
    if not report_json_path.is_file():
        raise FileNotFoundError(f"Não encontrei a definição do relatório: {report_json_path}")
    report = _read_json(report_json_path)
    packages = report.setdefault("resourcePackages", [])
    if not isinstance(packages, list):
        raise ValueError("report.json com resourcePackages inválido; nada foi gravado.")
    packages = [item for item in packages if isinstance(item, dict)]
    report["resourcePackages"] = packages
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
    for name, item_type in entries:
        item = next((entry for entry in items if entry.get("name") == name), None)
        if item is None:
            items.append({"name": name, "path": name, "type": item_type})
        else:
            item.update({"path": name, "type": item_type})
    report_json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )



def _theme_value_to_literal(value: Any) -> Any:
    """Valor de tema -> literal PBIR de visual.json (objects)."""
    if isinstance(value, dict) and "solid" in value:
        return _literal_color(value["solid"]["color"])
    if isinstance(value, bool):
        return _literal("true" if value else "false")
    if isinstance(value, (int, float)):
        return _literal(f"{value:g}D")
    if isinstance(value, str):
        return _literal(f"'{value}'")
    return value


# Cards que moram em visualContainerObjects, não em objects.
_CONTAINER_CARDS = {"background", "border", "title", "subTitle", "visualHeader"}


def _apply_element_objects(
    visual_obj: dict[str, Any],
    visual_type: str,
    palette: dict[str, Any],
    accent_color: str,
    position: dict[str, Any] | None = None,
    has_title: bool = False,
) -> int:
    """Grava a formatação de cada elemento em visual.objects.

    O tema é o padrão do relatório; o objeto gravado no quadro é o
    que vence formatação antiga própria do quadro. Sem isto, aplicar
    o conceito mudava fundo/contorno e o resto ficava como estava.
    Retorna quantas propriedades foram gravadas.
    """
    styles = _element_styles(palette, accent_color)
    cards = styles.get(visual_type, {}).get("*", {})
    if not cards:
        return 0
    objects = visual_obj.setdefault("objects", {})
    if not isinstance(objects, dict):
        objects = {}
        visual_obj["objects"] = objects
    if visual_type in CARD_TYPES:
        # Número dimensionado pelo cartão de verdade: é isto que
        # faz o BI mostrar o que a prévia mostra, sem truncar.
        width = float((position or {}).get("width") or 220)
        height = float((position or {}).get("height") or 96)
        size = _card_value_size(width, height)
        for card_name in ("value", "labels", "indicator"):
            for entry in cards.get(card_name, []):
                if "fontSize" in entry:
                    entry["fontSize"] = size
        # Um rótulo só: com título no quadro, o rótulo interno do
        # cartão desliga (era a pilha título+rótulo que cortava).
        # Sem título, o rótulo interno é quem nomeia o número.
        for card_name in ("label", "categoryLabels"):
            for entry in cards.get(card_name, []):
                if "show" in entry:
                    entry["show"] = not has_title
        if visual_type != "cardVisual":
            # Versões antigas gravavam value/label/accentBar/divider/
            # cardCalloutArea/outline em cartão antigo, onde o BI
            # não lê. Limpa o que nós mesmos escrevemos errado.
            for stale in ("value", "label", "accentBar", "divider",
                          "cardCalloutArea", "outline"):
                objects.pop(stale, None)
    written = 0
    for card_name, entries in cards.items():
        if card_name in _CONTAINER_CARDS:
            # No filtro, "background" com $id é o fundo de cada
            # opção da lista, não o fundo do quadro (esse mora em
            # visualContainerObjects). Pular ele deixava a opção
            # selecionada sem a cor de impacto.
            if not (
                card_name == "background"
                and visual_type in ("listSlicer", "advancedSlicerVisual")
            ):
                continue
            entries = [e for e in entries if "$id" in e]
        # Mescla no que já existe: selector por categoria e
        # propriedades fora do conceito não podem sumir ao aplicar.
        existing = objects.get(card_name)
        existing = [e for e in existing if isinstance(e, dict)] \
            if isinstance(existing, list) else []
        used: set[int] = set()
        converted = []
        for entry in entries:
            entry = dict(entry)
            selector_id = entry.pop("$id", None)
            properties = {
                key: (
                    _literal_font(value)
                    if key == "fontFamily" and isinstance(value, str)
                    else _theme_value_to_literal(value)
                )
                for key, value in entry.items()
            }
            written += len(properties)
            # Casa com a entrada existente do MESMO selector: a
            # fonte antiga mora na entrada "default" e é ela que
            # tem que ser vencida, não a primeira da lista.
            match = None
            for index, candidate in enumerate(existing):
                if index in used:
                    continue
                candidate_id = (candidate.get("selector") or {}).get("id")
                if candidate_id == selector_id:
                    match = index
                    break
            base = dict(existing[match]) if match is not None else {}
            if match is not None:
                used.add(match)
            merged_props = dict(base.get("properties") or {})
            if visual_type == "cardVisual" and selector_id is None:
                # Entrada liga/desliga só liga/desliga: limpa fonte,
                # posição da barrinha etc. que versões antigas
                # gravaram nela (barrinha no topo vinha daí).
                merged_props = {
                    key: value for key, value in merged_props.items()
                    if key == "show"
                }
            merged_props.update(properties)
            base["properties"] = merged_props
            if selector_id is not None:
                selector = dict(base.get("selector") or {})
                selector["id"] = selector_id
                base["selector"] = selector
            converted.append(base)
        # Entradas além das do conceito (ex.: cor por categoria)
        # ficam como estavam — menos no cartão novo: entrada por
        # medida (selector próprio) de valor/rótulo/barrinha/forma
        # vence a entrada "default" no BI e era ela que mantinha a
        # faixa azul no topo e a fonte antiga, mesmo com o conceito
        # gravado certo. Aplicar conceito é a cara inteira: sai.
        # No filtro vale o mesmo para as opções: entrada antiga
        # sem estado em value/background/outline é a que o BI
        # lia (serifada, caixa preta); com os estados gravados,
        # ela sai para não voltar a mandar na lista aberta.
        if not (
            (
                visual_type == "cardVisual"
                and card_name in ("value", "label", "accentBar", "divider",
                                  "outline", "fillCustom", "shadowCustom",
                                  "shapeCustomRectangle", "layout", "*")
            )
            or (
                visual_type in ("listSlicer", "advancedSlicerVisual")
                and card_name in ("value", "background", "outline")
            )
        ):
            converted.extend(
                entry for index, entry in enumerate(existing)
                if index not in used
            )
        objects[card_name] = converted
    return written

def _apply_visual_formatting(
    pages: list[dict[str, Any]],
    palette_key: str,
    accent_color: str,
) -> int:
    """Grava fundo, contorno, título e TODOS os elementos em CADA visual.json.

    O tema sozinho é padrão; a formatação gravada no quadro é o que
    garante a cara mesmo se o quadro já tinha formatação própria.
    Preserva título/consulta/posição existentes: só mexe em
    visual.visualContainerObjects (background/border/title).
    """
    palette = PALETTES[palette_key]
    count = 0
    for page in pages:
        ordered = sorted(
            page["visuals"],
            key=lambda v: (v["position"].get("y", 0), v["position"].get("x", 0)),
        )
        for index, visual in enumerate(ordered):
            if visual.get("document") is None or visual.get("type") == "visualGroup":
                continue
            data = _read_json(visual["path"])
            # Componente de kit já nasce pintado (menu marinho, painel
            # escuro): aplicar conceito não pode clarear ele.
            if any(
                str(item.get("value", "")).startswith("kit_")
                for item in data.get("annotations", [])
                if isinstance(item, dict)
            ):
                continue
            visual_obj = data.get("visual")
            if not isinstance(visual_obj, dict):
                continue
            if str(visual.get("type", "")) == "image":
                # Imagem não ganha caixa do conceito — ganha o
                # contrário: fundo desligado e transparência 100
                # gravados, para o fundo branco do tema ("*") não
                # virar caixa branca atrás do logo transparente.
                container = visual_obj.setdefault(
                    "visualContainerObjects", {})
                if not isinstance(container, dict):
                    container = {}
                    visual_obj["visualContainerObjects"] = container
                # background aceita transparency; border não
                # (esquema PBIR: show/color/width/radius).
                container["background"] = [{"properties": {
                    "show": _literal("false"),
                    "transparency": _literal("100D"),
                }}]
                container["border"] = [{"properties": {
                    "show": _literal("false"),
                }}]
                objects = visual_obj.setdefault("objects", {})
                if not isinstance(objects, dict):
                    objects = {}
                    visual_obj["objects"] = objects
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
                visual["path"].write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                count += 1
                continue
            if str(visual.get("type", "")) in (
                "textbox", "basicShape", "shape", "actionButton",
                "pageNavigator", "bookmarkNavigator",
            ):
                # Peça desenhada não ganha fundo/borda/título de
                # quadro por aplicar conceito.
                continue
            # 60/30/10: contorno e título iguais em todos os quadros;
            # o impacto (10%) fica no destaque, não em arco-íris.
            neon = palette.get("border_color", accent_color)
            title_color = palette.get("title_color", accent_color)
            container = visual_obj.setdefault("visualContainerObjects", {})
            if not isinstance(container, dict):
                container = {}
                visual_obj["visualContainerObjects"] = container
            def _merge_card(card: str, props: dict[str, Any]) -> None:
                entries = container.get(card)
                if isinstance(entries, list) and entries and isinstance(entries[0], dict):
                    entry = dict(entries[0])
                    merged = dict(entry.get("properties") or {})
                    merged.update(props)
                    entry["properties"] = merged
                    container[card] = [entry, *entries[1:]]
                else:
                    container[card] = [{"properties": props}]

            _merge_card("background", {
                "show": _literal("true"),
                "color": _literal_color(palette["surface"]),
                "transparency": _literal(
                    f"{int(palette.get('surface_transparency', 0))}D"
                ),
            })
            _merge_card("border", {
                "show": _literal("true"),
                "color": _literal_color(neon),
                "width": _literal(f"{int(palette.get('border_width', 2))}D"),
                "radius": _literal(f"{int(palette.get('radius', 12))}D"),
            })
            # Título: preserva texto e ligado/desligado que já
            # existir; quadro sem título não ganha título ligado.
            existing = container.get("title")
            has_title = (
                isinstance(existing, list) and existing
                and isinstance(existing[0], dict)
                and bool((existing[0].get("properties") or {}).get("text"))
            )
            is_card = str(visual.get("type", "")) in CARD_TYPES
            if is_card:
                # Respiro do contêiner explícito, o mesmo da conta
                # de _card_value_size e do desenho da prévia. Sem
                # gravar, o BI usa o padrão dele e a conta fura.
                _merge_card("padding", {
                    side: _literal(f"{value}D")
                    for side, value in CARD_CONTAINER_PADDING.items()
                })
            if is_card and not has_title:
                # Título sem texto ligado só ocupa respiro e o
                # rótulo interno desligado some com o nome do
                # número. Sem texto, título desliga e o rótulo
                # interno (ligado em _apply_element_objects) nomeia.
                _merge_card("title", {"show": _literal("false")})
            if has_title and is_card:
                # No cartão o título É o rótulo da prévia: pequeno,
                # sem serifa herdada, inteiro numa linha, ligado.
                _merge_card("title", {
                    "show": _literal("true"),
                    "fontColor": _literal_color(
                        palette.get("card_muted", palette["muted"])
                    ),
                    "fontSize": _literal("10D"),
                    "fontFamily": _literal_font("Segoe UI Semibold"),
                    "alignment": _literal("'left'"),
                    "titleWrap": _literal("false"),
                })
            elif has_title:
                _merge_card("title", {
                    "fontColor": _literal_color(title_color),
                    "fontSize": _literal("13D"),
                    "fontFamily": _literal_font(
                        palette.get("title_font", "Segoe UI Semibold")
                    ),
                })
            # Todos os elementos do tipo (filtro, cartão, pizza,
            # barras/colunas) gravados no próprio quadro. Posição
            # lida do arquivo: organizar pode ter acabado de mudar
            # o tamanho, e o número do cartão depende dele.
            _apply_element_objects(
                visual_obj, str(visual.get("type", "")), palette,
                accent_color,
                position=data.get("position") or visual.get("position"),
                has_title=has_title,
            )
            visual["path"].write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            count += 1
    return count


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


def _write_background(
    report_dir: Path,
    pages: list[dict[str, Any]],
    palette_key: str,
    pattern: str,
    title: str,
) -> None:
    """Grava SÓ o fundo: imagem de fundo + apontamento nas páginas.

    Não toca em tema, cor/formatação de quadro nem posição. As cores
    do desenho de fundo vêm da paleta escolhida, porque são cor do
    próprio fundo; o resto do relatório fica como estava.
    """
    resources_dir = report_dir / "StaticResources" / "RegisteredResources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    for page in pages:
        page_data = _read_json(page["path"])
        page_data.setdefault("width", CANVAS_WIDTH)
        page_data.setdefault("height", CANVAS_HEIGHT)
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
    _register_resources(report_dir, ((BACKGROUND_NAME, "Image"),))


def _write_appearance(
    report_dir: Path,
    pages: list[dict[str, Any]],
    palette_key: str,
    pattern: str,
    accent_color: str,
    title: str,
) -> None:
    """Cara inteira (conceito): fundo + tema. Quadro é no chamador."""
    _write_background(report_dir, pages, palette_key, pattern, title)
    _update_theme(report_dir, palette_key, accent_color)


def apply_background(
    report_dir: Path,
    palette_key: str,
    pattern: str,
    title: str | None = None,
) -> str:
    """Grava só o fundo escolhido; posição, tema e quadro não mudam."""
    report_dir = report_dir.expanduser().resolve()
    if palette_key not in PALETTES or pattern not in PATTERNS:
        raise ValueError("Paleta ou padrão inválido.")
    if not (report_dir / "definition" / "report.json").is_file():
        raise FileNotFoundError(
            f"Não encontrei a definição do relatório: {report_dir / 'definition' / 'report.json'}"
        )
    _read_json(report_dir / "definition" / "report.json")
    pages = _load_pages(report_dir)
    title_text = validate_title(title) if title is not None else validate_title(pages[0]["name"])
    _write_background(report_dir, pages, palette_key, pattern, title_text)
    return (
        f"Só o fundo gravado: {PATTERNS[pattern].lower()}. "
        "Lugar, tamanho e cor dos quadros não mudaram. "
        "Reabra o .pbip no Power BI Desktop para ver."
    )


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
    formatted = _apply_visual_formatting(pages, palette_key, resolved_accent)
    return (
        f"BI bonito aplicado: tema {PALETTES[palette_key]['label']}, "
        f"fundo {PATTERNS[pattern].lower()} e fundo/contorno/título "
        f"gravados em {formatted} quadro(s). Reabra o .pbip no "
        f"Power BI Desktop para ver."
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
    _apply_visual_formatting(pages, palette_key, resolved_accent)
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
    archive = backup_dir / f"{report_dir.name}_{stamp}.zip"
    import zipfile
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(report_dir.rglob("*")):
            if path.is_file() and archive not in path.parents:
                bundle.write(path, path.relative_to(report_dir.parent))
        # .pbip e modelo semântico vizinhos entram: voltar atrás
        # precisa do projeto inteiro, não só do relatório.
        for sibling in sorted(report_dir.parent.iterdir()):
            if sibling == report_dir or sibling == backup_dir:
                continue
            if sibling.is_file() and sibling.suffix.casefold() == ".pbip":
                bundle.write(sibling, sibling.name)
            elif sibling.is_dir() and sibling.name.endswith(".SemanticModel"):
                for path in sorted(sibling.rglob("*")):
                    if path.is_file():
                        bundle.write(path, path.relative_to(report_dir.parent))
    return archive
