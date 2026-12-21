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
  font-family: "Segoe UI", "Segoe UI Variable", -apple-system, Arial, sans-serif;
}
.canvas-page-heading {
  position: absolute; left: 1.25cqw; top: 1.05cqw; z-index: 0;
  font-size: 1.12cqw; font-weight: 650; letter-spacing: .01em;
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
  padding: 0.52cqw 0.68cqw 0.45cqw;
  border: 1px solid; cursor: move; touch-action: none; user-select: none;
  box-shadow: 0 1px 5px rgba(30,60,90,.10), 0 0 0 1px rgba(255,255,255,.25) inset;
}
.canvas-object-label {
  overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical;
  -webkit-line-clamp: 2; font-size: 0.73cqw; font-weight: 600;
  line-height: 1.22; text-overflow: ellipsis; flex: none; color: var(--title, inherit);
}
.canvas-object.chart .canvas-object-label,
.canvas-object.filter .canvas-object-label { text-align: center; }
.canvas-object.filter .canvas-object-label {
  font-size: 0.68cqw; font-weight: 600; -webkit-line-clamp: 1;
}
.canvas-object.card .canvas-object-label {
  display: flex; align-items: center; gap: .34cqw;
  font-size: 0.66cqw; font-weight: 500; opacity: .82; -webkit-line-clamp: 1;
}
.canvas-card-icon { flex: none; font-size: .72cqw; line-height: 1; }
.canvas-card-name {
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.canvas-object-preview {
  flex: 1; min-height: 0; margin-top: 0.22cqw; position: relative;
  pointer-events: none; display: flex; flex-direction: column;
}
.canvas-object.card .canvas-object-preview { margin-top: 0.3cqw; }
.canvas-card-value {
  font-size: 1.28cqw; font-weight: 600; line-height: 1.12; letter-spacing: -.01em;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.canvas-filter-box {
  margin-top: .12cqw; display: flex; align-items: center; justify-content: space-between;
  gap: .5cqw; border: 1px solid var(--muted, #9db8d2); border-radius: .34cqw;
  padding: .3cqw .5cqw; font-size: .68cqw; line-height: 1.25;
  background: color-mix(in srgb, var(--surface, #fff) 55%, #fff);
  box-shadow: 0 1px 2px rgba(30,60,90,.06) inset;
}
.canvas-filter-box b { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.canvas-filter-box span { opacity: .65; flex: none; }
.canvas-legend {
  display: flex; gap: 1.1cqw; justify-content: center; flex: none;
  font-size: .62cqw; opacity: .88; padding-top: .18cqw; line-height: 1.3;
}
.canvas-legend i {
  display: inline-block; width: .52cqw; height: .52cqw; border-radius: 50%;
  margin-right: .28cqw; vertical-align: -0.04cqw;
}
.canvas-plot { flex: 1; min-height: 0; position: relative; }
.canvas-plot svg { width: 100%; height: 100%; display: block; overflow: visible; }
.canvas-axis-label { font-size: 14px; fill: currentColor; opacity: .66; }
.canvas-data-label { font-size: 14px; fill: currentColor; opacity: .82; }
.canvas-cat-label { font-size: 13.5px; fill: currentColor; opacity: .72; }
.canvas-grid-line { stroke: currentColor; opacity: .13; stroke-width: 1; }
.canvas-donut-wrap { flex: 1; min-height: 0; position: relative; }
.canvas-donut-wrap svg { width: 100%; height: 100%; display: block; overflow: visible; }
.canvas-donut-label { font-size: 13.5px; fill: currentColor; opacity: .8; }
.canvas-donut-legend-text { font-size: 14px; fill: currentColor; opacity: .9; }
.canvas-leader { stroke: currentColor; opacity: .45; stroke-width: 1; fill: none; }
.canvas-preview-rows i {
  display: block; height: .55cqw; margin: .55cqw 0; border-radius: 999px;
  background: currentColor; opacity: .16;
}
.canvas-preview-rows i:first-child { opacity: .34; }
.canvas-text-body { font-size: .92cqw; line-height: 1.45; overflow: hidden; }
.canvas-shape-body { flex: 1; border-radius: .6cqw; background: var(--c1); opacity: .85; }
.canvas-button-body {
  margin: auto; padding: .55cqw 1.4cqw; border-radius: .5cqw;
  background: var(--c1); color: #fff; font-size: .85cqw; font-weight: 600;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 92%;
}
.canvas-image-body {
  flex: 1; display: flex; align-items: center; justify-content: center;
  border: 1px dashed var(--muted, #9db8d2); border-radius: .6cqw;
  font-size: .8cqw; opacity: .7;
}
.canvas-object.tiny .canvas-legend { display: none; }
.canvas-object.tiny .canvas-object-label { font-size: .66cqw; -webkit-line-clamp: 1; }
.canvas-object.tiny .canvas-card-value { font-size: 1.05cqw; }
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
  box-shadow: 0 0 0 2px var(--destaque, var(--c1)), 0 4px 16px rgba(30,60,90,.18);
}
.canvas-object.multi-selected {
  box-shadow: 0 0 0 2px var(--st-primary-color);
}
.canvas-object-selected {
  position: absolute; top: .35cqw; right: .35cqw; z-index: 5;
  width: .95cqw; height: .95cqw; padding: 0; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: var(--destaque, var(--c1)); color: #fff;
  font-size: .55cqw; font-weight: 650; pointer-events: none;
}
.canvas-object-selected[hidden] { display: none; }
.canvas-object.chart .canvas-object-label { padding: 0 .7cqw; }
.canvas-resize-handle {
  position: absolute; right: 0; bottom: 0; width: .85cqw; height: .85cqw;
  min-width: 10px; min-height: 10px; opacity: 0; transition: opacity .12s;
  background: linear-gradient(135deg, transparent 50%, var(--destaque, var(--c1)) 50%);
  border-bottom-right-radius: inherit; cursor: nwse-resize;
}
.canvas-object:hover .canvas-resize-handle,
.canvas-object.selected .canvas-resize-handle { opacity: .85; }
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
  stage.style.backgroundImage = "none"
  stage.style.backgroundRepeat = "no-repeat"
  if (data.pattern === "faixa_executiva") {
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
  } else {
    stage.style.backgroundSize = ""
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
  const exampleValues = ["41,20 Mi", "1,40 Mi", "6,74 Mil", "77,43 Mil", "6,98 Mi",
    "2,23 Mi", "4,21 Mi", "889,50 Mil", "12,28 Mi", "3,57 Mi", "980,10 Mil", "15,02 Mi"]
  const filterValues = ["+1", "AUG ×", "26 ×", "Todos ×", "Selecionar"]
  const cardIcons = ["▣", "◆", "●", "▲", "⬢", "■", "◈", "⬟", "✦"]
  const kindOf = (item) => {
    const type = String(item.type || "")
    if (item.kind === "filter" || /slicer/i.test(type)) return "filter"
    if (/card/i.test(type) || type === "kpi") return "card"
    if (/donut|pie/i.test(type)) return "donut"
    if (/bar/i.test(type) && !/column/i.test(type)) return "bar"
    if (/column/i.test(type)) return "column"
    if (/line|area|scatter/i.test(type)) return "line"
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
      const value = filterValues[(kindIndex.get(item.id) || 0) % filterValues.length]
      wrap.innerHTML =
        `<div class="canvas-filter-box"><b>${value}</b><span>▾</span></div>`
    } else if (kind === "donut") {
      const second = (kindIndex.get(item.id) || 0) % 2 === 1
      const bigPct = second ? 99.86 : 72.59
      const smallPct = second ? 0.14 : 27.41
      const bigValue = second ? "734" : "5,98 Mi"
      const smallValue = second ? "1" : "2,26 Mi"
      const r = 74
      const circumference = 2 * Math.PI * r
      const smallArc = Math.max(circumference * smallPct / 100, 3)
      wrap.innerHTML =
        '<div class="canvas-donut-wrap"><svg viewBox="0 0 380 224" preserveAspectRatio="xMidYMid meet">' +
        `<circle cx="128" cy="112" r="${r}" fill="none" stroke="var(--c1)" stroke-width="37"/>` +
        `<circle cx="128" cy="112" r="${r}" fill="none" stroke="var(--c2)" stroke-width="37" ` +
        `stroke-dasharray="${smallArc} ${circumference - smallArc}" ` +
        `transform="rotate(-90 128 112)"/>` +
        `<polyline class="canvas-leader" points="66,168 44,192 30,192"/>` +
        `<text class="canvas-donut-label" x="28" y="210">${bigValue} (${String(bigPct).replace(".", ",")}%)</text>` +
        `<polyline class="canvas-leader" points="104,26 88,12 74,12"/>` +
        `<text class="canvas-donut-label" x="20" y="14">${smallValue} (${String(smallPct).replace(".", ",")}%)</text>` +
        `<circle cx="252" cy="76" r="5.5" fill="var(--c1)"/>` +
        `<text class="canvas-donut-legend-text" x="266" y="81">NÃO</text>` +
        `<circle cx="252" cy="104" r="5.5" fill="var(--c2)"/>` +
        `<text class="canvas-donut-legend-text" x="266" y="109">SIM</text>` +
        "</svg></div>"
    } else if (kind === "column") {
      const second = (kindIndex.get(item.id) || 0) % 2 === 1
      const groups = second
        ? [[50, 2, "BAIXA"], [31, 3, "ALTA"]]
        : [[25, 2, "BAIXA"], [21, 2, "ALTA"]]
      const maxValue = second ? 60 : 30
      const baseY = 176
      const plotH = 142
      let bars = ""
      groups.forEach(([a, b, name], g) => {
        const x = 92 + g * 150
        const hA = a / maxValue * plotH
        const hB = Math.max(b / maxValue * plotH, 3)
        bars += `<rect x="${x}" y="${baseY - hA}" width="34" height="${hA}" fill="var(--c1)"/>` +
          `<rect x="${x + 37}" y="${baseY - hB}" width="34" height="${hB}" fill="var(--c2)"/>` +
          `<text class="canvas-data-label" x="${x + 17}" y="${baseY - hA - 7}" text-anchor="middle">${a}</text>` +
          `<text class="canvas-data-label" x="${x + 54}" y="${baseY - hB - 7}" text-anchor="middle">${b}</text>` +
          `<text class="canvas-cat-label" x="${x + 35}" y="194" text-anchor="middle">${name}</text>` +
          `<text class="canvas-cat-label" x="${x + 35}" y="210" text-anchor="middle">CONFIABILI…</text>`
      })
      const ticks = second ? [0, 20, 40] : [0, 10, 20]
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 216" preserveAspectRatio="none">' +
        ticks.map((v) => {
          const y = baseY - v / maxValue * plotH
          return `<line class="canvas-grid-line" x1="46" x2="368" y1="${y}" y2="${y}"/>` +
            `<text class="canvas-axis-label" x="40" y="${y + 5}" text-anchor="end">${v}</text>`
        }).join("") +
        bars + "</svg></div>" + legendHtml(["Aerea", "Maritimo"])
    } else if (kind === "bar") {
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 216" preserveAspectRatio="none">' +
        [46, 206].map((x) =>
          `<line class="canvas-grid-line" x1="${x}" x2="${x}" y1="18" y2="178"/>`).join("") +
        `<text class="canvas-cat-label" x="38" y="104" text-anchor="end">0-3</text>` +
        `<rect x="46" y="72" width="208" height="52" fill="var(--c1)"/>` +
        `<text class="canvas-data-label" x="262" y="104">65</text>` +
        [0, 50].map((v, i) =>
          `<text class="canvas-axis-label" x="${46 + i * 160}" y="198" text-anchor="middle">${v}</text>`).join("") +
        "</svg></div>"
    } else if (kind === "line") {
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 178" preserveAspectRatio="none">' +
        [30, 70, 110, 150].map((y) =>
          `<line class="canvas-grid-line" x1="44" x2="372" y1="${y}" y2="${y}"/>`).join("") +
        '<polyline points="52,128 110,92 168,108 226,58 284,76 360,38" fill="none" ' +
        'stroke="var(--c1)" stroke-width="4" stroke-linejoin="round"/></svg></div>' +
        legendHtml(["Série A"])
    } else if (kind === "table") {
      wrap.innerHTML = '<div class="canvas-preview-rows">' +
        [92, 76, 84, 64, 72].map((w) => `<i style="width:${w}%"></i>`).join("") + "</div>"
    } else if (kind === "textbox") {
      wrap.innerHTML = `<div class="canvas-text-body">${item.label}</div>`
    } else if (kind === "shape") {
      wrap.innerHTML = '<div class="canvas-shape-body"></div>'
    } else if (kind === "button") {
      wrap.innerHTML = `<div class="canvas-button-body">${item.label}</div>`
    } else if (kind === "image") {
      wrap.innerHTML = '<div class="canvas-image-body">Imagem</div>'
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
    node.style.backgroundColor =
      item.kind === "filter" && data.pattern === "faixa_executiva"
        ? palette.secondary
        : palette.surface
    node.style.color =
      item.kind === "filter" && data.pattern === "faixa_executiva"
        ? "#FFFFFF"
        : (palette.card_foreground || palette.foreground)
    node.style.setProperty("--c1", seriesColors[0])
    node.style.setProperty("--c2", seriesColors[1] || seriesColors[0])
    node.style.setProperty("--destaque", palette.accent || seriesColors[0])
    node.style.setProperty("--muted", palette.muted || palette.border_color || "#9db8d2")
    node.style.setProperty("--surface", palette.surface || "#FFFFFF")
    node.style.setProperty("--title", palette.title_color || palette.card_foreground || "inherit")
    node.style.borderColor =
      item.id === selectedId
        ? (palette.accent || seriesColors[0])
        : (palette.border_color || palette.muted)
    node.style.borderRadius = `min(${palette.radius ?? 10}px, 0.52cqw)`
    const labelNode = node.querySelector(".canvas-object-label")
    if (labelNode && palette.title_font) {
      labelNode.style.fontFamily =
        `"${palette.title_font}", Georgia, "Segoe UI", sans-serif`
    }
    node.classList.toggle("tiny", position.height < 170 || position.width < 230)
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
      (["donut", "column", "bar", "line", "table"].includes(kind) ? " chart" : "")
    node.setAttribute("role", "group")
    node.setAttribute("tabindex", "0")
    node.setAttribute("aria-label", `${item.label}, ${item.type}`)
    node.title = `${item.label} · ${item.type}`

    const label = document.createElement("span")
    label.className = "canvas-object-label"
    if (kind === "card") {
      const icon = document.createElement("span")
      icon.className = "canvas-card-icon"
      icon.textContent = cardIcons[(kindIndex.get(item.id) || 0) % cardIcons.length]
      icon.style.color = seriesColors[(kindIndex.get(item.id) || 0) % seriesColors.length]
      const name = document.createElement("span")
      name.className = "canvas-card-name"
      name.textContent = item.label
      label.append(icon, name)
    } else {
      label.textContent = item.label
    }
    if (kind === "textbox" || kind === "button" || kind === "shape") label.hidden = true
    const badge = document.createElement("span")
    badge.className = "canvas-object-selected"
    badge.textContent = "✓"
    badge.title = "Selecionado"
    const handle = document.createElement("span")
    handle.className = "canvas-resize-handle"
    handle.setAttribute("aria-hidden", "true")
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
        const maxWidth = pageWidth - drag.start.x
        const maxHeight = pageHeight - drag.start.y
        positions[item.id] = {
          ...drag.start,
          width: clamp(Math.round(drag.start.width + dx), 1, maxWidth),
          height: clamp(Math.round(drag.start.height + dy), 1, maxHeight),
        }
      } else {
        let nextX = clamp(Math.round(drag.start.x + dx), 0, pageWidth - drag.start.width)
        let nextY = clamp(Math.round(drag.start.y + dy), 0, pageHeight - drag.start.height)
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
              nextX = clamp(Math.round(nextX + (line - edge)), 0, pageWidth - drag.start.width)
              guideX = line
              break
            }
          }
          if (guideX !== null) break
        }
        for (const line of linesY) {
          for (const edge of [nextY, nextY + drag.start.height / 2, nextY + drag.start.height]) {
            if (Math.abs(edge - line) <= snap) {
              nextY = clamp(Math.round(nextY + (line - edge)), 0, pageHeight - drag.start.height)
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
        const maxWidth = pageWidth - current.x
        const maxHeight = pageHeight - current.y
        positions[item.id] = {
          ...current,
          width: clamp(current.width + movement[0] * step, 1, maxWidth),
          height: clamp(current.height + movement[1] * step, 1, maxHeight),
        }
      } else {
        positions[item.id] = {
          ...current,
          x: clamp(current.x + movement[0] * step, 0, pageWidth - current.width),
          y: clamp(current.y + movement[1] * step, 0, pageHeight - current.height),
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
            "editor_state": editor_state,
        },
        on_editor_state_change=on_editor_state_change,
    )
