# Biller DevUI v2 — Animated Flow Graph Design Spec

## Goal

Replace the static call-log-only view with a two-zone layout: a live animated SVG graph pinned at the top showing real-time flow (supervisor → subagent → tool → back), with the existing scrollable call log preserved below it.

## Context

The v1 DevUI showed agent calls as sequential text rows (CALL ▶ / WORK ↳ / RETURN ◀). The complaint: it "still looks like sequential calling" — there's no visible sense of orchestration, hierarchy, or movement. The v2 adds a persistent animated graph that makes the supervisor→subagent→tool hierarchy spatially and kinetically obvious.

---

## Architecture

**Only `devui.html` is modified.** `devui.py` (the backend) is untouched. The graph is entirely a frontend rendering layer on top of the same polled event stream.

The content area splits into two permanent zones:

```
┌─────────────────────────────────────────────────────┐
│  HEADER (run controls, status)                       │
├─────────────────────────────────────────────────────┤
│  LIVE GRAPH  (~200px, fixed, never scrolls)         │
│  [SUP] → [UNB] [BAT] [SCR] → [fetch] [batch] [scrub]│
├─────────────────────────────────────────────────────┤
│  divider bar: elapsed time · active agent            │
├─────────────────────────────────────────────────────┤
│  CALL LOG  (scrollable, existing rows unchanged)    │
│  ▶ supervisor → unbilled_subagent                   │
│    ↳ fetch_unbilled_lines() → 42 lines              │
│  ◀ unbilled_subagent → supervisor                   │
│  …                                                   │
└─────────────────────────────────────────────────────┘
```

---

## Components

### 1. Live Graph Zone

A single `<svg>` element, ~200px tall, rendered once by `drawGraph()` on `DOMContentLoaded`.

**Three rows (Top-Down Tree layout):**
- Row 1: `SUP` node (center)
- Row 2: `UNB` · `BAT` · `SCR` nodes (evenly spaced)
- Row 3: `fetch` · `batch` · `scrub` tool boxes (below their parent subagent)

**Static elements (always present):**
- Grey edges connecting SUP→each subagent, and each subagent→its tool
- All nodes rendered at base opacity; inactive subagents/tools dimmed (opacity ~0.4)

**Dynamic elements (injected/removed at runtime):**
- Traveling particle `<circle>` + `<animateMotion>` on active edges
- Glow ring `<circle>` with `animate r` + `animate opacity` on active node
- Brief brightness flash on tool box when called

### 2. Divider Bar

A `<div>` between the two zones. Updates in real-time:
- Left: elapsed time counter (`⏱ 4.2s`)
- Center: active agent name (`● unbilled_subagent running…`) or idle state
- Right: event count (`7 events`)

Updates on each `renderEvent` call.

### 3. Call Log Zone (unchanged)

The existing `#call-flow` / `#cf-body` DOM and all `updateCallFlow()` logic is preserved exactly. New events still append rows in the same format. The log scrolls independently of the graph.

---

## Animation Behavior

### Particle System

**`fireParticle(fromId, toId, color)`**
- Looks up pre-computed SVG coordinates for `fromId` and `toId` nodes
- Creates a `<circle>` + `<animateMotion>` using an inline `<path>` `d` attribute
- Particle runs for 700ms then removes itself from the DOM
- Color: `#3b82f6` (blue) for calls, `#4ade80` (green) for returns

**`animQueue` + `drainQueue()`**
- All `fireParticle` calls push onto `animQueue` array
- `drainQueue()` pops and fires one at a time, scheduling next via `setTimeout(700)`
- Prevents simultaneous particles on overlapping edges (especially return hops)

### Node State

**`setNodeActive(agentName)`**
- Finds the subagent's `<circle>` by data attribute
- Appends a `<circle>` glow ring sibling with `animate r` (radius 14→20→14) and `animate opacity` (0.4→0→0.4), period 1.6s
- Stores reference in `activeGlowEl` — only one node is "active" at a time
- Called when supervisor dispatches to a subagent

