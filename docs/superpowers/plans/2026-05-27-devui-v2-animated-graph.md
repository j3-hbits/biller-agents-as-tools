# DevUI v2 — Animated Flow Graph Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a live animated SVG graph (Top-Down Tree, traveling-particle style) pinned above the existing call log in `devui.html` so the supervisor→subagent→tool→back flow is visually obvious.

**Architecture:** All changes are confined to `devui.html`. A new `<div id="flow-graph">` zone with an `<svg id="graph-svg">` is inserted above `#call-flow`. Three JS layers are added: (1) a static graph drawn once at startup, (2) a particle animation queue, and (3) node-state glow management. These layers are wired into the existing `renderEvent` function alongside the already-present `updateCallFlow` call. No backend (`devui.py`) changes.

**Tech Stack:** Vanilla HTML/SVG/JS, SVG `<animateMotion>`, SVGElement DOM API — no build step, no npm.

---

## File map

Only one file changes:

| File | Change |
|---|---|
| `devui.html` | Add CSS (graph zone + divider), HTML (graph zone + divider), and JS (6 new function groups + wiring) |

---

### Task 1: HTML structure + CSS for graph zone and divider bar

**Files:**
- Modify: `devui.html:248` (CSS — insert before `</style>`)
- Modify: `devui.html:281` (HTML — insert before `<!-- Call flow` comment)

- [ ] **Step 1: Add CSS for the graph zone and divider bar**

In `devui.html`, find the line that reads:
```css
/* ── dispatch rows (actor-change indicators inside swimlane) ─────────────── */
```
(currently around line 241). Insert the following CSS **after** the last rule in that block (after the `.dispatch-from.scrubber` line, before `</style>`):

```css
/* ── live graph zone ──────────────────────────────────────────────────────── */
#flow-graph {
  display: none;
  background: #060d18;
  border: 1px solid #1e3a5f;
  border-radius: 7px;
  margin-bottom: 0;
  padding: 8px 12px 4px;
  overflow: hidden;
}
#flow-graph.visible { display: block; }
#graph-svg { width: 100%; height: 160px; display: block; }

/* ── graph / log divider bar ─────────────────────────────────────────────── */
#graph-divider {
  display: none;
  align-items: center;
  gap: 10px;
  padding: 5px 15px;
  background: #080e1c;
  border-left: 1px solid #1e3a5f;
  border-right: 1px solid #1e3a5f;
  font-size: 10px;
  margin-bottom: 0;
}
#graph-divider.visible { display: flex; }
#gd-elapsed { color: #334155; }
#gd-agent   { color: #4ade80; flex: 1; text-align: center; }
#gd-events  { color: #334155; margin-left: auto; }
```

- [ ] **Step 2: Add the HTML elements above `#call-flow`**

Find the comment `<!-- Call flow (sequence diagram) -->` in the HTML body (currently around line 281). Insert the following **immediately before** that comment:

```html
<!-- Live flow graph -->
<div id="flow-graph">
  <svg id="graph-svg" width="100%" height="160" aria-hidden="true"></svg>
</div>
<!-- Graph / log divider -->
<div id="graph-divider">
  <span id="gd-elapsed">⏱ —</span>
  <span id="gd-agent">—</span>
  <span id="gd-events">0 events</span>
</div>
```

- [ ] **Step 3: Manual verify — structure exists**

Open `http://localhost:3001` in your browser (start with `uv run python devui.py` if not running). Before starting a run, there should be no visible graph or divider (they are `display:none` until `.visible` is added). Open DevTools → Elements and verify that `#flow-graph` and `#graph-divider` exist in the DOM.

- [ ] **Step 4: Commit**

```bash
git add devui.html
git commit -m "feat(devui): add graph zone + divider bar HTML/CSS structure"
```

---

### Task 2: `computeGraphCoords()` + `drawGraph()` + resize listener

**Files:**
- Modify: `devui.html` — add JS before the existing `// ── call flow (sequence diagram)` comment

