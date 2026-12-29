"""Gerador da medida DAX "número contando" (count-up) do StudioBI.

Técnica adaptada de ChartCraft, "KPI numbers that count up in Power BI,
with one DAX measure" (https://chartcraft.io/blog/power-bi-count-up-kpi-numbers):
a medida retorna um SVG com 25 quadros do número, um visível de cada
vez (ease-out, ~1,2 s), mostrado num cartão nativo com categoria de
dados "URL da imagem". O último quadro é o estado padrão do SVG, para
print/exportação sem animação mostrar o valor final, nunca zero.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

FORMATS = {
    "mimil": "Mi / Mil (41,20 Mi · 889,50 Mil)",
    "moeda": "Moeda (R$ 41,20 Mi)",
    "percentual": "Percentual (68,4%)",
    "numero": "Número inteiro (1.234)",
}

CARD_TYPES = ("card", "cardVisual", "multiRowCard")


def _measure_names(document: dict[str, Any]) -> list[str]:
    """Nomes das medidas/campos que o visual usa, lidos do visual.json."""
    visual = document.get("visual") or {}
    names: list[str] = []

    def add(name: Any) -> None:
        if isinstance(name, str) and name.strip():
            clean = name.strip().removeprefix("Soma de ")
            if clean not in names:
                names.append(clean)

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key in ("Measure", "Column"):
                node = value.get(key)
                if isinstance(node, dict) and isinstance(node.get("Property"), str):
                    add(node["Property"])
            add(value.get("nativeQueryRef"))
            query_ref = value.get("queryRef")
            if isinstance(query_ref, str) and "." in query_ref:
                add(query_ref.rsplit(".", 1)[-1])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(visual.get("query") or {})
    return names


def page_cards(page: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Cartões da página com as medidas que cada um usa."""
    cards = []
    for obj in (page or {}).get("objects") or []:
        if obj.get("type") not in CARD_TYPES or not obj.get("document"):
            continue
        measures = _measure_names(obj["document"])
        cards.append({
            "id": obj["id"],
            "label": obj["label"],
            "measures": measures,
        })
    return cards


def measure_name_for(card_label: str, measure: str) -> str:
    base = (measure or card_label or "Número").strip()
    base = base.split("·")[0].strip().strip("[]")
    base = re.sub(r"\s+", " ", base) or "Número"
    return f"{base} (contando)"


def _format_expression(fmt: str) -> str:
    """Expressão DAX que formata o quadro _v como o valor final _final."""
    if fmt == "percentual":
        return (
            'IF ( ABS ( _final ) <= 1.5,\n'
            '                FORMAT ( _v, "0.0%", "pt-BR" ),\n'
            '                FORMAT ( _v, "0.0", "pt-BR" ) & "%" )'
        )
    prefix = '"R$ " & ' if fmt == "moeda" else ""
    if fmt == "numero":
        return f'{prefix}FORMAT ( ROUND ( _v, 0 ), "#,##0", "pt-BR" )'
    # Mi/Mil (e moeda): a unidade é escolhida pelo valor FINAL, para não
    # pular de Mil para Mi no meio da contagem.
    return (
        "IF ( ABS ( _final ) >= 1000000,\n"
        f'                {prefix}FORMAT ( _v / 1000000, "0.00", "pt-BR" ) & " Mi",\n'
        "                IF ( ABS ( _final ) >= 1000,\n"
        f'                    {prefix}FORMAT ( _v / 1000, "0.00", "pt-BR" ) & " Mil",\n'
        f'                    {prefix}FORMAT ( _v, "#,##0", "pt-BR" ) ) )'
    )


def build_count_up_dax(
    *,
    measure_name: str,
    measure_ref: str,
    label: str,
    fmt: str = "mimil",
    duration: float = 1.2,
    color: str = "#14245A",
    label_color: str = "#7C86AD",
    font_size: int = 46,
    font_family: str = "Segoe UI, Arial, sans-serif",
) -> str:
    """Texto completo da medida, pronto para colar no Power BI Desktop."""
    frames = 24  # quadros 0..24, como na técnica original
    delay = 0.15
    step = max((duration - delay) / frames, 0.01)
    final_begin = delay + (frames - 1) * step
    safe_label = html.escape(label.strip(), quote=True)
    width, height = 320, 132
    value_y = 62 if safe_label else 72
    label_svg = (
        f'        & "<text x=\'160\' y=\'104\' text-anchor=\'middle\' '
        f'font-family=\'{font_family}\' font-size=\'15\' '
        f'fill=\'{label_color}\'>{safe_label}</text>"\n'
        if safe_label else ""
    )
    return f"""{measure_name} =
-- Número contando do zero até o valor, gerado pelo StudioBI.
-- Técnica: SVG quadro a quadro (ChartCraft). O último quadro é o
-- padrão, então print/exportação mostra o valor final, nunca zero.
-- Fundo do SVG transparente (sem retângulo): o número mora sobre
-- o cartão/degradê, sem caixa própria.
-- Depois de colar: selecione a medida e, em Ferramentas de medida,
-- ponha Categoria de dados = URL da imagem. Arraste para um cartão.
VAR _final = {measure_ref}
VAR _quadros =
    CONCATENATEX (
        GENERATESERIES ( 0, {frames} ),
        VAR _i = [Value]
        VAR _e = 1 - POWER ( 1 - _i / {frames}, 3 )
        VAR _v = _final * _e
        VAR _ultimo = _i = {frames}
        VAR _texto =
            {_format_expression(fmt)}
        RETURN
            "<text x='160' y='{value_y}' text-anchor='middle' "
                & "font-family='{font_family}' font-size='{font_size}' "
                & "font-weight='600' fill='{color}' "
                & "style='font-variant-numeric:tabular-nums' opacity='"
                & IF ( _ultimo, "1", "0" ) & "'>"
                & _texto
                & IF (
                    _ultimo,
                    "<set attributeName='opacity' to='0' begin='0s'/>"
                        & "<set attributeName='opacity' to='1' begin='"
                        & FORMAT ( {final_begin:.3f}, "0.000", "en-US" ) & "s'/>",
                    "<set attributeName='opacity' to='1' begin='"
                        & IF (
                            _i = 0,
                            "0",
                            FORMAT ( {delay:.3f} + ( _i - 1 ) * {step:.3f}, "0.000", "en-US" )
                        ) & "s'/>"
                        & "<set attributeName='opacity' to='0' begin='"
                        & FORMAT ( {delay:.3f} + _i * {step:.3f}, "0.000", "en-US" ) & "s'/>"
                )
                & "</text>",
        "",
        [Value],
        ASC
    )
VAR _svg =
    "data:image/svg+xml;utf8,"
        & "<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
        & "viewBox='0 0 {width} {height}'>"
        & _quadros
{label_svg}        & "</svg>"
RETURN
    IF (
        ISBLANK ( _final ),
        BLANK (),
        SUBSTITUTE ( SUBSTITUTE ( _svg, "%", "%25" ), "#", "%23" )
    )
"""


def semantic_model_tables(report_dir: Path) -> list[Path]:
    """Arquivos TMDL de tabela do .SemanticModel irmão, se existirem."""
    parent = report_dir.expanduser().resolve().parent
    tables: list[Path] = []
    for model in sorted(parent.glob("*.SemanticModel")):
        tables.extend(sorted((model / "definition" / "tables").glob("*.tmdl")))
    return tables
