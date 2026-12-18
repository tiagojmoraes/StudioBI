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
    Clique para selecionar · arraste para mover · use a alça no canto para redimensionar.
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
  padding: 0.55rem 0.7rem;
  border: 2px solid;
  border-radius: 0.55rem;
  cursor: move;
  touch-action: none;
  user-select: none;
  box-shadow: 0 2px 6px #00000012;
}
.canvas-object:focus-visible {
  outline: 3px solid var(--st-primary-color);
  outline-offset: 2px;
}
.canvas-object.selected {
  box-shadow: 0 0 0 2px var(--st-primary-color), 0 4px 12px #00000020;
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
  if (data.pattern === "faixa_executiva") {
    stage.style.backgroundImage =
      `linear-gradient(to bottom, ${palette.header} 0 7.3%, ` +
      `${palette.secondary} 7.3% 17.5%, ${palette.accent} 17.5% 18%, ` +
      `${palette.background} 18% 100%)`
  } else if (data.pattern === "grade_sutil") {
    stage.style.backgroundImage =
      "linear-gradient(#64748b14 1px, transparent 1px), " +
      "linear-gradient(90deg, #64748b14 1px, transparent 1px)"
    stage.style.backgroundSize = "24px 24px"
  } else if (data.pattern === "neon_grid") {
    stage.style.backgroundImage =
      "linear-gradient(#00F5FF22 1px, transparent 1px), " +
      "linear-gradient(90deg, #00F5FF22 1px, transparent 1px)"
    stage.style.backgroundSize = "32px 32px"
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
        : palette.foreground
    node.style.borderColor =
      item.id === selectedId ? palette.accent : palette.muted
    node.classList.toggle("selected", item.id === selectedId)
    node.classList.toggle("multi-selected", selectedIds.includes(item.id) && item.id !== selectedId)
    const badge = node.querySelector(".canvas-object-selected")
    if (badge) badge.hidden = item.id !== selectedId
  }

  stage.replaceChildren()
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
    type.textContent = item.type
    const badge = document.createElement("span")
    badge.className = "canvas-object-selected"
    badge.textContent = "Selecionado"
    const handle = document.createElement("span")
    handle.className = "canvas-resize-handle"
    handle.setAttribute("aria-hidden", "true")
    node.append(label, type, badge, handle)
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
        positions[item.id] = {
          ...drag.start,
          x: clamp(Math.round(drag.start.x + dx), 0, pageWidth - drag.start.width),
          y: clamp(Math.round(drag.start.y + dy), 0, pageHeight - drag.start.height),
        }
      }
      renderPosition(item)
    }
    node.onpointerup = (event) => {
      if (!drag || drag.pointerId !== event.pointerId) return
      drag = null
      setStateValue("editor_state", {
        selected_id: selectedId,
        selected_ids: selectedIds,
        positions,
      })
    }
    node.onpointercancel = () => {
      drag = null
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