- [ ] **Step 1: Add graph state variables and constants**

In the `<script>` block, find this block (currently around line 333):
```javascript
let cfOpenGroups     = {};         // agentName → { group, workArea, returnAdded }
```

Insert the following **immediately after** that line (add a blank line first):

```javascript
// ── graph state ────────────────────────────────────────────────────────────
let GRAPH_COORDS     = {};         // nodeId → { x, y } — recomputed on drawGraph/resize
let activeGlowEls   = {};         // nodeId → <circle> glow element in SVG
let runEventCount   = 0;          // for divider bar event counter
```

- [ ] **Step 2: Add `computeGraphCoords()` and `drawGraph()`**

In the `<script>` block, find the comment `// ── call flow (sequence diagram)` (currently around line 356). Insert the following new section **immediately before** it:

```javascript
// ── graph drawing ──────────────────────────────────────────────────────────
function computeGraphCoords() {
  const svg = document.getElementById('graph-svg');
  const w   = svg.clientWidth || 600;
  const col1 = Math.round(w * 0.20);
  const col2 = Math.round(w * 0.50);
  const col3 = Math.round(w * 0.80);
  return {
    supervisor:        { x: col2, y: 28  },
    unbilled_subagent: { x: col1, y: 90  },
    batcher_subagent:  { x: col2, y: 90  },
    scrubber_subagent: { x: col3, y: 90  },
    fetch_tool:        { x: col1, y: 145 },
    batch_tool:        { x: col2, y: 145 },
    scrub_tool:        { x: col3, y: 145 },
  };
}

function drawGraph() {
  const svg = document.getElementById('graph-svg');
  svg.innerHTML = '';
  GRAPH_COORDS = computeGraphCoords();
  const C = GRAPH_COORDS;

  function el(tag, attrs, text) {
    const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (text !== undefined) e.textContent = text;
    return e;
  }

  // Static grey edges
  const edgePairs = [
    ['supervisor', 'unbilled_subagent'],
    ['supervisor', 'batcher_subagent'],
    ['supervisor', 'scrubber_subagent'],
    ['unbilled_subagent', 'fetch_tool'],
    ['batcher_subagent',  'batch_tool'],
    ['scrubber_subagent', 'scrub_tool'],
  ];
  for (const [a, b] of edgePairs) {
    svg.appendChild(el('line', {
      x1: C[a].x, y1: C[a].y, x2: C[b].x, y2: C[b].y,
      stroke: '#1e2d40', 'stroke-width': '1.5',
    }));
  }

  // SUP node (always full opacity — orchestrator is always "present")
  const supG = el('g', { 'data-node': 'supervisor' });
  supG.appendChild(el('circle', { cx: C.supervisor.x, cy: C.supervisor.y, r: '18', fill: '#0d1f3c', stroke: '#3b82f6', 'stroke-width': '2' }));
  supG.appendChild(el('text',   { x: C.supervisor.x, y: C.supervisor.y + 4, 'text-anchor': 'middle', fill: '#7dd3fc', 'font-size': '9', 'font-weight': 'bold' }, 'SUP'));
  svg.appendChild(supG);

  // Subagent nodes (dim when idle)
  const subDefs = [
    { id: 'unbilled_subagent', label: 'UNB', color: '#4ade80', bg: '#0a1f14', border: '#14532d' },
    { id: 'batcher_subagent',  label: 'BAT', color: '#a78bfa', bg: '#180f2e', border: '#3b0764' },
    { id: 'scrubber_subagent', label: 'SCR', color: '#f59e0b', bg: '#1e1508', border: '#78350f' },
  ];
  for (const n of subDefs) {
    const g = el('g', { 'data-node': n.id, opacity: '0.35' });
    g.appendChild(el('circle', { cx: C[n.id].x, cy: C[n.id].y, r: '15', fill: n.bg, stroke: n.border, 'stroke-width': '1.5' }));
    g.appendChild(el('text',   { x: C[n.id].x, y: C[n.id].y + 4, 'text-anchor': 'middle', fill: n.color, 'font-size': '8', 'font-weight': 'bold' }, n.label));
    svg.appendChild(g);
  }

  // Tool boxes (very dim when idle)
  const toolDefs = [
    { id: 'fetch_tool', label: 'fetch', color: '#4ade80', bg: '#060f09', border: '#14532d' },
    { id: 'batch_tool', label: 'batch', color: '#a78bfa', bg: '#0d0916', border: '#3b0764' },
    { id: 'scrub_tool', label: 'scrub', color: '#f59e0b', bg: '#100c04', border: '#78350f' },
  ];
  for (const n of toolDefs) {
    const g = el('g', { 'data-node': n.id, opacity: '0.2' });
    g.appendChild(el('rect', { x: C[n.id].x - 20, y: C[n.id].y - 10, width: '40', height: '20', rx: '4', fill: n.bg, stroke: n.border, 'stroke-width': '1' }));
    g.appendChild(el('text', { x: C[n.id].x, y: C[n.id].y + 4, 'text-anchor': 'middle', fill: n.color, 'font-size': '7' }, n.label));
    svg.appendChild(g);
  }
}

window.addEventListener('resize', () => {
  if (document.getElementById('flow-graph').classList.contains('visible')) {
    drawGraph();
  }
});
```