**`setNodeIdle(agentName)`**
- Removes the glow ring element for that node
- Called when the subagent's return event is rendered

**`setAllIdle()`**
- Removes all glow rings — called when run completes or errors

### Event → Animation Mapping

Called from `renderEvent(ev)` alongside the existing `updateCallFlow(ev)` call:

| Condition | Actions |
|---|---|
| `ev.actor === 'supervisor'` AND `ev.toolName` in `SUBAGENTS` | `fireParticle(SUP, subagent, blue)` · `setNodeActive(subagent)` |
| `ev.actor` is a subagent name | `fireParticle(subagent, tool, blue)` · flash tool box |
| Tool return (subagent's `after_tool`) | `fireParticle(tool, subagent, green)` · queue `fireParticle(subagent, SUP, green)` · `setNodeIdle(subagent)` |
| `ev.toolName === 'submit_for_review'` | Flash `SUP` node gold for 800ms |
| Run completes / errors | `setAllIdle()` |

### Idle Pulse

While a run is active but no new events arrived in the last poll cycle, the currently active node maintains a slow dim pulse (opacity 0.15→0, period 3s). This signals "still running, waiting for next event." Implemented as a CSS animation class toggled on the glow ring element.

---

## Data Flow

```
poll /events  →  sorted by sequence  →  filter renderedSeqs
    │
    └─► renderEvent(ev)
            ├─► updateCallFlow(ev)      [existing — log rows]
            ├─► updateGraphAnimation(ev) [new — particles + glow]
            └─► updateDividerBar(ev)    [new — elapsed / active agent]
```

The `updateGraphAnimation(ev)` function is the single new entry point. It reads `ev.actor`, `ev.toolName`, and `ev.result` to determine which animation to fire.

---

## Node Coordinate Map

Pre-computed at `drawGraph()` time, stored in `GRAPH_COORDS`:

```javascript
const GRAPH_COORDS = {
  supervisor:         { x: cx,      y: row1Y },
  unbilled_subagent:  { x: col1X,   y: row2Y },
  batcher_subagent:   { x: col2X,   y: row2Y },
  scrubber_subagent:  { x: col3X,   y: row2Y },
  fetch_tool:         { x: col1X,   y: row3Y },
  batch_tool:         { x: col2X,   y: row3Y },
  scrub_tool:         { x: col3X,   y: row3Y },
};
```

Column positions and row heights are derived from the SVG viewport width (responsive). Updated on `window.resize`.

---

## Agent Name → Graph Node Mapping

Uses the existing `SUBAGENTS` constant:

```javascript
const AGENT_TO_NODE = {
  unbilled_subagent: 'unbilled_subagent',
  batcher_subagent:  'batcher_subagent',
  scrubber_subagent: 'scrubber_subagent',
};
const AGENT_TO_TOOL = {
  unbilled_subagent: 'fetch_tool',
  batcher_subagent:  'batch_tool',
  scrubber_subagent: 'scrub_tool',
};
```

---

## Error Handling

- If `GRAPH_COORDS` lookup fails for an unknown node name: log a console warning, skip the animation, do not throw
- Particle `<animateMotion>` failures (malformed path): caught silently, particle removed immediately
- Run error event: calls `setAllIdle()`, graph returns to base state

---

## What Is Not Changing

- `devui.py` — no changes
- `devui.html` polling logic, `renderEvent`, `updateCallFlow`, log row CSS
- `tests/test_devui.py` — no new tests needed (graph is pure DOM/SVG, not server-side)
- All existing event rendering behavior

---

## Success Criteria

1. When a run starts, the graph shows the SUP node active
2. As supervisor calls each subagent, a blue dot visibly travels the SUP→subagent edge
3. The called subagent node pulses while its tool runs
4. A blue dot travels subagent→tool
5. On return, green dots travel tool→subagent→SUP in sequence
6. The call log below still appends exactly as before
7. When the run ends, all glow stops and graph returns to base state
8. Resizing the window re-positions the SVG nodes correctly
