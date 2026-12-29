from collections.abc import Callable
from typing import Any

import streamlit as st


_HTML = """
<section class="layout-canvas-root" aria-label="Editor visual do relatório">
  <div class="canvas-toolbar">
    <strong class="canvas-page-title"></strong>
    <span class="canvas-size"></span>
  </div>
  <div class="canvas-viewport">
    <div class="canvas-stage" role="group" aria-label="Área de edição dos visuais"></div>
  </div>
  <p class="canvas-help">
    Clique para selecionar · arraste para mover (a linha rosa nivela com o quadro vizinho) ·
    use a alça no canto para redimensionar. Os valores dentro dos quadros são de exemplo;
    os reais vêm do modelo, no Power BI.
    Ctrl/Cmd + clique seleciona vários · setas movem; Shift + seta redimensiona.
  </p>
</section>
"""

_CSS = """
.layout-canvas-root {
  color: var(--st-text-color);
  font-family: "Segoe UI Variable Text", "Segoe UI", "Noto Sans", -apple-system, Arial, sans-serif;
}
.canvas-page-heading {
  position: absolute; left: 1.25cqw; top: 1.12cqw; z-index: 0;
  font-size: 1.34cqw; font-weight: 600; letter-spacing: .005em; opacity: .94;
  pointer-events: none; white-space: nowrap;
}
.canvas-toolbar {
  display: flex; justify-content: space-between; align-items: baseline;
  gap: 1rem; margin-bottom: 0.6rem; font-size: 0.9rem;
}
.canvas-size, .canvas-help { color: var(--st-text-color); opacity: 0.72; font-size: 0.78rem; }
.canvas-viewport {
  width: 100%; overflow: auto; border: 1px solid var(--st-border-color);
  border-radius: 0.75rem; background: var(--st-secondary-background-color);
}
.canvas-stage {
  position: relative; width: 100%; min-width: 520px; overflow: hidden;
  touch-action: none; user-select: none; container-type: inline-size;
}
.canvas-object {
  position: absolute; display: flex; flex-direction: column;
  box-sizing: border-box; overflow: hidden;
  padding: 0.62cqw 0.8cqw 0.52cqw;
  border: 1px solid color-mix(in srgb, var(--border, #9db8d2) 66%, var(--surface, #fff));
  cursor: move; touch-action: none; user-select: none;
  box-shadow: 0 2px 9px rgba(30,60,90,.09), 0 0 0 1px rgba(255,255,255,.35) inset;
}
.canvas-object-label {
  overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical;
  -webkit-line-clamp: 2; font-size: var(--title-size, 0.88cqw);
  font-weight: var(--title-weight, 600);
  line-height: 1.2; text-overflow: ellipsis; flex: none; color: var(--title, inherit);
}
.canvas-object.chart .canvas-object-label,
.canvas-object.filter .canvas-object-label { text-align: center; }
.canvas-object.filter { padding: 0.3cqw 0.55cqw 0.38cqw; }
.canvas-object.filter .canvas-object-label {
  font-size: var(--filter-label-size, var(--title-size, 0.8cqw));
  font-weight: 600; -webkit-line-clamp: 1; line-height: 1.15;
  color: var(--filter-label-color, var(--title, inherit));
}
/* Cartão de número com o respiro gravado no arquivo, em px da
   página de 1920 (1px = 0,052cqw): contêiner 4/12/4/12, título
   10pt, respiro 4, padding do cartão 8, barrinha 4 + vão 8.
   Texto começa em 12+8+4+8 = 32px = 1,667cqw. Mesma conta de
   _card_value_size em layout_workbench.py. */
.canvas-object.card {
  padding: 0.21cqw 0.625cqw 0.21cqw 1.667cqw;
  border-color: var(--border, #9db8d2);
}
.canvas-object.card .canvas-object-label {
  display: flex; align-items: center; gap: .34cqw;
  font-size: var(--card-label-size, 0.69cqw); font-weight: 600;
  line-height: 1.2; flex: none;
  color: var(--card-label-color, var(--title, inherit)); -webkit-line-clamp: 1;
}
/* Barrinha na esquerda do cartão interno: começa depois do
   título (4+16+4 = 24px = 1,25cqw), sem empurrar o número. */
.canvas-card-accent {
  position: absolute; left: 1.04cqw; top: 1.25cqw; bottom: 0.21cqw;
  width: var(--accent-width, 0.21cqw); border-radius: 0 .2cqw .2cqw 0;
  background: var(--accent-color, var(--destaque, var(--c1)));
  pointer-events: none;
}
.canvas-card-name {
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.canvas-object-preview {
  flex: 1; min-height: 0; margin-top: 0.14cqw; position: relative;
  pointer-events: none; display: flex; flex-direction: column;
}
.canvas-object.card .canvas-object-preview {
  /* respiro 4px + padding do cartão 8px = 12px = 0,625cqw */
  margin-top: .625cqw; justify-content: flex-start; padding-bottom: 0;
}
/* Filtro como o BI desenha: rótulo em cima, caixa de seleção
   ocupando o resto da altura, inteira dentro do quadro. */
.canvas-object.filter .canvas-object-preview {
  margin-top: .16cqw; justify-content: flex-start; padding-bottom: 0;
  min-height: 0;
}
.canvas-card-value {
  font-size: var(--value-size, 1.58cqw); font-weight: 700; line-height: 1.12;
  letter-spacing: -.015em; color: var(--value-color, inherit);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.canvas-filter-box {
  flex: 1; min-height: 0; box-sizing: border-box;
  display: flex; align-items: center; justify-content: space-between;
  gap: .5cqw; border: 1px solid color-mix(in srgb, var(--filter-box-border, var(--muted, #9db8d2)) 62%, var(--surface, #fff));
  border-radius: var(--filter-box-radius, .36cqw);
  padding: .16cqw .45cqw .16cqw .3cqw;
  font-size: var(--filter-value-size, .78cqw); line-height: 1.2;
  color: var(--filter-value-color, inherit);
  background: var(--filter-box-background, color-mix(in srgb, var(--surface, #fff) 42%, #fff));
  box-shadow: 0 1px 3px rgba(30,60,90,.05) inset;
  overflow: hidden;
}
.canvas-filter-pill {
  display: inline-flex; align-items: center; gap: .3cqw;
  max-width: calc(100% - 1.1cqw); min-width: 0;
  padding: .14cqw .32cqw .14cqw .42cqw;
  border-radius: var(--filter-pill-radius, .28cqw);
  background: var(--filter-pill-background,
    color-mix(in srgb, var(--c1) 16%, #fff));
  color: var(--filter-pill-color, var(--filter-value-color, inherit));
  white-space: nowrap; overflow: hidden;
}
.canvas-filter-pill b {
  font-weight: 400; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis;
}
.canvas-filter-pill i {
  font-style: normal; flex: none; opacity: .75; font-size: .92em;
  line-height: 1;
}
.canvas-filter-arrow {
  flex: none; opacity: .62; font-size: .9em; line-height: 1;
  color: var(--filter-arrow-color, inherit);
}
.canvas-filter-list { flex: 1; min-height: 0; overflow: hidden; }
.canvas-filter-list div {
  display: flex; align-items: center; gap: .35cqw;
  font-size: var(--filter-value-size, .78cqw); line-height: 1.45;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.canvas-filter-list i {
  flex: none; width: .62cqw; height: .62cqw; border-radius: .14cqw;
  border: 1px solid var(--filter-box-border, var(--muted, #9db8d2));
  font-style: normal; font-size: .5cqw; line-height: .62cqw;
  text-align: center; color: var(--filter-pill-color, inherit);
  background: var(--filter-pill-background, transparent);
}
.canvas-legend {
  display: flex; gap: .95cqw; justify-content: center; flex: none;
  font-size: var(--legend-size, .68cqw); color: var(--legend-color, inherit);
  opacity: .92; padding-top: .08cqw; line-height: 1.3;
}
.canvas-legend i {
  display: inline-block; width: .46cqw; height: .46cqw; border-radius: 50%;
  margin-right: .26cqw; vertical-align: -0.03cqw;
}
.canvas-plot { flex: 1; min-height: 0; position: relative; }
.canvas-plot svg { width: 100%; height: 100%; display: block; overflow: visible; }
.canvas-axis-label { fill: var(--axis-color, currentColor); opacity: .78; }
.canvas-data-label { fill: var(--labels-color, currentColor); opacity: .9; }
.canvas-cat-label { fill: var(--cat-axis-color, var(--axis-color, currentColor)); opacity: .8; }
.canvas-grid-line { stroke: var(--grid-color, currentColor); opacity: .12; stroke-width: 1; }
.canvas-donut-wrap { flex: 1; min-height: 0; position: relative; }
.canvas-donut-wrap svg { width: 100%; height: 100%; display: block; overflow: visible; }
.canvas-donut-label { fill: var(--labels-color, currentColor); opacity: .88; }
.canvas-donut-legend-text { fill: var(--legend-color, currentColor); opacity: .94; }
.canvas-leader { stroke: var(--labels-color, currentColor); opacity: .45; stroke-width: 1; fill: none; }
.canvas-preview-rows i {
  display: block; height: .55cqw; margin: .55cqw 0; border-radius: 999px;
  background: currentColor; opacity: .16;
}
.canvas-preview-rows i:first-child { opacity: .34; }
.canvas-object.shape, .canvas-object.textbox, .canvas-object.button,
.canvas-object.image {
  padding: 0; border-color: transparent; box-shadow: none;
  background: transparent !important;
}
.canvas-object.shape.selected, .canvas-object.textbox.selected,
.canvas-object.button.selected,
.canvas-object.image.selected { border-color: var(--destaque, var(--c1)); }
.canvas-object.shape .canvas-object-preview,
.canvas-object.textbox .canvas-object-preview,
.canvas-object.button .canvas-object-preview,
.canvas-object.image .canvas-object-preview { margin-top: 0; }
.canvas-image-img {
  flex: 1; min-height: 0; width: 100%; height: 100%;
  object-fit: contain; display: block; pointer-events: none;
}
.canvas-text-body { font-size: .92cqw; line-height: 1.25; overflow: hidden; }
.canvas-shape-body { flex: 1; border-radius: .6cqw; background: var(--c1); }
.canvas-button-body {
  flex: 1; display: flex; align-items: center; justify-content: center;
  border-radius: .5cqw; background: var(--c1); color: #fff;
  font-size: .85cqw; font-weight: 600; overflow: hidden;
  white-space: nowrap; text-overflow: ellipsis;
}
.canvas-image-body {
  flex: 1; display: flex; align-items: center; justify-content: center;
  border: 1px dashed var(--muted, #9db8d2); border-radius: .6cqw;
  font-size: .8cqw; opacity: .7;
}
.canvas-object.tiny .canvas-legend { display: none; }
.canvas-object.tiny .canvas-object-label { -webkit-line-clamp: 1; }
.canvas-guide { position: absolute; z-index: 20000; pointer-events: none; display: none; }
.canvas-guide.vertical {
  top: 0; bottom: 0; width: 0; border-left: 2px dashed #FF2BD6;
  filter: drop-shadow(0 0 5px #FF2BD6);
}
.canvas-guide.horizontal {
  left: 0; right: 0; height: 0; border-top: 2px dashed #FF2BD6;
  filter: drop-shadow(0 0 5px #FF2BD6);
}
.canvas-object:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
.canvas-object.selected {
  border-color: var(--destaque, var(--c1));
  box-shadow: 0 0 0 1.5px var(--destaque, var(--c1)), 0 3px 12px rgba(30,60,90,.14);
}
.canvas-object.multi-selected {
  box-shadow: 0 0 0 1.5px var(--st-primary-color);
}
.canvas-object-selected {
  position: absolute; top: .3cqw; right: .3cqw; z-index: 5;
  width: .74cqw; height: .74cqw; padding: 0; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: var(--destaque, var(--c1)); color: #fff;
  font-size: .45cqw; font-weight: 650; pointer-events: none;
}
.canvas-object-selected[hidden], .canvas-object-label[hidden] { display: none !important; }
.canvas-object.chart .canvas-object-label { padding: 0 .45cqw; }
.canvas-resize-handle {
  position: absolute; right: 0; bottom: 0; width: .85cqw; height: .85cqw;
  min-width: 10px; min-height: 10px; opacity: 0; transition: opacity .12s;
  background: linear-gradient(135deg, transparent 50%, var(--destaque, var(--c1)) 50%);
  border-bottom-right-radius: inherit; cursor: nwse-resize;
}
.canvas-object:hover .canvas-resize-handle,
.canvas-object.selected .canvas-resize-handle { opacity: .6; }
.canvas-help { margin: 0.5rem 0 0; line-height: 1.5; }
"""