- [ ] **Step 3: Call `drawGraph()` when the graph becomes visible**

Later in Task 5 we will call `drawGraph()` from `startRun()`. For now, add a one-time `DOMContentLoaded` call so you can visually verify the static graph immediately:

Find `</script>` at the very end of the file (currently around line 809). Insert **immediately before** it:

```javascript
// Draw graph once at startup so we can verify layout before any run
document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('flow-graph').classList.add('visible');
  document.getElementById('graph-divider').classList.add('visible');
  drawGraph();
});
```

- [ ] **Step 4: Manual verify — static graph renders**

Open/refresh `http://localhost:3001`. You should see the animated graph zone at the top:
- `SUP` circle (blue border, fully visible) at center-top
- `UNB` (green), `BAT` (purple), `SCR` (amber) circles — dimmed (35% opacity) in a row below
- `fetch`, `batch`, `scrub` boxes — very dim (20%) at bottom
- Grey lines connecting SUP to each subagent, and each subagent to its tool box

- [ ] **Step 5: Commit**

```bash
git add devui.html
git commit -m "feat(devui): draw static top-down tree graph on load"
```

---

### Task 3: Particle animation system — `fireParticle()`, `animQueue`, `drainQueue()`

**Files:**
- Modify: `devui.html` — add JS in the graph functions section (after `drawGraph`)

- [ ] **Step 1: Add the particle system**

In the `<script>` block, find the `window.addEventListener('resize', ...)` you added in Task 2. Insert the following **immediately after** it:

```javascript
// ── particle animation queue ───────────────────────────────────────────────
const animQueue = [];
let draining    = false;

function fireParticle(fromId, toId, color) {
  animQueue.push({ fromId, toId, color });
  if (!draining) drainQueue();
}

function drainQueue() {
  if (animQueue.length === 0) { draining = false; return; }
  draining = true;
  const { fromId, toId, color } = animQueue.shift();
  _spawnParticle(fromId, toId, color);
  setTimeout(drainQueue, 700);
}

function _spawnParticle(fromId, toId, color) {
  const svg = document.getElementById('graph-svg');
  const f   = GRAPH_COORDS[fromId];
  const t   = GRAPH_COORDS[toId];
  if (!f || !t) {
    console.warn('_spawnParticle: unknown node', fromId, toId);
    return;
  }

  // Use a unique path id so multiple particles can coexist if queue drains fast
  const pathId = `pp-${Date.now()}-${Math.random().toString(36).slice(2)}`;

  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('id', pathId);
  path.setAttribute('d', `M ${f.x},${f.y} L ${t.x},${t.y}`);
  path.setAttribute('fill', 'none');
  svg.appendChild(path);

  const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  dot.setAttribute('r', '5');
  dot.setAttribute('fill', color);
  dot.setAttribute('opacity', '0.9');

  const anim = document.createElementNS('http://www.w3.org/2000/svg', 'animateMotion');
  anim.setAttribute('dur', '0.65s');
  anim.setAttribute('fill', 'remove');
  anim.setAttribute('repeatCount', '1');

  const mpath = document.createElementNS('http://www.w3.org/2000/svg', 'mpath');
  mpath.setAttributeNS('http://www.w3.org/1999/xlink', 'href', `#${pathId}`);
  anim.appendChild(mpath);
  dot.appendChild(anim);
  svg.appendChild(dot);

  // Remove particle + path after animation completes
  setTimeout(() => { dot.remove(); path.remove(); }, 700);
}
```

- [ ] **Step 2: Manual verify — particles fire on demand**

Open browser DevTools console on `http://localhost:3001`. Run:

