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
  font-family: var(--st-font, "Segoe UI", sans-serif);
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
  padding: 0.85cqw 0.95cqw 0.7cqw;
  border: 1px solid; cursor: move; touch-action: none; user-select: none;
  box-shadow: 0 2px 10px rgba(30,60,90,.10);
}
.canvas-object-label {
  overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical;
  -webkit-line-clamp: 2; font-size: 0.92cqw; font-weight: 600;
  line-height: 1.25; text-overflow: ellipsis; flex: none;
}
.canvas-object.chart .canvas-object-label,
.canvas-object.filter .canvas-object-label { text-align: center; }
.canvas-object.card .canvas-object-label {
  font-size: 0.78cqw; font-weight: 500; opacity: .78; -webkit-line-clamp: 1;
}
.canvas-object-preview {
  flex: 1; min-height: 0; margin-top: 0.45cqw; position: relative;
  pointer-events: none; display: flex; flex-direction: column;
}
.canvas-card-value {
  font-size: 1.65cqw; font-weight: 650; line-height: 1.15; margin-top: auto;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.canvas-filter-box {
  margin-top: auto; display: flex; align-items: center; justify-content: space-between;
  gap: .5cqw; border: 1px solid var(--muted, #9db8d2); border-radius: .45cqw;
  padding: .38cqw .6cqw; font-size: .82cqw; background: rgba(255,255,255,.55);
}
.canvas-filter-box b { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.canvas-filter-box span { opacity: .65; flex: none; }
.canvas-legend {
  display: flex; gap: 1cqw; justify-content: center; flex: none;
  font-size: .72cqw; opacity: .85; padding-top: .35cqw;
}
.canvas-legend i {
  display: inline-block; width: .62cqw; height: .62cqw; border-radius: 50%;
  margin-right: .3cqw; vertical-align: -0.05cqw;
}
.canvas-plot { flex: 1; min-height: 0; position: relative; }
.canvas-plot svg { width: 100%; height: 100%; display: block; }
.canvas-axis-label { font-size: 13px; fill: currentColor; opacity: .62; }
.canvas-grid-line { stroke: currentColor; opacity: .14; stroke-width: 1; }
.canvas-donut-wrap {
  flex: 1; min-height: 0; display: flex; align-items: center;
  justify-content: center; gap: 1.2cqw;
}
.canvas-preview-donut {
  height: 92%; max-height: 11cqw; aspect-ratio: 1; border-radius: 50%; flex: none;
  background: conic-gradient(var(--c1) 0 72%, var(--c2) 72% 100%);
  -webkit-mask: radial-gradient(circle, transparent 55%, #000 56%);
          mask: radial-gradient(circle, transparent 55%, #000 56%);
}
.canvas-donut-legend { font-size: .72cqw; line-height: 1.9; opacity: .9; white-space: nowrap; }
.canvas-donut-legend i {
  display: inline-block; width: .62cqw; height: .62cqw; border-radius: 50%;
  margin-right: .35cqw;
}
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
.canvas-object.tiny .canvas-legend,
.canvas-object.tiny .canvas-donut-legend { display: none; }
.canvas-object.tiny .canvas-object-label { font-size: .8cqw; -webkit-line-clamp: 1; }
.canvas-object.tiny .canvas-card-value { font-size: 1.25cqw; }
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
  padding: .08cqw .45cqw; border-radius: 999px;
  background: var(--destaque, var(--c1)); color: #fff;
  font-size: .58cqw; font-weight: 650; pointer-events: none;
}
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
  const exampleFor = (item) =>
    exampleValues[Math.max(data.objects.indexOf(item), 0) % exampleValues.length]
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
      wrap.innerHTML = '<div class="canvas-filter-box"><b>Selecionar</b><span>▾</span></div>'
    } else if (kind === "donut") {
      wrap.innerHTML =
        '<div class="canvas-donut-wrap"><div class="canvas-preview-donut"></div>' +
        '<div class="canvas-donut-legend">' +
        '<div><i style="background:var(--c1)"></i>Categoria A · 72%</div>' +
        '<div><i style="background:var(--c2)"></i>Categoria B · 28%</div></div></div>'
    } else if (kind === "column") {
      const groups = [[86, 30], [64, 18], [92, 42], [55, 24]]
      let bars = ""
      groups.forEach(([a, b], g) => {
        const x = 52 + g * 78
        bars += `<rect x="${x}" y="${150 - a * 1.35}" width="26" height="${a * 1.35}" fill="var(--c1)"/>` +
          `<rect x="${x + 28}" y="${150 - b * 1.35}" width="26" height="${b * 1.35}" fill="var(--c2)"/>` +
          `<text class="canvas-axis-label" x="${x + 27}" y="168" text-anchor="middle">Cat. ${g + 1}</text>`
      })
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 178" preserveAspectRatio="none">' +
        [30, 70, 110, 150].map((y) =>
          `<line class="canvas-grid-line" x1="44" x2="372" y1="${y}" y2="${y}"/>`).join("") +
        [0, 25, 50, 75].map((v, i) =>
          `<text class="canvas-axis-label" x="38" y="${154 - i * 40}" text-anchor="end">${v}</text>`).join("") +
        bars + "</svg></div>" + legendHtml(["Série A", "Série B"])
    } else if (kind === "bar") {
      const values = [88, 57, 71, 39]
      let bars = ""
      values.forEach((v, i) => {
        const y = 14 + i * 40
        bars += `<text class="canvas-axis-label" x="58" y="${y + 17}" text-anchor="end">Cat. ${i + 1}</text>` +
          `<rect x="66" y="${y}" width="${v * 2.65}" height="24" fill="var(--c1)"/>` +
          `<text class="canvas-axis-label" x="${74 + v * 2.65}" y="${y + 17}">${v}</text>`
      })
      wrap.innerHTML = '<div class="canvas-plot"><svg viewBox="0 0 380 178" preserveAspectRatio="none">' +
        [66, 150, 234, 318].map((x) =>
          `<line class="canvas-grid-line" x1="${x}" x2="${x}" y1="6" y2="162"/>`).join("") +
        bars +
        [0, 25, 50, 75].map((v, i) =>
          `<text class="canvas-axis-label" x="${66 + i * 84}" y="176" text-anchor="middle">${v}</text>`).join("") +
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
    node.style.borderColor =
      item.id === selectedId
        ? (palette.accent || seriesColors[0])
        : (palette.border_color || palette.muted)
    node.style.borderRadius = `${palette.radius ?? 12}px`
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
  stage.append(guideV, guideH)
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
    label.textContent = item.label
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