_JS = """
export default function (component) {
  const { data, parentElement, setStateValue } = component
  const root = parentElement.querySelector(".layout-canvas-root")
  if (!root || !data) return

  const stage = root.querySelector(".canvas-stage")
  const title = root.querySelector(".canvas-page-title")
  const size = root.querySelector(".canvas-size")
  const pageWidth = Number(data.page_width)
  const pageHeight = Number(data.page_height)
  const palette = data.palette
  if (!stage || !title || !size || pageWidth <= 0 || pageHeight <= 0) return

  title.textContent = data.page_title
  size.textContent = `${pageWidth} × ${pageHeight} px`
  const heading = document.createElement("div")
  heading.className = "canvas-page-heading"
  heading.textContent = data.page_title
  heading.style.color = palette.foreground || palette.card_foreground || "inherit"
  stage.style.aspectRatio = `${pageWidth} / ${pageHeight}`
  stage.style.backgroundColor = palette.background
  stage.style.backgroundImage =
    `linear-gradient(180deg, color-mix(in srgb, ${palette.background} 86%, #fff), ` +
    `${palette.background} 42%)`
  stage.style.backgroundRepeat = "no-repeat"
  if (data.pattern === "arquivo") {
    // Fundo como está gravado na página: imagem de fundo se houver,
    // senão a cor da página (ou a do tema do projeto). Nada de
    // desenho/paleta da sessão por cima do projeto recém-aberto.
    const pageBg = data.page_background || {}
    stage.style.backgroundColor = pageBg.color || palette.background
    if (pageBg.image) {
      const transparency = Math.min(Math.max(Number(pageBg.transparency) || 0, 0), 100)
      stage.style.backgroundImage =
        `linear-gradient(rgba(255,255,255,${transparency / 100}), ` +
        `rgba(255,255,255,${transparency / 100})), url("${pageBg.image}")`
      stage.style.backgroundSize = "100% 100%"
    } else {
      stage.style.backgroundImage = "none"
    }
    stage.style.backgroundRepeat = "no-repeat"
  } else if (data.pattern === "faixa_executiva") {
    stage.style.backgroundImage =
      `linear-gradient(to bottom, ${palette.header} 0 7.3%, ` +
      `${palette.secondary} 7.3% 17.5%, ${palette.accent} 17.5% 18%, ` +
      `${palette.background} 18% 100%)`
    stage.style.backgroundSize = "100% 100%"
  } else if (data.pattern === "grade_sutil") {
    stage.style.backgroundImage =
      "linear-gradient(#64748b14 1px, transparent 1px), " +
      "linear-gradient(90deg, #64748b14 1px, transparent 1px)"
    stage.style.backgroundSize = "24px 24px"
    stage.style.backgroundRepeat = "repeat"
  } else if (data.pattern === "neon_grid") {
    stage.style.backgroundImage =
      "linear-gradient(#00F5FF22 1px, transparent 1px), " +
      "linear-gradient(90deg, #00F5FF22 1px, transparent 1px)"
    stage.style.backgroundSize = "32px 32px"
    stage.style.backgroundRepeat = "repeat"
  } else if (data.pattern === "holografico") {
    stage.style.backgroundImage =
      `radial-gradient(circle at 20% 20%, ${palette.accent}22, transparent 34%), ` +
      `radial-gradient(circle at 80% 70%, ${palette.secondary}88, transparent 42%)`
    stage.style.backgroundSize = "100% 100%"
  } else if (palette.glass) {
    stage.style.backgroundImage =
      `radial-gradient(circle at 82% 8%, ${palette.accent}1f, transparent 34%), ` +
      `radial-gradient(circle at 8% 92%, ${(palette.colors||[])[1] || palette.accent}1f, transparent 36%), ` +
      `linear-gradient(135deg, ${palette.background}, #F7F8FE 55%, ${palette.background})`
    stage.style.backgroundSize = "100% 100%"
  } else {
    stage.style.backgroundSize = "100% 100%"
  }

  const positions = {}
  for (const item of data.objects) {
    positions[item.id] = { ...item.position }
  }
  const editorState = data.editor_state || {}
  if (editorState.positions && typeof editorState.positions === "object") {
    for (const [id, position] of Object.entries(editorState.positions)) {
      if (positions[id] && position && typeof position === "object") {
        positions[id] = { ...positions[id], ...position }
      }
    }
  }
  let selectedId = editorState.selected_id
  if (!positions[selectedId]) selectedId = data.objects[0]?.id || null
  let selectedIds = Array.isArray(editorState.selected_ids)
    ? editorState.selected_ids.filter((id) => Boolean(positions[id]))
    : (selectedId ? [selectedId] : [])

  const nodes = new Map()
  const clamp = (value, min, max) => Math.min(Math.max(value, min), max)
  const seriesColors = Array.isArray(palette.colors) && palette.colors.length
    ? palette.colors : [palette.accent, palette.secondary || palette.accent]
  // Valores só de exemplo, redondos e genéricos: mostram o formato
  // (Mi/Mil, largura do número) sem copiar dado de projeto nenhum.
  // O valor real vem do modelo, no Power BI.
  const exampleValues = ["42,10 Mi", "1,25 Mi", "6,80 Mil", "78,40 Mil", "7,15 Mi",
    "2,40 Mi", "4,35 Mi", "890,00 Mil", "12,50 Mi", "3,60 Mi", "980,00 Mil", "15,00 Mi"]
  // Valor de exemplo com a cara do filtro (o selecionado real é do
  // modelo/usuário): ano mostra ano, mês mostra mês, filial um nome.
  const filterExample = (item) => {
    const name = String(item.label || "").toLowerCase()
    if (/ano|year/.test(name)) return "26"
    if (/m[êe]s|month/.test(name)) return "AUG"
    if (/filia|planta|unidade/.test(name)) return "Planta Araraquara"
    return "Selecionado"
  }
  const kindOf = (item) => {
    const type = String(item.type || "")
    if (item.kind === "filter" || /slicer/i.test(type)) return "filter"
    if (/card/i.test(type) || type === "kpi") return "card"
    // Tipo real manda na forma: pizza é cheia, rosca tem furo.
    // Juntar os dois desenhava rosca onde o BI tem pizza.
    if (/donut/i.test(type)) return "donut"
    if (/pie/i.test(type)) return "pie"
    if (/lineAnd.*Column/i.test(type)) return "combo"
    if (/area/i.test(type)) return "area"
    if (/scatter/i.test(type)) return "scatter"
    if (/bar/i.test(type) && !/column/i.test(type)) return "bar"
    if (/column/i.test(type)) return "column"
    if (/line/i.test(type)) return "line"
    if (/table|matrix|pivot/i.test(type)) return "table"
    if (/textbox/i.test(type)) return "textbox"
    if (/shape/i.test(type)) return "shape"
    if (/button|navigator/i.test(type)) return "button"
    if (/image/i.test(type)) return "image"
    return "chart"
  }
  const kindIndex = new Map()
  const kindCounters = {}
  for (const item of data.objects) {
    const kind = kindOf(item)
    kindCounters[kind] = (kindCounters[kind] || 0) + 1
    kindIndex.set(item.id, kindCounters[kind] - 1)
  }
  const exampleFor = (item) =>
    exampleValues[(kindIndex.get(item.id) || 0) % exampleValues.length]
  const fmtOf = (item) => (item.format && typeof item.format === "object" ? item.format : {})
  // Fonte gravada no visual.json é em pt; na página, 1 pt = 1,333 px.
  // Converter para cqw mantém a proporção em qualquer largura de tela.
  const ptCqw = (value, fallback) => {
    const pt = Number(value) > 0 ? Number(value) : fallback
    return `${(pt * 133.33 / pageWidth).toFixed(3)}cqw`
  }
  // Dentro do SVG o tamanho é na unidade do viewBox: converte o pt
  // pela largura real do quadro para não inflar legenda/rótulo.
  const svgPt = (item, value, fallback, viewBoxWidth = 380) => {
    const pt = Number(value) > 0 ? Number(value) : fallback
    const width = Math.max(Number(positions[item.id]?.width) || 320, 80)
    return clamp(pt * 1.333 * viewBoxWidth / width, 8.5, 17).toFixed(1)
  }
  const fontStack = (name) => name
    ? `"${name}", "Segoe UI Variable Text", "Segoe UI", "Noto Sans", Arial, sans-serif`
    : null
  const legendHtml = (names) =>
    '<div class="canvas-legend">' + names.map((name, i) =>
      `<span><i style="background:var(--c${i + 1})"></i>${name}</span>`).join("") + "</div>"
  const previewFor = (item) => {
    const wrap = document.createElement("div")
    wrap.className = "canvas-object-preview"
    const kind = kindOf(item)
    if (kind === "card") {
      wrap.innerHTML = `<div class="canvas-card-value">${exampleFor(item)}</div>`
    } else if (kind === "filter") {
      const fmt = fmtOf(item)
      const value = filterExample(item)
      if (/list|lista/i.test(String(fmt.filter_mode || "")) &&
          !/dropdown|suspensa/i.test(String(fmt.filter_mode || ""))) {
        wrap.innerHTML = '<div class="canvas-filter-list">' +
          [value, "Outra opção", "Mais uma"].map((option, i) =>
            `<div><i>${i === 0 ? "✓" : ""}</i>${option}</div>`).join("") +
          "</div>"
      } else {
        wrap.innerHTML =
          '<div class="canvas-filter-box">' +
          `<span class="canvas-filter-pill"><b>${value}</b><i>×</i></span>` +
          '<span class="canvas-filter-arrow">▾</span></div>'
      }
    } else if (kind === "pie" || kind === "donut") {
      const fmt = fmtOf(item)
      const second = (kindIndex.get(item.id) || 0) % 2 === 1
      // Exemplo com a cara do BI dele (SIM maior, NÃO menor); valor
      // é exemplo, forma e tipo vêm do arquivo.
      const bigPct = second ? 81.25 : 55.69
      const smallPct = second ? 18.75 : 44.31
      const bigValue = second ? "26" : "230"
      const smallValue = second ? "6" : "183"
      const legendBottom = /bottom/i.test(String(fmt.legend_position || ""))
      const showLegend = fmt.legend_show !== false
      const showLabels = fmt.labels_show !== false
      const cx = legendBottom || !showLegend ? 190 : 126
      const cy = 107
      const outerR = 84
      // Furo só na rosca, no tamanho gravado em
      // slices.innerRadiusRatio (% do raio de fora; aceita 0–1
      // também). Sem valor gravado, mantém o furo que a prévia
      // já desenhava. Pizza ignora: é cheia por definição.
      let innerRatio = Number(fmt.inner_radius_ratio)
      if (!(innerRatio > 0)) innerRatio = 65
      if (innerRatio <= 1) innerRatio *= 100
      const innerR = kind === "donut"
        ? outerR * clamp(innerRatio, 5, 95) / 100 : 0
      const labelSize = svgPt(item, fmt.labels_size, 10)
      const legendSize = svgPt(item, fmt.legend_size, 10)
      const pct = (v) => `(${v.toFixed(2).replace(".", ",")}%)`
      const point = (angle, radius) => {
        const rad = angle * Math.PI / 180
        return [cx + radius * Math.cos(rad), cy + radius * Math.sin(rad)]
      }
      const slicePath = (startAngle, endAngle) => {
        const [x1, y1] = point(startAngle, outerR)
        const [x2, y2] = point(endAngle, outerR)
        const largeArc = endAngle - startAngle > 180 ? 1 : 0
        if (innerR <= 0) {
          return `M ${cx} ${cy} L ${x1.toFixed(1)} ${y1.toFixed(1)} ` +
            `A ${outerR} ${outerR} 0 ${largeArc} 1 ${x2.toFixed(1)} ${y2.toFixed(1)} Z`
        }
        const [ix2, iy2] = point(endAngle, innerR)
        const [ix1, iy1] = point(startAngle, innerR)
        return `M ${x1.toFixed(1)} ${y1.toFixed(1)} ` +
          `A ${outerR} ${outerR} 0 ${largeArc} 1 ${x2.toFixed(1)} ${y2.toFixed(1)} ` +
          `L ${ix2.toFixed(1)} ${iy2.toFixed(1)} ` +
          `A ${innerR.toFixed(1)} ${innerR.toFixed(1)} 0 ${largeArc} 0 ` +
          `${ix1.toFixed(1)} ${iy1.toFixed(1)} Z`
      }
      // Começa no topo, como o BI: SIM (c1) no sentido do relógio,
      // NÃO (c2) fechando o círculo.
      const startAngle = -90
      const bigEnd = startAngle + bigPct * 3.6
      const borderColor = fmt.slice_border_show === false
        ? "none" : (fmt.slice_border_color || fmt.background || "#fff")
      const borderWidth = clamp(Number(fmt.slice_border_size) || 2, 0, 6)
      const slicesSvg =
        `<path d="${slicePath(startAngle, bigEnd)}" fill="var(--c1)" ` +
        `stroke="${borderColor}" stroke-width="${borderWidth}"/>` +
        `<path d="${slicePath(bigEnd, startAngle + 360)}" fill="var(--c2)" ` +
        `stroke="${borderColor}" stroke-width="${borderWidth}"/>`
      const leader = (angle, labelX, labelY, value, share) => {
        const [ex, ey] = point(angle, outerR)
        const elbowX = labelX + 42
        return `<polyline class="canvas-leader" points="` +
          `${ex.toFixed(1)},${ey.toFixed(1)} ${elbowX},${labelY + 4} ${labelX + 34},${labelY + 4}"/>` +
          `<text class="canvas-donut-label" font-size="${labelSize}" x="${labelX}" y="${labelY}">${value}</text>` +
          `<text class="canvas-donut-label" font-size="${labelSize}" x="${labelX}" y="${labelY + 14}">${pct(share)}</text>`
      }
      const dataLabels = showLabels
        ? leader(Math.min(bigEnd - 18, 115), cx - 112, 202, bigValue, bigPct) +
          leader(startAngle - smallPct * 1.8, cx - 112,
            second ? 18 : 54, smallValue, smallPct)
        : ""
      const legendSvg = showLegend && !legendBottom
        ? `<circle cx="244" cy="66" r="4.6" fill="var(--c1)"/>` +
          `<text class="canvas-donut-legend-text" font-size="${legendSize}" x="257" y="70">SIM</text>` +
          `<circle cx="244" cy="92" r="4.6" fill="var(--c2)"/>` +
          `<text class="canvas-donut-legend-text" font-size="${legendSize}" x="257" y="96">NÃO</text>`
        : ""
      wrap.innerHTML =
        '<div class="canvas-donut-wrap"><svg viewBox="0 0 380 220" preserveAspectRatio="xMidYMid meet">' +
        slicesSvg + dataLabels + legendSvg +
        "</svg></div>" +
        (showLegend && legendBottom ? legendHtml(["SIM", "NÃO"]) : "")
    } else if (kind === "column" || kind === "combo") {
      const fmt = fmtOf(item)
      const second = (kindIndex.get(item.id) || 0) % 2 === 1
      const groups = second
        ? [[48, 3, "GRUPO A"], [32, 4, "GRUPO B"]]
        : [[24, 2, "GRUPO A"], [20, 3, "GRUPO B"]]
      const maxValue = second ? 60 : 30
      const baseY = 182
      const plotH = 154
      const dataSize = svgPt(item, fmt.labels_size, 10)
      const axisSize = svgPt(item, fmt.axis_size, 10)
      const catSize = svgPt(item, fmt.cat_axis_size, 10)
      // Empilhada é uma coluna só com pedaços; agrupada é uma
      // coluna por série, lado a lado. Combinado ganha a linha
      // por cima das colunas.
      const stacked = /stacked/i.test(String(item.type || ""))
      let bars = ""
      groups.forEach(([a, b, name], g) => {
        const x = 88 + g * 152
        const hA = a / maxValue * plotH
        const hB = Math.max(b / maxValue * plotH, 3)
        bars += stacked
          ? `<rect x="${x + 10}" y="${baseY - hA}" width="44" height="${hA}" fill="var(--c1)"/>` +
            `<rect x="${x + 10}" y="${baseY - hA - hB}" width="44" height="${hB}" fill="var(--c2)"/>` +
            (fmt.labels_show === false ? "" :
              `<text class="canvas-data-label" font-size="${dataSize}" x="${x + 32}" y="${baseY - hA - hB - 6}" text-anchor="middle">${a + b}</text>`)
          : `<rect x="${x}" y="${baseY - hA}" width="30" height="${hA}" fill="var(--c1)"/>` +
            `<rect x="${x + 34}" y="${baseY - hB}" width="30" height="${hB}" fill="var(--c2)"/>` +
            (fmt.labels_show === false ? "" :
              `<text class="canvas-data-label" font-size="${dataSize}" x="${x + 15}" y="${baseY - hA - 6}" text-anchor="middle">${a}</text>` +
              `<text class="canvas-data-label" font-size="${dataSize}" x="${x + 49}" y="${baseY - hB - 6}" text-anchor="middle">${b}</text>`)
        bars +=
          `<text class="canvas-cat-label" font-size="${catSize}" x="${x + 32}" y="197" text-anchor="middle">${name}</text>` +
          `<text class="canvas-cat-label" font-size="${catSize}" x="${x + 32}" y="211" text-anchor="middle">CATEGORIA…</text>`
      })
      if (kind === "combo") {
        bars += '<polyline points="120,74 272,44" fill="none" ' +
          'stroke="var(--c2)" stroke-width="4" stroke-linejoin="round"/>' +
          '<circle cx="120" cy="74" r="5" fill="var(--c2)"/>' +
          '<circle cx="272" cy="44" r="5" fill="var(--c2)"/>'
      }
      const ticks = second ? [0, 20, 40] : [0, 10, 20]
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 216" preserveAspectRatio="none">' +
        ticks.map((v) => {
          const y = baseY - v / maxValue * plotH
          return (fmt.grid_show === false ? "" :
              `<line class="canvas-grid-line" x1="44" x2="368" y1="${y}" y2="${y}"/>`) +
            `<text class="canvas-axis-label" font-size="${axisSize}" x="38" y="${y + 4}" text-anchor="end">${v}</text>`
        }).join("") +
        bars + "</svg></div>" +
        (fmt.legend_show === false ? "" : legendHtml(["Série A", "Série B"]))
    } else if (kind === "bar") {
      const fmt = fmtOf(item)
      const dataSize = svgPt(item, fmt.labels_size, 10)
      const axisSize = svgPt(item, fmt.axis_size, 10)
      const catSize = svgPt(item, fmt.cat_axis_size, 10)
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 216" preserveAspectRatio="none">' +
        (fmt.grid_show === false ? "" : [48, 223].map((x) =>
          `<line class="canvas-grid-line" x1="${x}" x2="${x}" y1="22" y2="188"/>`).join("")) +
        `<text class="canvas-cat-label" font-size="${catSize}" x="40" y="113" text-anchor="end">0–3</text>` +
        (/stacked/i.test(String(item.type || ""))
          ? '<rect x="48" y="84" width="160" height="50" fill="var(--c1)"/>' +
            '<rect x="208" y="84" width="68" height="50" fill="var(--c2)"/>'
          : '<rect x="48" y="84" width="228" height="50" fill="var(--c1)"/>') +
        (fmt.labels_show === false ? "" :
          `<text class="canvas-data-label" font-size="${dataSize}" x="284" y="113">64</text>`) +
        [0, 50].map((v, i) =>
          `<text class="canvas-axis-label" font-size="${axisSize}" x="${48 + i * 175}" y="206" text-anchor="middle">${v}</text>`).join("") +
        "</svg></div>"
    } else if (kind === "line" || kind === "area" || kind === "scatter") {
      const fmt = fmtOf(item)
      const points = "52,128 110,92 168,108 226,58 284,76 360,38"
      // Área é a linha com o miolo pintado; dispersão é só ponto,
      // sem linha ligando.
      const seriesSvg = kind === "scatter"
        ? points.split(" ").map((pair) => {
            const [x, y] = pair.split(",")
            return `<circle cx="${x}" cy="${y}" r="6" fill="var(--c1)"/>`
          }).join("")
        : (kind === "area"
            ? `<polygon points="52,158 ${points} 360,158" fill="var(--c1)" opacity="0.32"/>`
            : "") +
          `<polyline points="${points}" fill="none" ` +
          'stroke="var(--c1)" stroke-width="4" stroke-linejoin="round"/>'
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 178" preserveAspectRatio="none">' +
        (fmt.grid_show === false ? "" : [30, 70, 110, 150].map((y) =>
          `<line class="canvas-grid-line" x1="44" x2="372" y1="${y}" y2="${y}"/>`).join("")) +
        seriesSvg + "</svg></div>" +
        (fmt.legend_show === false ? "" : legendHtml(["Série A"]))
    } else if (kind === "table") {
      wrap.innerHTML = '<div class="canvas-preview-rows">' +
        [92, 76, 84, 64, 72].map((w) => `<i style="width:${w}%"></i>`).join("") + "</div>"
    } else if (kind === "textbox") {
      const fmt = fmtOf(item)
      const body = document.createElement("div")
      body.className = "canvas-text-body"
      body.style.textAlign = String(fmt.text_align || "left").toLowerCase()
      const runs = Array.isArray(fmt.text_runs) && fmt.text_runs.length
        ? fmt.text_runs : [{ value: item.label }]
      for (const run of runs) {
        const span = document.createElement("span")
        span.textContent = run.value || ""
        if (run.color) span.style.color = run.color
        if (run.font) span.style.fontFamily = fontStack(run.font)
        if (run.size) span.style.fontSize = ptCqw(run.size, 14)
        if (run.italic) span.style.fontStyle = "italic"
        if (run.bold) span.style.fontWeight = "700"
        body.append(span)
      }
      wrap.append(body)
    } else if (kind === "shape") {
      const fmt = fmtOf(item)
      const body = document.createElement("div")
      body.className = "canvas-shape-body"
      const fill = fmt.shape_fill || "var(--c1)"
      const transparency = clamp(Number(fmt.shape_transparency) || 0, 0, 100)
      body.style.background = transparency > 0 && String(fill).startsWith("#")
        ? `color-mix(in srgb, ${fill} ${100 - transparency}%, transparent)`
        : fill
      const shapeHeightCqw = Math.min(Number(positions[item.id]?.height) || 60, Number(positions[item.id]?.width) || 60) / pageWidth * 100
      body.style.borderRadius = /oval|circle/i.test(String(fmt.shape_type || ""))
        ? "50%" : `${Math.min(1.25, shapeHeightCqw * 0.45).toFixed(3)}cqw`
      if (fmt.line_show && fmt.line_color) {
        body.style.border = `1px solid ${fmt.line_color}`
        body.style.boxSizing = "border-box"
      }
      wrap.append(body)
    } else if (kind === "button") {
      const fmt = fmtOf(item)
      const body = document.createElement("div")
      body.className = "canvas-button-body"
      body.textContent = fmt.obj_text || item.label
      body.style.background = fmt.fill_show === false
        ? "transparent" : (fmt.shape_fill || "var(--c1)")
      if (fmt.obj_text_color) body.style.color = fmt.obj_text_color
      if (fmt.obj_text_size) body.style.fontSize = ptCqw(fmt.obj_text_size, 12)
      if (fmt.obj_text_font) body.style.fontFamily = fontStack(fmt.obj_text_font)
      wrap.append(body)
    } else if (kind === "image") {
      const fmt = fmtOf(item)
      if (fmt.image_src) {
        const img = document.createElement("img")
        img.className = "canvas-image-img"
        img.alt = fmt.image_name || item.label || "Imagem"
        img.src = fmt.image_src
        img.draggable = false
        wrap.append(img)
      } else {
        wrap.innerHTML = '<div class="canvas-image-body">Imagem</div>'
      }
    } else {
      wrap.innerHTML = '<div class="canvas-preview-rows">' +
        [58, 86, 44].map((w) => `<i style="width:${w}%"></i>`).join("") + "</div>"
    }
    return wrap
  }
  const guideV = document.createElement("div")
  guideV.className = "canvas-guide vertical"
  const guideH = document.createElement("div")
  guideH.className = "canvas-guide horizontal"
  const renderPosition = (item) => {
    const node = nodes.get(item.id)
    const position = positions[item.id]
    if (!node || !position) return
    node.style.left = `${(position.x / pageWidth) * 100}%`
    node.style.top = `${(position.y / pageHeight) * 100}%`
    node.style.width = `${(position.width / pageWidth) * 100}%`
    node.style.height = `${(position.height / pageHeight) * 100}%`
    node.style.zIndex = item.id === selectedId
      ? "10000"
      : String(position.z ?? 0)
    // Formatação gravada no visual.json manda; sem ela, vale a paleta
    // do conceito (é o que o tema aplicaria no Power BI).
    const fmt = fmtOf(item)
    // Fundo da página muda só o fundo do palco: quadro nenhum ganha
    // cor nova por causa do desenho de fundo escolhido.
    const surface = fmt.background_show === false
      ? "transparent"
      : (fmt.background || palette.surface || "#FFFFFF")
    const transparency = clamp(Number(fmt.background_transparency) || 0, 0, 100)
    node.style.backgroundColor = transparency > 0 && surface !== "transparent"
      ? `color-mix(in srgb, ${surface} ${100 - transparency}%, transparent)`
      : surface
    node.style.color = palette.card_foreground || palette.foreground
    const ownSeries = Array.isArray(fmt.series_colors) ? fmt.series_colors : []
    node.style.setProperty("--c1", ownSeries[0] || seriesColors[0])
    node.style.setProperty("--c2", ownSeries[1] || seriesColors[1] || seriesColors[0])
    node.style.setProperty("--destaque", palette.accent || seriesColors[0])
    node.style.setProperty("--muted", palette.muted || palette.border_color || "#9db8d2")
    node.style.setProperty("--surface", palette.surface || "#FFFFFF")
    const titleColor = fmt.title_color || palette.title_color ||
      palette.card_foreground || "inherit"
    node.style.setProperty("--title",
      titleColor === "inherit" ? titleColor
        : `color-mix(in srgb, ${titleColor} 90%, ${palette.surface || "#fff"})`)
    node.style.setProperty("--border",
      fmt.border_show === false ? "transparent"
        : (fmt.border || palette.border_color || palette.muted || "#9db8d2"))
    // Forma do cartão igual à gravada: borda e canto no tamanho
    // do arquivo, sem teto da prévia e sem sombra inventada (o
    // BI não desenha sombra que não foi gravada).
    const isCard = kindOf(item) === "card"
    node.style.borderWidth = isCard
      ? `${((Number(fmt.border_width) || 1) * 100 / pageWidth).toFixed(3)}cqw`
      : `${clamp(Number(fmt.border_width) || 1, 1, 1.5)}px`
    const radius = Number(fmt.radius) > 0 ? Number(fmt.radius) : (palette.radius ?? 10)
    node.style.borderRadius = isCard
      ? `${(radius * 100 / pageWidth).toFixed(3)}cqw`
      : `min(${(radius * 100 / pageWidth).toFixed(3)}cqw, 0.72cqw)`
    if (isCard) node.style.boxShadow = "none"
    node.style.setProperty("--title-size", ptCqw(fmt.title_size, 13))
    const titleFont = fmt.title_font || palette.title_font || ""
    node.style.setProperty("--title-weight",
      /bold/i.test(titleFont) && !/semibold/i.test(titleFont) ? "700" : "600")
    // Rótulo do cartão é o título do quadro (10pt gravado); sem
    // título, é o rótulo interno. Um só, inteiro, sem corte.
    const cardLabelPt = Number(fmt.title_size) > 0
      ? Number(fmt.title_size)
      : (Number(fmt.card_label_size) > 0 ? Number(fmt.card_label_size) : 10)
    node.style.setProperty("--card-label-size",
      `${(Math.min(cardLabelPt, 11) * 133.33 / pageWidth).toFixed(3)}cqw`)
    const cardLabelColor = fmt.card_label_color || palette.card_muted
    if (cardLabelColor) node.style.setProperty("--card-label-color", cardLabelColor)
    if (fmt.accent_color) node.style.setProperty("--accent-color", fmt.accent_color)
    if (Number(fmt.accent_width) > 0) {
      node.style.setProperty("--accent-width",
        `${(Number(fmt.accent_width) * 100 / pageWidth).toFixed(3)}cqw`)
    }
    // Valor do cartão: MESMA conta que grava no arquivo
    // (_card_value_size): respiro fixo de 44px na altura e 52px
    // na largura. Tamanho gravado manda — se ele não cabe, a
    // prévia mostra grande e truncado igual ao BI, sem encolher
    // escondido e prometer o que o BI não entrega.
    const widthCqw = position.width / pageWidth * 100
    const heightCqw = position.height / pageWidth * 100
    const fittedPt = clamp(Math.min(
      (position.height - 44) / (1.333 * 1.12),
      (position.width - 52) / (10 * 0.52 * 1.333),
    ), 12, 32)
    const valuePt = Number(fmt.value_size) > 0
      ? Number(fmt.value_size) : Math.floor(fittedPt)
    node.style.setProperty("--value-size",
      `${(valuePt * 133.33 / pageWidth).toFixed(3)}cqw`)
    if (fmt.value_color) node.style.setProperty("--value-color", fmt.value_color)
    // Rótulo e valor encolhem com a altura do filtro para a caixa
    // caber inteira, como o BI faz, em vez de cortar embaixo.
    const filterLabelCqw = Math.min(
      (Number(fmt.filter_label_size) > 0 ? Number(fmt.filter_label_size) : 11) * 133.33 / pageWidth,
      heightCqw * 0.3,
    )
    node.style.setProperty("--filter-label-size", `${filterLabelCqw.toFixed(3)}cqw`)
    if (fmt.filter_label_color) {
      node.style.setProperty("--filter-label-color", fmt.filter_label_color)
    }
    const filterValueCqw = Math.min(
      (Number(fmt.filter_value_size) > 0 ? Number(fmt.filter_value_size) : 11) * 133.33 / pageWidth,
      heightCqw * 0.28,
    )
    node.style.setProperty("--filter-value-size", `${filterValueCqw.toFixed(3)}cqw`)
    if (fmt.filter_value_color) {
      node.style.setProperty("--filter-value-color", fmt.filter_value_color)
    }
    if (fmt.filter_box_background) {
      node.style.setProperty("--filter-box-background", fmt.filter_box_background)
    }
    if (fmt.filter_box_border) {
      node.style.setProperty("--filter-box-border", fmt.filter_box_border)
    }
    if (Number(fmt.filter_box_radius) > 0) {
      node.style.setProperty("--filter-box-radius",
        `min(${(Number(fmt.filter_box_radius) * 100 / pageWidth).toFixed(3)}cqw, 0.6cqw)`)
    }
    if (fmt.filter_pill_background) {
      node.style.setProperty("--filter-pill-background", fmt.filter_pill_background)
    }
    if (fmt.filter_pill_color) {
      node.style.setProperty("--filter-pill-color", fmt.filter_pill_color)
    }
    if (Number(fmt.filter_pill_radius) > 0) {
      node.style.setProperty("--filter-pill-radius",
        `min(${(Number(fmt.filter_pill_radius) * 100 / pageWidth).toFixed(3)}cqw, 0.45cqw)`)
    }
    if (fmt.filter_arrow_color) {
      node.style.setProperty("--filter-arrow-color", fmt.filter_arrow_color)
    }
    node.style.setProperty("--legend-size", ptCqw(fmt.legend_size, 10))
    if (fmt.legend_color) node.style.setProperty("--legend-color", fmt.legend_color)
    if (fmt.labels_color) node.style.setProperty("--labels-color", fmt.labels_color)
    if (fmt.axis_color) node.style.setProperty("--axis-color", fmt.axis_color)
    if (fmt.cat_axis_color) node.style.setProperty("--cat-axis-color", fmt.cat_axis_color)
    if (fmt.grid_color) node.style.setProperty("--grid-color", fmt.grid_color)
    const labelNode = node.querySelector(".canvas-object-label")
    if (labelNode) {
      const kind = kindOf(item)
      // Cartão: rótulo em Segoe, como gravado (sem serifa herdada
      // do título de gráfico).
      const stack = kind === "card"
        ? fontStack("Segoe UI Semibold") : fontStack(titleFont)
      if (stack) labelNode.style.fontFamily = stack
      if (fmt.title_align) labelNode.style.textAlign = String(fmt.title_align).toLowerCase()
      labelNode.hidden = kind === "textbox" || kind === "button" || kind === "shape" || kind === "image" ||
        (kind === "card"
          ? (fmt.title_show === false && fmt.card_label_show === false)
          : fmt.title_show === false)
    }
    const valueNode = node.querySelector(".canvas-card-value")
    if (valueNode) {
      valueNode.style.fontFamily =
        fontStack(fmt.value_font || palette.number_font || "Segoe UI Bold")
      valueNode.style.fontWeight = "700"
    }
    const accentNode = node.querySelector(".canvas-card-accent")
    if (accentNode) {
      accentNode.hidden = fmt.accent_show === false
      // Barrinha onde está gravada: se o arquivo diz Top, a prévia
      // mostra a faixa no topo igual ao BI, não a esquerda bonita.
      const pos = String(fmt.accent_position || "Left").toLowerCase()
      const aw = `${((Number(fmt.accent_width) || 4) * 100 / pageWidth).toFixed(3)}cqw`
      accentNode.style.cssText = ""
      if (pos === "top" || pos === "bottom") {
        accentNode.style.left = "0.625cqw"
        accentNode.style.right = "0.625cqw"
        accentNode.style.width = "auto"
        accentNode.style.height = aw
        if (pos === "top") accentNode.style.top = "1.25cqw"
        else accentNode.style.bottom = "0.21cqw"
      } else if (pos === "right") {
        accentNode.style.left = "auto"
        accentNode.style.right = "1.04cqw"
      }
    }
    // Cartão/filtro baixo não é "objeto pequeno": só encolhe de verdade
    // quem é estreito e baixo ao mesmo tempo.
    node.classList.toggle("tiny", position.height < 90 && position.width < 200)
    node.classList.toggle("selected", item.id === selectedId)
    node.classList.toggle("multi-selected", selectedIds.includes(item.id) && item.id !== selectedId)
    const badge = node.querySelector(".canvas-object-selected")
    if (badge) badge.hidden = item.id !== selectedId
  }

  stage.replaceChildren()
  stage.append(heading, guideV, guideH)
  for (const item of data.objects) {
    const node = document.createElement("div")
    const kind = kindOf(item)
    node.className = "canvas-object " + kind +
      (["pie", "donut", "column", "combo", "bar", "line", "area", "scatter", "table"].includes(kind) ? " chart" : "")
    node.setAttribute("role", "group")
    node.setAttribute("tabindex", "0")
    node.setAttribute("aria-label", `${item.label}, ${item.type}`)
    node.title = `${item.label} · ${item.type}`

    const label = document.createElement("span")
    label.className = "canvas-object-label"
    if (kind === "card") {
      const name = document.createElement("span")
      name.className = "canvas-card-name"
      name.textContent = item.label
      label.append(name)
    } else {
      label.textContent = item.label
    }
    if (kind === "textbox" || kind === "button" || kind === "shape" || kind === "image") label.hidden = true
    const badge = document.createElement("span")
    badge.className = "canvas-object-selected"
    badge.textContent = "✓"
    badge.title = "Selecionado"
    const handle = document.createElement("span")
    handle.className = "canvas-resize-handle"
    handle.setAttribute("aria-hidden", "true")
    if (kind === "card") {
      const accent = document.createElement("span")
      accent.className = "canvas-card-accent"
      node.append(accent)
    }
    node.append(label, badge, previewFor(item), handle)
    nodes.set(item.id, node)
    stage.append(node)

    let drag = null
    node.onpointerdown = (event) => {
      if (event.button !== 0) return
      event.preventDefault()
      event.stopPropagation()
      if (event.ctrlKey || event.metaKey) {
        selectedIds = selectedIds.includes(item.id)
          ? selectedIds.filter((id) => id !== item.id)
          : [...selectedIds, item.id]
      } else if (!selectedIds.includes(item.id)) {
        selectedIds = [item.id]
      }
      selectedId = item.id
      for (const candidate of data.objects) renderPosition(candidate)
      const start = { ...positions[item.id] }
      drag = {
        pointerId: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        start,
        resizing: event.target === handle,
        moved: false,
      }
      node.setPointerCapture(event.pointerId)
    }
    node.onpointermove = (event) => {
      if (!drag || drag.pointerId !== event.pointerId) return
      const bounds = stage.getBoundingClientRect()
      const dx = (event.clientX - drag.startX) * pageWidth / bounds.width
      const dy = (event.clientY - drag.startY) * pageHeight / bounds.height
      if (Math.abs(dx) + Math.abs(dy) > 1) drag.moved = true
      if (drag.resizing) {
        positions[item.id] = {
          ...drag.start,
          width: Math.max(1, Math.round(drag.start.width + dx)),
          height: Math.max(1, Math.round(drag.start.height + dy)),
        }
      } else {
        let nextX = clamp(Math.round(drag.start.x + dx), -drag.start.width + 40, pageWidth - 40)
        let nextY = clamp(Math.round(drag.start.y + dy), -drag.start.height + 40, pageHeight - 40)
        const snap = 8
        const linesX = [0, pageWidth / 2, pageWidth]
        const linesY = [0, pageHeight / 2, pageHeight]
        for (const other of data.objects) {
          if (other.id === item.id) continue
          const p = positions[other.id]
          if (!p) continue
          linesX.push(p.x, p.x + p.width / 2, p.x + p.width)
          linesY.push(p.y, p.y + p.height / 2, p.y + p.height)
        }
        let guideX = null
        let guideY = null
        for (const line of linesX) {
          for (const edge of [nextX, nextX + drag.start.width / 2, nextX + drag.start.width]) {
            if (Math.abs(edge - line) <= snap) {
              nextX = clamp(Math.round(nextX + (line - edge)), -drag.start.width + 40, pageWidth - 40)
              guideX = line
              break
            }
          }
          if (guideX !== null) break
        }
        for (const line of linesY) {
          for (const edge of [nextY, nextY + drag.start.height / 2, nextY + drag.start.height]) {
            if (Math.abs(edge - line) <= snap) {
              nextY = clamp(Math.round(nextY + (line - edge)), -drag.start.height + 40, pageHeight - 40)
              guideY = line
              break
            }
          }
          if (guideY !== null) break
        }
        guideV.style.display = guideX === null ? "none" : "block"
        if (guideX !== null) guideV.style.left = `${(guideX / pageWidth) * 100}%`
        guideH.style.display = guideY === null ? "none" : "block"
        if (guideY !== null) guideH.style.top = `${(guideY / pageHeight) * 100}%`
        positions[item.id] = { ...drag.start, x: nextX, y: nextY }
      }
      renderPosition(item)
    }
    node.onpointerup = (event) => {
      if (!drag || drag.pointerId !== event.pointerId) return
      drag = null
      guideV.style.display = "none"
      guideH.style.display = "none"
      setStateValue("editor_state", {
        selected_id: selectedId,
        selected_ids: selectedIds,
        positions,
      })
    }
    node.onpointercancel = () => {
      drag = null
      guideV.style.display = "none"
      guideH.style.display = "none"
    }
    node.onkeydown = (event) => {
      const moves = {
        ArrowLeft: [-1, 0],
        ArrowRight: [1, 0],
        ArrowUp: [0, -1],
        ArrowDown: [0, 1],
      }
      const movement = moves[event.key]
      if (!movement) return
      event.preventDefault()
      selectedId = item.id
      const step = event.shiftKey ? 10 : 1
      const current = positions[item.id]
      if (event.shiftKey) {
        positions[item.id] = {
          ...current,
          width: Math.max(1, current.width + movement[0] * step),
          height: Math.max(1, current.height + movement[1] * step),
        }
      } else {
        positions[item.id] = {
          ...current,
          x: clamp(current.x + movement[0] * step, -current.width + 40, pageWidth - 40),
          y: clamp(current.y + movement[1] * step, -current.height + 40, pageHeight - 40),
        }
      }
      for (const candidate of data.objects) renderPosition(candidate)
      setStateValue("editor_state", {
        selected_id: selectedId,
        selected_ids: selectedIds,
        positions,
      })
    }
  }
  for (const item of data.objects) renderPosition(item)
}
"""

_LAYOUT_CANVAS = st.components.v2.component(
    "layout_bi_studio.canvas",
    html=_HTML,
    css=_CSS,
    js=_JS,
)


def layout_canvas(
    *,
    page_title: str,
    page_width: int,
    page_height: int,
    objects: list[dict[str, Any]],
    palette: dict[str, Any],
    pattern: str,
    key: str,
    page_background: dict[str, Any] | None = None,
    on_editor_state_change: Callable[[], None],
) -> Any:
    state = st.session_state.get(key, {})
    editor_state = state.get("editor_state", {}) if isinstance(state, dict) else {}
    return _LAYOUT_CANVAS(
        key=key,
        data={
            "page_title": page_title,
            "page_width": page_width,
            "page_height": page_height,
            "objects": objects,
            "palette": palette,
            "pattern": pattern,
            "page_background": page_background or {},
            "editor_state": editor_state,
        },
        on_editor_state_change=on_editor_state_change,
    )