```javascript
fireParticle('supervisor', 'unbilled_subagent', '#3b82f6');
```

You should see a small blue dot travel from the SUP node down to the UNB node. Run it a few times. Then test a return:

```javascript
fireParticle('unbilled_subagent', 'supervisor', '#4ade80');
```

Green dot should travel up from UNB to SUP.

- [ ] **Step 3: Commit**

```bash
git add devui.html
git commit -m "feat(devui): add particle animation queue (fireParticle + drainQueue)"
```

---

### Task 4: Node state system — `setNodeActive()`, `setNodeIdle()`, `setAllIdle()`, `flashNode()`

**Files:**
- Modify: `devui.html` — add JS after the particle system

- [ ] **Step 1: Add the node state functions**

In the `<script>` block, find the `function _spawnParticle(...)` block you added in Task 3. Insert the following **immediately after** it (after the closing `}`):

```javascript
// ── node glow / state ─────────────────────────────────────────────────────
const NODE_COLORS = {
  supervisor:        '#3b82f6',
  unbilled_subagent: '#4ade80',
  batcher_subagent:  '#a78bfa',
  scrubber_subagent: '#f59e0b',
  fetch_tool:        '#4ade80',
  batch_tool:        '#a78bfa',
  scrub_tool:        '#f59e0b',
};
const NODE_RADII = {
  supervisor: 18, unbilled_subagent: 15, batcher_subagent: 15, scrubber_subagent: 15,
};

function setNodeActive(nodeId) {
  const svg   = document.getElementById('graph-svg');
  const nodeG = svg.querySelector(`[data-node="${nodeId}"]`);
  if (nodeG) nodeG.setAttribute('opacity', '1');

  if (activeGlowEls[nodeId]) return; // glow already present

  const pos   = GRAPH_COORDS[nodeId];
  if (!pos) return;
  const r     = NODE_RADII[nodeId] || 15;
  const color = NODE_COLORS[nodeId] || '#ffffff';

  const glow = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  glow.setAttribute('cx',           pos.x);
  glow.setAttribute('cy',           pos.y);
  glow.setAttribute('r',            r);
  glow.setAttribute('fill',         'none');
  glow.setAttribute('stroke',       color);
  glow.setAttribute('stroke-width', '1.5');
  glow.setAttribute('opacity',      '0.4');

  const animR = document.createElementNS('http://www.w3.org/2000/svg', 'animate');
  animR.setAttribute('attributeName', 'r');
  animR.setAttribute('values',        `${r};${r + 7};${r}`);
  animR.setAttribute('dur',           '1.6s');
  animR.setAttribute('repeatCount',   'indefinite');
  glow.appendChild(animR);

  const animO = document.createElementNS('http://www.w3.org/2000/svg', 'animate');
  animO.setAttribute('attributeName', 'opacity');
  animO.setAttribute('values',        '0.45;0;0.45');
  animO.setAttribute('dur',           '1.6s');
  animO.setAttribute('repeatCount',   'indefinite');
  glow.appendChild(animO);

  svg.appendChild(glow);
  activeGlowEls[nodeId] = glow;
}

function setNodeIdle(nodeId) {
  if (activeGlowEls[nodeId]) {
    activeGlowEls[nodeId].remove();
    delete activeGlowEls[nodeId];
  }
  const svg   = document.getElementById('graph-svg');
  const nodeG = svg.querySelector(`[data-node="${nodeId}"]`);
  if (!nodeG) return;
  // Restore default opacity based on node type
  if (nodeId === 'supervisor') {
    nodeG.setAttribute('opacity', '1');
  } else if (nodeId.endsWith('_tool')) {
    nodeG.setAttribute('opacity', '0.2');
  } else {
    nodeG.setAttribute('opacity', '0.35');
  }
}

function setAllIdle() {
  for (const id of Object.keys(activeGlowEls)) {
    setNodeIdle(id);
  }
  // Also reset all subagent + tool nodes to dim
  const svg = document.getElementById('graph-svg');
  for (const id of ['unbilled_subagent','batcher_subagent','scrubber_subagent']) {
    const g = svg.querySelector(`[data-node="${id}"]`);
    if (g) g.setAttribute('opacity', '0.35');
  }
  for (const id of ['fetch_tool','batch_tool','scrub_tool']) {
    const g = svg.querySelector(`[data-node="${id}"]`);
    if (g) g.setAttribute('opacity', '0.2');
  }
}

function flashNode(nodeId, color) {
  const svg   = document.getElementById('graph-svg');
  const nodeG = svg.querySelector(`[data-node="${nodeId}"]`);
  if (!nodeG) return;
  nodeG.setAttribute('opacity', '1');
  setTimeout(() => setNodeIdle(nodeId), 800);
}
```

