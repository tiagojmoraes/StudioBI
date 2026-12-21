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
    use a alça no canto para redimensionar.
    Ctrl/Cmd + clique seleciona vários · setas movem; Shift + seta redimensiona.
  </p>
</section>
"""

_CSS = """
.layout-canvas-root {
  color: var(--st-text-color);
  font-family: var(--st-font, sans-serif);
}
.canvas-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 1rem;
  margin-bottom: 0.6rem;
  font-size: 0.9rem;
}
.canvas-size,
.canvas-help {
  color: var(--st-text-color);
  opacity: 0.72;
  font-size: 0.78rem;
}
.canvas-viewport {
  width: 100%;
  overflow: auto;
  border: 1px solid var(--st-border-color);
  border-radius: 0.75rem;
  background: var(--st-secondary-background-color);
}
.canvas-stage {
  position: relative;
  width: 100%;
  min-width: 520px;
  overflow: hidden;
  touch-action: none;
  user-select: none;
}
.canvas-object {
  position: absolute;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  gap: 0.2rem;
  box-sizing: border-box;
  overflow: hidden;
  padding: 0.7rem 0.8rem 0.55rem;
  border: 2px solid;
  border-radius: 0.8rem;
  cursor: move;
  touch-action: none;
  user-select: none;
  box-shadow: 0 8px 24px rgba(0,0,0,.38);
}
.canvas-object::before {
  content: "";
  position: absolute; left: 0; right: 0; top: 0; height: 5px;
  background: linear-gradient(90deg, var(--accent, #00F5FF), transparent 85%);
  box-shadow: 0 0 12px var(--accent, #00F5FF);
  pointer-events: none;
}
.canvas-object-preview {
  flex: 1; min-height: 0; margin-top: 0.35rem; position: relative; opacity: .92;
  pointer-events: none;
}
.canvas-preview-bars { display: flex; align-items: flex-end; gap: 7%; height: 100%; padding: 0 4%; }
.canvas-preview-bars i {
  flex: 1; border-radius: 4px 4px 0 0; opacity: .82;
  background: linear-gradient(180deg, var(--accent, #00F5FF), transparent 135%);
  box-shadow: 0 0 10px var(--accent, #00F5FF);
}
.canvas-preview-line { width: 100%; height: 100%; }
.canvas-preview-donut {
  width: min(62%, 9rem); aspect-ratio: 1; margin: 0 auto; border-radius: 50%;
  background: conic-gradient(var(--c1,#00F5FF) 0 42%, var(--c2,#FF2BD6) 42% 68%, var(--c3,#A855F7) 68% 86%, var(--c4,#2A3358) 86% 100%);
  -webkit-mask: radial-gradient(circle, transparent 54%, #000 55%);
          mask: radial-gradient(circle, transparent 54%, #000 55%);
}
.canvas-preview-rows i {
  display: block; height: 0.62rem; margin: 0.45rem 0; border-radius: 999px;
  background: linear-gradient(90deg, var(--accent,#00F5FF), rgba(255,255,255,.14));
}
.canvas-preview-pills { display: flex; flex-wrap: wrap; gap: .4rem; }
.canvas-preview-pills i {
  width: 3.4rem; height: 1.15rem; border-radius: 999px;
  border: 1px solid var(--accent,#00F5FF); background: rgba(0,245,255,.12);
}
.canvas-preview-skeleton i {
  display: block; height: 0.7rem; margin: 0.5rem 0; border-radius: 999px;
  background: rgba(255,255,255,.16);
}
.canvas-object.compact .canvas-object-preview { display: none; }
.canvas-object.compact { gap: 0.1rem; padding-top: 0.55rem; }
.canvas-object-meta {
  font-size: 0.68rem; opacity: 0.72; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; pointer-events: none;
}
.canvas-guide {
  position: absolute; z-index: 20000; pointer-events: none; display: none;
}
.canvas-guide.vertical {
  top: 0; bottom: 0; width: 0; border-left: 2px dashed #FF2BD6;
  filter: drop-shadow(0 0 5px #FF2BD6);
}
.canvas-guide.horizontal {
  left: 0; right: 0; height: 0; border-top: 2px dashed #FF2BD6;
  filter: drop-shadow(0 0 5px #FF2BD6);
}
.canvas-object:focus-visible {
  outline: 3px solid var(--st-primary-color);
  outline-offset: 2px;
}
.canvas-object.selected {
  box-shadow: 0 0 0 2px var(--destaque, var(--accent, #00F5FF)),
    0 0 22px var(--destaque, var(--accent, #00F5FF)),
    0 10px 28px rgba(0,0,0,.45);
}
.canvas-object.multi-selected {
  box-shadow: 0 0 0 2px var(--st-primary-color), 0 0 16px color-mix(in srgb, var(--st-primary-color) 48%, transparent);
}
.canvas-object.selected::after {
  content: "";
  position: absolute;
  inset: 0.25rem;
  border: 1px solid color-mix(in srgb, var(--st-primary-color) 55%, transparent);
  border-radius: 0.35rem;
  pointer-events: none;
}
.canvas-object-label {
  overflow: hidden;
  font-size: clamp(0.65rem, 1.1vw, 0.9rem);
  font-weight: 650;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.canvas-object-type {
  overflow: hidden;
  font-size: clamp(0.58rem, 0.9vw, 0.76rem);
  opacity: 0.76;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.canvas-object-selected {
  width: fit-content;
  margin-top: 0.1rem;
  padding: 0.05rem 0.35rem;
  border-radius: 999px;
  background: var(--st-primary-color);
  color: var(--st-background-color);
  font-size: 0.62rem;
  font-weight: 650;
}
.canvas-resize-handle {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 1rem;
  height: 1rem;
  border: 0;
  border-top: 2px solid currentColor;
  border-left: 2px solid currentColor;
  border-radius: 0.25rem 0 0 0;
  background: var(--st-primary-color);
  cursor: nwse-resize;
}
.canvas-help {
  margin: 0.5rem 0 0;
  line-height: 1.5;
}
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
  const typeLabels = {
    card: "Cartão KPI", slicer: "Filtro",
    clusteredColumnChart: "Gráfico de colunas", barChart: "Gráfico de barras",
    lineChart: "Gráfico de linhas", areaChart: "Gráfico de área",
    donutChart: "Gráfico de rosca", pieChart: "Gráfico de pizza",
    tableEx: "Tabela", pivotTable: "Matriz", map: "Mapa",
    filledMap: "Mapa preenchido", gauge: "Medidor", funnel: "Funil",
    textbox: "Caixa de texto", image: "Imagem", shape: "Forma",
    actionButton: "Botão",
  }
  const accentFor = (item) => {
    const colors = Array.isArray(palette.colors) && palette.colors.length
      ? palette.colors : [palette.accent]
    const index = Math.max(data.objects.indexOf(item), 0)
    return colors[index % colors.length]
  }
  const previewFor = (item) => {
    const wrap = document.createElement("div")
    wrap.className = "canvas-object-preview"
    const type = String(item.type || "")
    if (/column|bar/i.test(type)) {
      wrap.innerHTML = '<div class="canvas-preview-bars">' +
        [42, 68, 52, 86, 63, 95].map((h) => `<i style="height:${h}%"></i>`).join("") + "</div>"
    } else if (/line|area/i.test(type)) {
      wrap.innerHTML =
        '<svg class="canvas-preview-line" viewBox="0 0 300 120" preserveAspectRatio="none">' +
        '<polyline points="0,95 45,70 90,82 135,45 180,58 225,28 300,38" fill="none" ' +
        'stroke="var(--accent)" stroke-width="5" stroke-linejoin="round"/></svg>'
    } else if (/donut|pie/i.test(type)) {
      wrap.innerHTML = '<div class="canvas-preview-donut"></div>'
    } else if (/table|matrix|pivot/i.test(type)) {
      wrap.innerHTML = '<div class="canvas-preview-rows">' +
        [92, 76, 84, 64, 72].map((w) => `<i style="width:${w}%"></i>`).join("") + "</div>"
    } else if (item.kind === "filter" || /slicer/i.test(type)) {
      wrap.innerHTML = '<div class="canvas-preview-pills"><i></i><i></i><i></i></div>'
    } else {
      wrap.innerHTML = '<div class="canvas-preview-skeleton">' +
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
    node.style.setProperty("--accent", accentFor(item))
    node.style.setProperty("--destaque", palette.accent || accentFor(item))
    const series = Array.isArray(palette.colors) && palette.colors.length
      ? palette.colors : [palette.accent]
    series.slice(0, 4).forEach((color, i) =>
      node.style.setProperty(`--c${i + 1}`, color))
    node.style.borderColor =
      item.id === selectedId
        ? (palette.accent || accentFor(item))
        : (palette.border_color || palette.muted)
    node.style.borderRadius = `${palette.radius ?? 12}px`
    const labelNode = node.querySelector(".canvas-object-label")
    if (labelNode && palette.title_font) {
      labelNode.style.fontFamily =
        `"${palette.title_font}", Georgia, "Segoe UI", sans-serif`
    }
    const meta = node.querySelector(".canvas-object-meta")
    if (meta) {
      meta.textContent =
        `X ${Math.round(position.x)} · Y ${Math.round(position.y)} · ` +
        `${Math.round(position.width)} × ${Math.round(position.height)} px`
    }
    node.classList.toggle("compact", position.height < 150)
    node.classList.toggle("selected", item.id === selectedId)
    node.classList.toggle("multi-selected", selectedIds.includes(item.id) && item.id !== selectedId)
    const badge = node.querySelector(".canvas-object-selected")
    if (badge) badge.hidden = item.id !== selectedId
  }

  stage.replaceChildren()
  stage.append(guideV, guideH)
  for (const item of data.objects) {
    const node = document.createElement("div")
    node.className = "canvas-object"
    node.setAttribute("role", "group")
    node.setAttribute("tabindex", "0")
    node.setAttribute("aria-label", `${item.label}, ${item.type}`)
    node.title = `${item.label} · ${item.type}`

    const label = document.createElement("span")
    label.className = "canvas-object-label"
    label.textContent = item.label
    const type = document.createElement("span")
    type.className = "canvas-object-type"
    type.textContent = typeLabels[item.type] || item.type
    const badge = document.createElement("span")
    badge.className = "canvas-object-selected"
    badge.textContent = "Selecionado"
    const meta = document.createElement("span")
    meta.className = "canvas-object-meta"
    const handle = document.createElement("span")
    handle.className = "canvas-resize-handle"
    handle.setAttribute("aria-hidden", "true")
    node.append(label, type, badge, previewFor(item), meta, handle)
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