- [ ] **Step 2: Manual verify — glow ring appears and disappears**

In browser console:

```javascript
setNodeActive('unbilled_subagent');
```

The UNB node should become fully visible and emit a pulsing glow ring (expanding rings, 1.6s cycle). Then:

```javascript
setNodeIdle('unbilled_subagent');
```

The UNB node should dim back to 35% opacity and the glow ring should disappear. Test `setAllIdle()` — all subagent + tool nodes should go dim.

- [ ] **Step 3: Commit**

```bash
git add devui.html
git commit -m "feat(devui): add node glow state system (setNodeActive/Idle/AllIdle)"
```

---

### Task 5: `updateGraphAnimation()` + wire into `renderEvent` + reset in `startRun`

**Files:**
- Modify: `devui.html` — add `updateGraphAnimation()`, wire into `renderEvent`, update `startRun`

- [ ] **Step 1: Add `AGENT_TO_TOOL` constant and `updateGraphAnimation()`**

In the `<script>` block, find the line:
```javascript
const SUBAGENTS = ['unbilled_subagent', 'batcher_subagent', 'scrubber_subagent'];
```
(currently in the `// ── call flow` section). Add the following **immediately after** that line:

```javascript
const AGENT_TO_TOOL = {
  unbilled_subagent: 'fetch_tool',
  batcher_subagent:  'batch_tool',
  scrubber_subagent: 'scrub_tool',
};
```

Then, find the `// ── dispatch rows` comment and add the following new function section **immediately before** it:

```javascript
// ── graph animation driver ────────────────────────────────────────────────
function updateGraphAnimation(ev) {
  try {
    if (ev.actor === 'supervisor') {
      if (SUBAGENTS.includes(ev.toolName)) {
        // Supervisor dispatched a subagent → blue particle down + activate node
        fireParticle('supervisor', ev.toolName, '#3b82f6');
        setNodeActive(ev.toolName);
      } else if (ev.toolName === 'submit_for_review') {
        // Final step — flash SUP gold
        flashNode('supervisor', '#f59e0b');
      }
    } else if (SUBAGENTS.includes(ev.actor)) {
      // Subagent called its tool → blue particle down, then green return chain
      const toolId = AGENT_TO_TOOL[ev.actor];
      if (toolId) {
        // Activate tool box
        const svg  = document.getElementById('graph-svg');
        const toolG = svg.querySelector(`[data-node="${toolId}"]`);
        if (toolG) toolG.setAttribute('opacity', '0.8');

        // Call down
        fireParticle(ev.actor, toolId, '#3b82f6');
        // Return up (queued — fires after call particle)
        fireParticle(toolId, ev.actor, '#4ade80');
        fireParticle(ev.actor, 'supervisor', '#4ade80');
        // Idle the subagent after the return completes (3 × 700ms = 2.1s)
        setTimeout(() => setNodeIdle(ev.actor), 2200);
      }
    }
  } catch (err) {
    console.warn('updateGraphAnimation error:', err);
  }
}
```

- [ ] **Step 2: Wire `updateGraphAnimation()` into `renderEvent()`**

Find `function renderEvent(ev) {` (currently around line 561). The first line of its body is:
```javascript
  updateCallFlow(ev);
```

Add the following **immediately after** that line:

```javascript
  updateGraphAnimation(ev);
```

- [ ] **Step 3: Wire `updateDividerBar()` event counter into `renderEvent()`**

In `renderEvent`, after the `updateGraphAnimation(ev);` line you just added, add:

```javascript
  runEventCount++;
  document.getElementById('gd-events').textContent = `${runEventCount} event${runEventCount === 1 ? '' : 's'}`;
```

- [ ] **Step 4: Reset graph state and show graph in `startRun()`**

Find `function startRun()` (currently around line 750). Inside it, find the block that resets the call flow:
```javascript
  // Reset call flow
  document.getElementById('cf-body').innerHTML = '';
  document.getElementById('call-flow').classList.remove('visible');
  cfOpenGroups      = {};
  renderedSeqs      = new Set();
  lastRenderedActor = null;
```

Add the following **immediately after** that block:

```javascript
  // Reset graph
  runEventCount = 0;
  activeGlowEls = {};
  animQueue.length = 0;
  draining = false;
  document.getElementById('gd-elapsed').textContent = '⏱ 0s';
  document.getElementById('gd-agent').textContent   = '—';
  document.getElementById('gd-events').textContent  = '0 events';
  document.getElementById('flow-graph').classList.add('visible');
  document.getElementById('graph-divider').classList.add('visible');
  drawGraph();
```

- [ ] **Step 5: Remove the temporary `DOMContentLoaded` hook**

In Task 2 step 3, we added a `DOMContentLoaded` listener that shows the graph at page load. Now that the graph is controlled by `startRun()`, remove those lines. Find:

```javascript
// Draw graph once at startup so we can verify layout before any run
document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('flow-graph').classList.add('visible');
  document.getElementById('graph-divider').classList.add('visible');
  drawGraph();
});
```

Delete those 5 lines entirely.

- [ ] **Step 6: Wire `setAllIdle()` into `showSummary()`**

Find `function showSummary(data) {` (currently around line 663). Its first two lines are:
```javascript
  clearActiveColumns();
  cfOpenGroups = {};   // close any groups still pending on run completion/failure
```

Add the following **immediately after** `cfOpenGroups = {};`:

```javascript
  setAllIdle();        // return graph to dim base state
```

- [ ] **Step 7: Manual verify — full animation runs**

Start the devui (`uv run python devui.py` with env vars set), open `http://localhost:3001`, and click **Run**. You should observe:

1. Graph zone and divider appear immediately when run starts
2. All subagent nodes start dim
3. As events arrive (polled every 500ms), blue particles travel down edges for each call
4. Active subagent glows while its tool runs
5. Green particles return up the chain
6. When run completes, all glow rings disappear, nodes dim back
7. Event counter in divider bar increments as events arrive

- [ ] **Step 8: Commit**

```bash
git add devui.html
git commit -m "feat(devui): wire updateGraphAnimation into renderEvent + startRun reset"
```

---

### Task 6: Divider bar — elapsed timer + active agent label

**Files:**
- Modify: `devui.html` — add `updateDividerBar()` + wire into poll loop

- [ ] **Step 1: Add elapsed time ticker and `updateDividerBar()`**

In the `<script>` block, find the `// ── status bar` comment (currently around line 636). Insert the following new function section **immediately before** it:

```javascript
// ── divider bar updates ───────────────────────────────────────────────────
let dividerTimerInterval = null;

function startDividerTimer() {
  if (dividerTimerInterval) clearInterval(dividerTimerInterval);
  dividerTimerInterval = setInterval(() => {
    if (!runStartTs) return;
    const elapsed = ((Date.now() / 1000) - runStartTs).toFixed(1);
    document.getElementById('gd-elapsed').textContent = `⏱ ${elapsed}s`;
  }, 200);
}

function stopDividerTimer() {
  if (dividerTimerInterval) {
    clearInterval(dividerTimerInterval);
    dividerTimerInterval = null;
  }
}

function updateDividerAgent(ev) {
  const label = document.getElementById('gd-agent');
  if (!label) return;
  if (ev.actor === 'supervisor' && SUBAGENTS.includes(ev.toolName)) {
    label.textContent = `● calling ${actorLabel(ev.toolName)}…`;
    label.style.color = '#3b82f6';
  } else if (SUBAGENTS.includes(ev.actor)) {
    label.textContent = `● ${actorLabel(ev.actor)}: ${ev.toolName || '—'}`;
    label.style.color = NODE_COLORS[ev.actor] || '#4ade80';
  }
}
```

- [ ] **Step 2: Wire `updateDividerAgent()` into `renderEvent()`**

In `renderEvent`, find the two lines you added in Task 5 step 3:
```javascript
  runEventCount++;
  document.getElementById('gd-events').textContent = ...
```

Add the following **immediately after** those two lines:

```javascript
  updateDividerAgent(ev);
```

- [ ] **Step 3: Start and stop the divider timer alongside the run**

In `startRun()`, find the call to `startPolling(runId)` at the very bottom of the function (currently around line 807). Add the following **immediately before** it:

```javascript
  startDividerTimer();
```

In `showSummary(data)`, find `setAllIdle();` you added in Task 5 step 6. Add the following **immediately after** it:

```javascript
  stopDividerTimer();
  const elapsed = runStartTs ? ((Date.now() / 1000) - runStartTs).toFixed(1) : '—';
  document.getElementById('gd-elapsed').textContent = `⏱ ${elapsed}s`;
  document.getElementById('gd-agent').textContent   = data.status === 'complete' ? '✓ complete' : '✗ failed';
  document.getElementById('gd-agent').style.color   = data.status === 'complete' ? '#4ade80' : '#f87171';
```

- [ ] **Step 4: Manual verify — divider updates live**

Run a billing job. During the run, the divider bar should show:
- Left: elapsed seconds counting up (e.g. `⏱ 3.4s`)
- Center: the currently active agent (e.g. `● calling Unbilled…` in blue, then `● Unbilled: fetch_unbilled_tool` in green)
- Right: event count incrementing (e.g. `3 events`)

When the run completes, the center should show `✓ complete` in green and the timer should stop.

- [ ] **Step 5: Commit**

```bash
git add devui.html
git commit -m "feat(devui): add live elapsed timer + active agent label to divider bar"
```

---

## Done

At this point `devui.html` has the full v2 animated graph. All 6 success criteria from the spec should be met:

1. ✅ Run start → SUP node active (graph appears, full brightness)
2. ✅ Supervisor calls subagent → blue particle travels SUP→subagent edge
3. ✅ Called subagent pulses while tool runs
4. ✅ Blue particle travels subagent→tool
5. ✅ Green particles return tool→subagent→SUP in sequence
6. ✅ Call log below still appends exactly as before
7. ✅ Run end → all glow stops, graph dims to base state
8. ✅ Window resize → `drawGraph()` called, coordinates recomputed
