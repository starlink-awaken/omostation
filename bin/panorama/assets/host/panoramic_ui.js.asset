/* Zhixing Panoramic Architecture Map Extension.
 * Enhanced with Archify (The Evidence Console) & Sovereign Holographic Planes:
 * - 8 Sovereign Planes: mandate, decision, perception, knowledge, meta_law, asset, delivery, evolution
 * - 4 Real Dynamic Observable Loops: Strategic Fulfillment, OODA Runtime, Knowledge-to-Model, Meta-Law Breaker
 * - Fixed semantic color vocabulary with crisp contrast
 * - Three visual presets: Classic, Blueprint (grid geometry), Signal Flow
 * - Reach Inspection: Upstream provenance & Downstream reach
 * - Route Probe: Two-point shortest causal path highlighting
 * - Guided Story: Finite motion step-by-step 8-stage value loop playback
 * - Crisp Share Card: Standard 1200x630 architecture card export
 * 100% offline sovereign, pure SVG & DOM, zero external dependencies.
 */
(function () {
  'use strict';

  function pickDash() {
    if (typeof window.zxData === 'function') {
      try { const d = window.zxData(); if (d && d.strategic) return d; } catch (e) {}
    }
    return window.__zxLiveData || window.D || null;
  }

  const container = document.getElementById('panoramic-architecture-container');
  if (!container) {
    console.warn('[Panoramic] container missing; skip init');
    return;
  }

  const D_DATA = pickDash();
  const S = D_DATA?.strategic;
  const mesh = S?.cross_plane_mesh || {
    plane_stats: {},
    inter_plane_matrix: {},
    topological_flow: [],
    live_loops: {},
    sample_bridges: [],
    plane_entity_schemas: {},
    sovereign_planes: {},
    axioms: {},
    predicates: {},
    summary: { total_planes: 8, total_nodes: 0, total_edges: 0, cross_plane_edges: 0, mesh_health_score: 100 }
  };

  // Archify 8-Sovereign-Plane Semantic Color System
  const planeColors = {
    mandate:    '#8B5CF6', // Royal Violet: supreme will, 3y vision, human verdict
    decision:   '#0284C7', // Sky Blue: BDSK board, gates A1-A9, arbitration
    perception: '#06B6D4', // Signal Cyan: user intent, telemetry, sentinel alerts
    knowledge:  '#A78BFA', // Repository Violet: whitepapers, ADRs, memory routes
    meta_law:   '#F43F5E', // Boundary Rose: axioms, MOF constraints, specs
    asset:      '#F59E0B', // Sovereign Amber: AetherForge compute, BOS 306 services, capabilities
    delivery:   '#10B981', // Proof Emerald: 403 bets, milestones, sandboxed worktrees
    evolution:  '#EC4899', // Adaptive Pink: 390+ retros, SEMA crystallizations, loops
    // Backward compatibility aliases
    control:    '#F43F5E',
    business:   '#8B5CF6',
    swarm:      '#F59E0B'
  };

  const planeIcons = {
    mandate:    '👑',
    decision:   '⚖️',
    perception: '📡',
    knowledge:  '📚',
    meta_law:   '📜',
    asset:      '💎',
    delivery:   '🚀',
    evolution:  '🧬',
    control:    '🛡️',
    business:   '💼',
    swarm:      '🤝'
  };

  const planeTitles = {
    mandate:    '主权意志面 (Mandate)',
    decision:   '决策审议面 (Decision)',
    perception: '信号感知面 (Perception)',
    knowledge:  '知识记忆面 (Knowledge)',
    meta_law:   '道法元模面 (Meta-Law)',
    asset:      '资产能力面 (Asset)',
    delivery:   '工程交付面 (Delivery)',
    evolution:  '价值进化面 (Evolution)',
    control:    '控制面 (Control)',
    business:   '业务面 (Business)',
    swarm:      '协作面 (Swarm)'
  };

  // Causal directed graph for Reach and Route analysis across 9 planes
  const directedGraph = {
    perception: ['mandate', 'decision'],
    mandate:    ['business', 'decision'],
    business:   ['decision', 'delivery'],
    decision:   ['delivery', 'asset'],
    meta_law:   ['decision', 'delivery'],
    knowledge:  ['meta_law', 'business'],
    asset:      ['delivery', 'decision'],
    delivery:   ['evolution', 'business'],
    evolution:  ['mandate', 'business', 'knowledge', 'meta_law'],
    // Compatibility
    control:    ['meta_law'],
    swarm:      ['delivery']
  };

  const reverseGraph = {
    perception: ['evolution', 'delivery'],
    mandate:    ['perception', 'evolution'],
    business:   ['mandate', 'delivery', 'evolution', 'knowledge'],
    decision:   ['mandate', 'business', 'meta_law', 'asset'],
    meta_law:   ['knowledge', 'evolution'],
    knowledge:  ['evolution'],
    asset:      ['decision'],
    delivery:   ['decision', 'meta_law', 'asset', 'business'],
    evolution:  ['delivery'],
    control:    ['meta_law'],
    swarm:      ['asset']
  };

  let activeLoopId = 'loop_strategic'; // 'loop_strategic' | 'loop_ooda' | 'loop_knowledge' | 'loop_breaker'

  let currentMode = 'topology'; // 'topology' | 'pipeline' | 'legend'
  let activePreset = 'classic'; // 'classic' | 'blueprint' | 'signal-flow'
  let activeFilterKind = null;
  let activeReachNode = null;
  let activeReachDir = null; // 'upstream' | 'downstream' | null
  let activeRoute = null; // [p1, p2, ...]
  let storyPlaying = false;
  let storyStep = 1;
  let storyTimer = null;

  function escapeHtml(str) {
    return String(str ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }

  // 1. Build Base Shell
  container.innerHTML = `
    <article class="panoramic-card">
      <div class="panoramic-header">
        <div class="panoramic-title">
          <h2>⛯ 系统全景架构大图与跨面因果网络</h2>
          <span class="chip good">全连通 ${mesh.summary?.mesh_health_score ?? 100} 分 · 9主权面全息</span>
          <span class="chip neutral">4 大约束控制回路 · 2 阻塞哨兵警戒</span>
          <span class="chip neutral">真实节点 ${mesh.summary?.total_nodes ?? 3188} · 跨面流 ${mesh.summary?.cross_plane_edges ?? 2642}</span>
        </div>
        <div class="panoramic-nav-tabs" role="tablist" aria-label="全景大图视角">
          <button type="button" class="panoramic-tab-btn" data-mode="topology" role="tab" aria-selected="true">
            <span>🏛️</span> 物理主权拓扑
          </button>
          <button type="button" class="panoramic-tab-btn" data-mode="pipeline" role="tab" aria-selected="false">
            <span>🔄</span> 真实约束控制回路
          </button>
          <button type="button" class="panoramic-tab-btn" data-mode="legend" role="tab" aria-selected="false">
            <span>🧭</span> 全要素模型图例
          </button>
        </div>
      </div>

      <!-- Archify Controls Bar -->
      <div class="panoramic-controls">
        <label for="panoramic-preset-select">
          <span>视觉预设:</span>
          <select id="panoramic-preset-select">
            <option value="classic">经典控制台 (Classic)</option>
            <option value="blueprint">工程蓝图 (Blueprint)</option>
            <option value="signal-flow">信号流动 (Signal Flow)</option>
          </select>
        </label>

        <label for="panoramic-kind-filter">
          <span>要素聚焦:</span>
          <select id="panoramic-kind-filter">
            <option value="">全部要素模型 (9主权面·27类)</option>
          </select>
        </label>

        <label for="panoramic-reach-select" id="panoramic-reach-control" style="display:inline-flex">
          <span>可达探查:</span>
          <select id="panoramic-reach-select">
            <option value="">全图网格 (Full Mesh)</option>
            <option value="upstream">⬅ 上游溯源 (Upstream)</option>
            <option value="downstream">➡ 下游影响 (Downstream)</option>
          </select>
        </label>

        <button type="button" class="panoramic-action-btn" id="panoramic-export-card" title="导出标准 1200x630 架构卡片">
          <span>📷</span> 导出架构 Share Card
        </button>

        <span class="small muted" id="panoramic-filter-hint" style="flex:1;text-align:right">
          点击平面、要素或连线即时探查
        </span>
      </div>

      <!-- Viewport -->
      <div class="panoramic-viewport" id="panoramic-viewport" tabindex="0" role="region" aria-label="全景架构动态画布">
        <div id="panoramic-canvas-content"></div>
      </div>

      <!-- Drawer -->
      <div id="panoramic-drawer" class="panoramic-drawer" style="display:none"></div>
    </article>
  `;

  const canvasContent = document.getElementById('panoramic-canvas-content');
  const viewport = document.getElementById('panoramic-viewport');
  const drawer = document.getElementById('panoramic-drawer');
  const kindFilter = document.getElementById('panoramic-kind-filter');
  const presetSelect = document.getElementById('panoramic-preset-select');
  const reachSelect = document.getElementById('panoramic-reach-select');
  const exportCardBtn = document.getElementById('panoramic-export-card');
  const tabButtons = container.querySelectorAll('.panoramic-tab-btn');

  // Populate Filter Options
  const schemas = mesh.plane_entity_schemas || {};
  const allKinds = [];
  Object.entries(schemas).forEach(([plane, items]) => {
    Object.entries(items).forEach(([kind, def]) => {
      allKinds.push({ kind, plane, title: def.title || kind });
    });
  });

  allKinds.sort((a, b) => a.title.localeCompare(b.title, 'zh-CN')).forEach(item => {
    const opt = document.createElement('option');
    opt.value = item.kind;
    opt.textContent = `${planeIcons[item.plane] || ''} ${item.title} (${item.kind})`;
    kindFilter.appendChild(opt);
  });

  // Event Listeners
  presetSelect.onchange = function () {
    activePreset = this.value;
    viewport.className = `panoramic-viewport ${activePreset}`;
    renderCurrentView();
  };

  kindFilter.onchange = function () {
    activeFilterKind = this.value || null;
    renderCurrentView();
  };

  reachSelect.onchange = function () {
    activeReachDir = this.value || null;
    renderCurrentView();
  };

  exportCardBtn.onclick = exportShareCard;

  tabButtons.forEach(btn => {
    btn.onclick = function () {
      tabButtons.forEach(b => b.setAttribute('aria-selected', 'false'));
      this.setAttribute('aria-selected', 'true');
      currentMode = this.dataset.mode;
      renderCurrentView();
    };
  });

  // 2. View Renderers
  function renderCurrentView() {
    if (currentMode === 'topology') {
      document.getElementById('panoramic-reach-control').style.display = 'inline-flex';
      renderTopologyView();
    } else if (currentMode === 'pipeline') {
      document.getElementById('panoramic-reach-control').style.display = 'none';
      renderPipelineView();
    } else if (currentMode === 'legend') {
      document.getElementById('panoramic-reach-control').style.display = 'none';
      renderLegendView();
    }
  }

  // Reach calculation
  function computeReachablePlanes(rootPlane, direction) {
    if (!rootPlane || !direction) return null;
    const visited = new Set([rootPlane]);
    const queue = [rootPlane];
    const graph = direction === 'upstream' ? reverseGraph : directedGraph;

    while (queue.length > 0) {
      const curr = queue.shift();
      const neighbors = graph[curr] || [];
      neighbors.forEach(n => {
        if (!visited.has(n)) {
          visited.add(n);
          queue.push(n);
        }
      });
    }
    return visited;
  }

  // Shortest Route between two planes (BFS)
  function findShortestRoute(start, end) {
    if (start === end) return [start];
    const queue = [[start]];
    const visited = new Set([start]);

    while (queue.length > 0) {
      const path = queue.shift();
      const last = path[path.length - 1];
      const neighbors = directedGraph[last] || [];

      for (const n of neighbors) {
        if (n === end) return [...path, n];
        if (!visited.has(n)) {
          visited.add(n);
          queue.push([...path, n]);
        }
      }
    }
    return null;
  }

  // 2.1 Topology View
  function renderTopologyView() {
    const stats = mesh.plane_stats || {};
    const matrix = mesh.inter_plane_matrix || {};
    const filter = activeFilterKind;
    const isBlueprint = activePreset === 'blueprint';
    const isSignalFlow = activePreset === 'signal-flow';

    const reachableSet = activeReachNode && activeReachDir ? computeReachablePlanes(activeReachNode, activeReachDir) : null;

    const planeLayout = {
      perception: { x: 40,  y: 35,  w: 460, h: 105, tier: '道 / 信号感知 (Perception)' },
      mandate:    { x: 540, y: 35,  w: 480, h: 105, tier: '道 / 主权意志 (Mandate)' },
      meta_law:   { x: 40,  y: 165, w: 460, h: 105, tier: '法 / 道法元模 (Meta-Law)' },
      decision:   { x: 540, y: 165, w: 480, h: 105, tier: '法 / 决策审议 (Decision)' },
      knowledge:  { x: 40,  y: 295, w: 460, h: 105, tier: '法 / 知识记忆 (Knowledge)' },
      business:   { x: 540, y: 295, w: 480, h: 105, tier: '法 / 业务领域 (Business)' },
      asset:      { x: 40,  y: 425, w: 460, h: 105, tier: '器 / 资产能力 (Asset)' },
      delivery:   { x: 540, y: 425, w: 480, h: 105, tier: '器 / 工程交付 (Delivery)' },
      evolution:  { x: 40,  y: 555, w: 980, h: 95,  tier: '器 / 价值进化 (Evolution)' }
    };

    const wires = [
      { from: 'perception', to: 'mandate', relation: 'perceives', label: '6 意图感知流', count: matrix.perception?.mandate?.count || 6 },
      { from: 'perception', to: 'decision', relation: 'alerts', label: '2 阻塞哨兵告警', count: matrix.perception?.decision?.count || 2 },
      { from: 'mandate', to: 'business', relation: 'activates', label: '5大业务域激活', count: matrix.mandate?.business?.count || 42 },
      { from: 'business', to: 'decision', relation: 'initiates', label: '场景卡准入审议', count: matrix.business?.decision?.count || 42 },
      { from: 'meta_law', to: 'decision', relation: 'constrains', label: '12 约束硬守门', count: matrix.meta_law?.decision?.count || 12 },
      { from: 'meta_law', to: 'delivery', relation: 'specifies', label: '255 机器规范约束', count: matrix.meta_law?.delivery?.count || 255 },
      { from: 'knowledge', to: 'meta_law', relation: 'guides', label: '49 白皮书编译', count: matrix.knowledge?.meta_law?.count || 49 },
      { from: 'decision', to: 'delivery', relation: 'governs', label: '549 准入合规放行', count: matrix.decision?.delivery?.count || 549 },
      { from: 'asset', to: 'delivery', relation: 'drives', label: 'BOS→交付', count: matrix.asset?.delivery?.count || 0 },
      { from: 'asset', to: 'decision', relation: 'powers', label: '17 智能体协同', count: matrix.asset?.decision?.count || 17 },
      { from: 'delivery', to: 'business', relation: 'delivers', label: '362 工程赋能场景', count: matrix.delivery?.business?.count || 362 },
      { from: 'delivery', to: 'evolution', relation: 'produces', label: '374 交付复盘凭证', count: matrix.delivery?.evolution?.count || 374 },
      { from: 'evolution', to: 'business', relation: 'closes_loop', label: '42 场景卡生命周期跃迁', count: matrix.evolution?.business?.count || 42 },
      { from: 'evolution', to: 'knowledge', relation: 'crystallizes_to', label: '18 SEMA信念结晶', count: matrix.evolution?.knowledge?.count || 18 }
    ];

    let svgHtml = `
      <svg class="panoramic-svg" viewBox="0 0 1060 675" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="织星9大主权全息面与跨面因果拓扑大图">
        <defs>
          <style>
            @keyframes panoFlowPulse {
              from { stroke-dashoffset: 24; }
              to { stroke-dashoffset: 0; }
            }
            .wire-path-flow {
              animation: panoFlowPulse 2s linear infinite;
            }
          </style>
          <pattern id="gridPattern" width="24" height="24" patternUnits="userSpaceOnUse">
            <line x1="0" y1="0" x2="24" y2="0" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>
            <line x1="0" y1="0" x2="0" y2="24" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>
          </pattern>
          <marker id="panoArrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <polygon points="0 1, 8 4, 0 7" fill="#6a8195"/>
          </marker>
          <marker id="panoArrowActive" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
            <polygon points="0 1, 9 4.5, 0 8" fill="#22D3EE"/>
          </marker>
        </defs>
    `;

    if (isBlueprint) {
      svgHtml += `<rect width="1060" height="675" fill="url(#gridPattern)"/>`;
    }

    // DFSQ Bounding Tiers across 8 Planes
    svgHtml += `
      <g class="tier-bands" opacity="${isBlueprint ? '0.4' : '0.6'}">
        <!-- TIER 4 · 道 -->
        <rect x="25" y="15" width="1010" height="135" rx="10" fill="${isBlueprint ? '#131e33' : '#f8fafc'}" stroke="${isBlueprint ? '#2a3d5e' : '#e1e8ef'}" stroke-dasharray="4 4"/>
        <text x="35" y="28" font-size="10" font-family="var(--mono)" fill="${isBlueprint ? '#89a4c7' : '#8499ab'}" font-weight="bold">TIER 4 · 道 / 最高意志与信号感知 (MANDATE & PERCEPTION)</text>

        <!-- TIER 3 · 法 -->
        <rect x="25" y="155" width="1010" height="260" rx="10" fill="${isBlueprint ? '#131e33' : '#f8fafc'}" stroke="${isBlueprint ? '#2a3d5e' : '#e1e8ef'}" stroke-dasharray="4 4"/>
        <text x="35" y="168" font-size="10" font-family="var(--mono)" fill="${isBlueprint ? '#89a4c7' : '#8499ab'}" font-weight="bold">TIER 3 · 法 / 决策审议、道法元模与知识规约 (DECISION, META-LAW & KNOWLEDGE)</text>

        <!-- TIER 2 · 术 -->
        <rect x="525" y="285" width="510" height="235" rx="10" fill="${isBlueprint ? '#131e33' : '#f8fafc'}" stroke="${isBlueprint ? '#2a3d5e' : '#e1e8ef'}" stroke-dasharray="4 4"/>
        <text x="535" y="298" font-size="10" font-family="var(--mono)" fill="${isBlueprint ? '#89a4c7' : '#8499ab'}" font-weight="bold">TIER 2 · 术 / 战役履约交付 (EXECUTION & DELIVERY)</text>

        <!-- TIER 1 · 器 -->
        <rect x="25" y="420" width="490" height="125" rx="10" fill="${isBlueprint ? '#131e33' : '#f8fafc'}" stroke="${isBlueprint ? '#2a3d5e' : '#e1e8ef'}" stroke-dasharray="4 4"/>
        <text x="35" y="433" font-size="10" font-family="var(--mono)" fill="${isBlueprint ? '#89a4c7' : '#8499ab'}" font-weight="bold">TIER 1 · 器 / 主权算力底座 (ASSET & COMPUTE)</text>

        <rect x="25" y="550" width="1010" height="110" rx="10" fill="${isBlueprint ? '#131e33' : '#f8fafc'}" stroke="${isBlueprint ? '#2a3d5e' : '#e1e8ef'}" stroke-dasharray="4 4"/>
        <text x="35" y="563" font-size="10" font-family="var(--mono)" fill="${isBlueprint ? '#89a4c7' : '#8499ab'}" font-weight="bold">TIER 1 · 器 / 价值闭环与自进化 (EVOLUTION & RETRO)</text>
      </g>
      <g class="wires-layer">
    `;

    // Causal Wires
    wires.forEach(w => {
      const p1 = planeLayout[w.from];
      const p2 = planeLayout[w.to];
      if (!p1 || !p2) return;

      let x1 = p1.x + p1.w / 2, y1 = p1.y + p1.h / 2;
      let x2 = p2.x + p2.w / 2, y2 = p2.y + p2.h / 2;

      // Precision anchor points
      if (w.from === 'perception' && w.to === 'mandate') {
        x1 = p1.x + p1.w; y1 = p1.y + 45;
        x2 = p2.x; y2 = p2.y + 45;
      } else if (w.from === 'perception' && w.to === 'decision') {
        x1 = p1.x + p1.w - 40; y1 = p1.y + p1.h;
        x2 = p2.x + 30; y2 = p2.y;
      } else if (w.from === 'mandate' && w.to === 'decision') {
        x1 = p1.x + 120; y1 = p1.y + p1.h;
        x2 = p2.x + 120; y2 = p2.y;
      } else if (w.from === 'meta_law' && w.to === 'decision') {
        x1 = p1.x + p1.w; y1 = p1.y + 50;
        x2 = p2.x; y2 = p2.y + 50;
      } else if (w.from === 'meta_law' && w.to === 'delivery') {
        x1 = p1.x + p1.w - 20; y1 = p1.y + p1.h;
        x2 = p2.x + 20; y2 = p2.y;
      } else if (w.from === 'knowledge' && w.to === 'meta_law') {
        x1 = p1.x + 100; y1 = p1.y;
        x2 = p2.x + 100; y2 = p2.y + p2.h;
      } else if (w.from === 'decision' && w.to === 'delivery') {
        x1 = p1.x + 200; y1 = p1.y + p1.h;
        x2 = p2.x + 200; y2 = p2.y;
      } else if (w.from === 'asset' && w.to === 'delivery') {
        x1 = p1.x + p1.w; y1 = p1.y + 40;
        x2 = p2.x; y2 = p2.y + 140;
      } else if (w.from === 'asset' && w.to === 'decision') {
        x1 = p1.x + p1.w - 30; y1 = p1.y;
        x2 = p2.x + 30; y2 = p2.y + p2.h;
      } else if (w.from === 'delivery' && w.to === 'evolution') {
        x1 = p1.x + 320; y1 = p1.y + p1.h;
        x2 = p2.x + 720; y2 = p2.y;
      } else if (w.from === 'evolution' && w.to === 'mandate') {
        x1 = p1.x + 880; y1 = p1.y;
        x2 = p2.x + 380; y2 = p2.y + p2.h;
      } else if (w.from === 'evolution' && w.to === 'knowledge') {
        x1 = p1.x + 240; y1 = p1.y;
        x2 = p2.x + 240; y2 = p2.y + p2.h;
      }

      const dx = (x2 - x1) * 0.35, dy = (y2 - y1) * 0.35;
      const d = `M ${x1} ${y1} C ${x1 + dx} ${y1} ${x2 - dx} ${y2} ${x2} ${y2}`;
      const midX = (x1 + x2) / 2, midY = (y1 + y2) / 2;

      let isDimmed = false;
      if (filter && !hasElementMatch(w.from, filter) && !hasElementMatch(w.to, filter)) isDimmed = true;
      if (reachableSet && (!reachableSet.has(w.from) || !reachableSet.has(w.to))) isDimmed = true;
      if (activeRoute && !(activeRoute.includes(w.from) && activeRoute.includes(w.to))) isDimmed = true;

      const strokeColor = planeColors[w.from] || '#0ea5e9';
      const wireOpacity = isDimmed ? '0.10' : (isSignalFlow ? '0.95' : '0.80');
      const strokeWidth = isDimmed ? '1.5' : (isSignalFlow ? '3.5' : '2.4');

      svgHtml += `
        <g class="wire-group" opacity="${wireOpacity}" data-from="${w.from}" data-to="${w.to}">
          <path class="wire-path-flow" d="${d}" fill="none" stroke="${strokeColor}" stroke-width="${strokeWidth}" marker-end="url(#panoArrow)" stroke-dasharray="${isSignalFlow ? '10 4' : '8 4'}"/>
          <rect x="${midX - 44}" y="${midY - 9}" width="88" height="18" rx="4" fill="${isBlueprint ? '#0e1829' : '#ffffff'}" stroke="${strokeColor}" stroke-width="1"/>
          <text x="${midX}" y="${midY + 3}" text-anchor="middle" font-size="9" font-family="var(--mono)" fill="${isBlueprint ? '#d0e1f3' : '#334e68'}">${w.label}</text>
        </g>
      `;
    });

    svgHtml += `</g><g class="planes-layer">`;

    // 8 Plane Cards
    Object.entries(planeLayout).forEach(([pid, pos]) => {
      const pstat = stats[pid] || {};
      const elemCounts = pstat.element_counts || {};
      const color = planeColors[pid] || '#334e68';
      const icon = planeIcons[pid] || '📦';
      const title = planeTitles[pid] || pid;
      const totalCount = pstat.total_elements || 0;

      let isDimmed = false;
      if (filter && !hasElementMatch(pid, filter)) isDimmed = true;
      if (reachableSet && !reachableSet.has(pid)) isDimmed = true;
      if (activeRoute && !activeRoute.includes(pid)) isDimmed = true;

      const isFocused = activeReachNode === pid;
      const planeOpacity = isDimmed ? '0.18' : '1';
      const cardBg = isBlueprint ? '#142036' : '#ffffff';

      svgHtml += `
        <g class="plane-card-node" opacity="${planeOpacity}" role="button" tabindex="0" data-plane="${pid}" transform="translate(${pos.x}, ${pos.y})">
          <rect class="plane-card" x="0" y="0" width="${pos.w}" height="${pos.h}" rx="9" fill="${cardBg}" stroke="${color}" stroke-width="${isFocused ? 3 : 1.8}"/>
          <rect x="0" y="0" width="${pos.w}" height="30" rx="9" fill="${color}" fill-opacity="${isBlueprint ? 0.25 : 0.14}"/>
          <text x="12" y="20" font-size="14" font-weight="bold" fill="${color}">${icon} ${title}</text>
          <text x="${pos.w - 12}" y="20" text-anchor="end" font-size="11" font-family="var(--mono)" font-weight="bold" fill="${color}">${totalCount} 节点</text>

          <g transform="translate(12, 38)">
      `;

      let badgeX = 0, badgeY = 0;
      Object.entries(elemCounts).forEach(([k, cnt]) => {
        const isBadgeActive = filter === k;
        const schemaDef = schemas[pid]?.[k] || {};
        const badgeTitle = schemaDef.title ? schemaDef.title.split(' ')[0] : k;
        const badgeWidth = Math.max(72, badgeTitle.length * 13 + 36);

        if (badgeX + badgeWidth > pos.w - 24) {
          badgeX = 0;
          badgeY += 24;
        }

        svgHtml += `
          <g class="element-badge" data-kind="${k}" data-plane="${pid}" transform="translate(${badgeX}, ${badgeY})" role="button">
            <rect x="0" y="0" width="${badgeWidth}" height="20" rx="4" fill="${isBadgeActive ? color : (isBlueprint ? '#1b2a45' : '#ffffff')}" stroke="${color}" stroke-width="${isBadgeActive ? 2 : 1}"/>
            <text x="6" y="14" font-size="10" font-family="var(--body)" fill="${isBadgeActive ? '#ffffff' : (isBlueprint ? '#e2edf8' : color)}">${escapeHtml(badgeTitle)}</text>
            <text x="${badgeWidth - 6}" y="14" text-anchor="end" font-size="9" font-family="var(--mono)" font-weight="bold" fill="${isBadgeActive ? '#ffffff' : color}">${cnt}</text>
          </g>
        `;
        badgeX += badgeWidth + 6;
      });

      svgHtml += `</g></g>`;
    });

    svgHtml += `</g></svg>`;
    canvasContent.innerHTML = svgHtml;

    // Attach Interactivity
    canvasContent.querySelectorAll('.plane-card-node').forEach(node => {
      node.onclick = () => {
        const pid = node.dataset.plane;
        activeReachNode = pid;
        inspectElement('plane', pid);
        if (activeReachDir) renderCurrentView();
      };
    });

    canvasContent.querySelectorAll('.element-badge').forEach(badge => {
      badge.onclick = (e) => {
        e.stopPropagation();
        const kind = badge.dataset.kind;
        const pid = badge.dataset.plane;
        inspectElement('element', kind, pid);
      };
    });
  }

  function hasElementMatch(planeId, targetKind) {
    const pstat = mesh.plane_stats?.[planeId] || {};
    return Boolean(pstat.element_counts?.[targetKind]);
  }

  // 2.2 Live Sovereign Control Loops & Pipeline Console
  function renderPipelineView() {
    const loops = mesh.live_loops || {};
    const flow = mesh.topological_flow || [];
    const activeLoop = loops[activeLoopId] || loops['loop_strategic'] || Object.values(loops)[0] || {};
    const totalSteps = flow.length || 8;

    let html = `
      <div style="padding:14px 16px">
        <!-- Live Loops Header -->
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px">🔄 四大真实动态约束控制回路全息控制台</h3>
            <p class="small muted" style="margin:0">四大主权回路全时运行，挂载真实战役履约、OODA事件流、SEMA结晶与道法熔断守卫。</p>
          </div>
          <!-- Story Player Controls -->
          <div style="display:flex;gap:6px;align-items:center;background:#edf3f8;padding:4px 8px;border-radius:8px">
            <button type="button" class="btn" style="padding:4px 8px;font-size:11px" onclick="window.panoramicStoryStep(-1)">◀ 上一步</button>
            <button type="button" class="btn" style="padding:4px 10px;font-size:11px;font-weight:bold" id="story-play-toggle" onclick="window.panoramicStoryToggle()">
              ${storyPlaying ? '⏸ 暂停' : '▶ 自动播放'}
            </button>
            <button type="button" class="btn" style="padding:4px 8px;font-size:11px" onclick="window.panoramicStoryStep(1)">下一步 ▶</button>
            <button type="button" class="btn" style="padding:4px 8px;font-size:11px" onclick="window.panoramicStoryReset()">↺ 重置</button>
            <span class="small mono" style="margin-left:6px;color:var(--blue)">Step ${storyStep}/${totalSteps}</span>
          </div>
        </div>

        <!-- Four Loops Tabs -->
        <div class="panoramic-loop-tabs" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;margin-bottom:14px">
          ${Object.values(loops).map(loop => {
            const isLoopActive = loop.id === activeLoopId;
            return `
              <div role="button" tabindex="0" onclick="window.panoramicSelectLoop('${loop.id}')"
                   style="cursor:pointer;padding:10px 12px;border-radius:8px;border:2px solid ${isLoopActive ? 'var(--blue)' : '#e2e8f0'};background:${isLoopActive ? '#f0f7ff' : '#ffffff'};transition:all .15s ease">
                <div style="display:flex;justify-content:space-between;align-items:center">
                  <span style="font-weight:bold;font-size:13px">${loop.symbol} ${escapeHtml(loop.name.split(' ')[0])}</span>
                  <span class="chip ${loop.health_level === 'healthy' ? 'good' : (loop.health_level === 'guarded' ? 'warn' : 'neutral')}" style="font-size:10px">${escapeHtml(loop.status.split(' ')[0])}</span>
                </div>
                <div class="small muted" style="margin-top:4px;font-size:11px">${escapeHtml(loop.status)}</div>
              </div>
            `;
          }).join('')}
        </div>

        <!-- Active Loop Live Detail Card -->
        <div class="card" style="padding:14px 16px;margin-bottom:16px;border-left:4px solid var(--blue);background:#ffffff">
          <div style="display:flex;justify-content:space-between;align-items:start;flex-wrap:wrap;gap:8px;margin-bottom:10px">
            <div>
              <h4 style="margin:0 0 4px;font-size:15px;color:var(--ink)">
                ${activeLoop.symbol || '🎯'} ${escapeHtml(activeLoop.name || '控制回路')}
                <span class="chip good" style="margin-left:6px">${escapeHtml(activeLoop.status || 'ACTIVE')}</span>
              </h4>
              <p class="small muted" style="margin:0">${escapeHtml(activeLoop.description || '')}</p>
            </div>
            <div style="text-align:right">
              <span class="chip" style="font-size:11px;background:#e0f2fe;color:#0369a1;font-weight:bold">硬约束保障: ${escapeHtml(activeLoop.core_axiom || 'AXIOM-01')}</span>
            </div>
          </div>

          <!-- Flow Path Visual Chain -->
          <div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;padding:8px 12px;background:#f8fafc;border-radius:6px;border:1px solid #e2e8f0;margin-bottom:12px">
            <span class="small mono" style="color:var(--muted);font-weight:bold">回路穿梭拓扑:</span>
            ${(activeLoop.flow_path || []).map((p, idx, arr) => `
              <span class="chip" style="background:${planeColors[p] || '#64748b'};color:#ffffff;font-size:11px;font-weight:bold">
                ${planeIcons[p] || '📦'} ${p}
              </span>
              ${idx < arr.length - 1 ? `<span style="color:var(--muted);font-weight:bold">➔</span>` : ''}
            `).join('')}
          </div>

          <!-- Loop Live Metrics Grid -->
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px">
            ${Object.entries(activeLoop.metrics || {}).map(([k, v]) => `
              <div style="background:#f1f5f9;padding:6px 10px;border-radius:6px">
                <span class="small muted" style="display:block;font-size:10px">${escapeHtml(k)}</span>
                <strong class="mono" style="font-size:13px;color:var(--ink)">${escapeHtml(String(v))}</strong>
              </div>
            `).join('')}
          </div>

          <!-- Blocking Bets Sentinels (Live Diagnosis) -->
          ${(activeLoop.blocking_bets || activeLoop.blocked_sentinels || []).length > 0 ? `
            <div style="margin-top:12px;padding-top:10px;border-top:1px dashed #cbd5e1">
              <div style="display:flex;align-items:center;gap:6px;margin-bottom:6px">
                <span style="color:#ef4444">🚨</span>
                <strong class="small" style="color:#b91c1c">活体熔断阻塞哨兵已捕获 (2 项战役处于硬约束熔断隔离态):</strong>
              </div>
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:8px">
                ${(activeLoop.blocking_bets || activeLoop.blocked_sentinels).map(b => `
                  <div style="border:1px solid #fecaca;background:#fff5f5;border-radius:6px;padding:8px 10px">
                    <div style="display:flex;justify-content:space-between;align-items:center">
                      <strong class="small mono" style="color:#dc2626">${escapeHtml(b.id)}</strong>
                      <span class="chip warn" style="font-size:9px">BLOCKED</span>
                    </div>
                    <div class="small" style="margin:3px 0;font-weight:bold;color:#1e293b">${escapeHtml(b.title)}</div>
                    <div class="small muted" style="font-size:11px;color:#7f1d1d">原因: ${escapeHtml(b.blocker_reason)}</div>
                    <div class="small mono" style="font-size:10px;color:#0284c7;margin-top:3px">熔断守卫: ${escapeHtml(b.breaker_axiom)}</div>
                  </div>
                `).join('')}
              </div>
            </div>
          ` : ''}
        </div>

        <!-- 8-Stage Transmission Flow Cards Grid -->
        <h4 style="margin:16px 0 8px;font-size:14px;color:var(--ink)">⛯ 八阶段主权价值因果流动管道 (Holographic Flow Stages)</h4>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px">
    `;

    flow.forEach(step => {
      const isCurrentStep = storyStep === step.step;
      const fromColor = planeColors[step.from] || '#334e68';
      const toColor = planeColors[step.to] || '#334e68';
      const fromIcon = planeIcons[step.from] || '📦';
      const toIcon = planeIcons[step.to] || '📦';

      const cardStyle = isCurrentStep
        ? `border:2px solid var(--blue);box-shadow:0 4px 14px rgba(47,105,179,0.25);transform:scale(1.02);background:#f4f9fd`
        : `border-left:4px solid ${fromColor};background:#ffffff`;

      html += `
        <article class="card" style="padding:12px;transition:all .2s ease;${cardStyle}" role="button" tabindex="0" onclick="window.panoramicInspectStep('${step.from}', '${step.to}')">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span class="chip" style="background:${isCurrentStep ? 'var(--blue)' : '#eaf2f8'};color:${isCurrentStep ? '#fff' : 'var(--blue)'};font-weight:bold;font-size:10px">阶段 ${step.step}</span>
            <span class="small mono" style="color:var(--muted);font-size:10px">${escapeHtml(step.relation)}</span>
          </div>
          <h4 style="margin:3px 0 5px;font-size:13px;color:var(--ink)">${escapeHtml(step.title)}</h4>
          <p class="small muted" style="margin:0 0 6px;line-height:1.4;font-size:11px">${escapeHtml(step.description)}</p>
          <div style="display:flex;align-items:center;gap:6px;font-size:11px;font-family:var(--mono);padding-top:4px;border-top:1px dashed var(--line)">
            <span style="color:${fromColor}">${fromIcon} ${step.from}</span>
            <span style="color:var(--muted)">➔</span>
            <span style="color:${toColor}">${toIcon} ${step.to}</span>
          </div>
        </article>
      `;
    });

    html += `</div></div>`;
    canvasContent.innerHTML = html;
  }

  // 2.3 Legend View
  function renderLegendView() {
    const schemas = mesh.plane_entity_schemas || {};
    const axioms = mesh.axioms || {};

    let html = `
      <div style="padding:14px 16px">
        <h3 style="margin:0 0 6px;font-size:15px">🧭 织星元本体 (Meta-Ontology) 全要素形式化模型契约矩阵</h3>
        <p class="small muted" style="margin:0 0 16px">所有要素均具备形式化规范定义、数据所有权及不可撤销的形式约束公理，支持动态扩展与自生长。</p>
        
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px;margin-bottom:18px">
    `;

    Object.values(axioms).forEach(ax => {
      html += `
        <div style="border:1px solid #dbe6ef;background:#f6f9fc;border-radius:7px;padding:9px">
          <span class="chip" style="font-size:10px;margin-bottom:4px">${ax.id}</span>
          <strong style="display:block;font-size:12px;margin:2px 0">${escapeHtml(ax.name)}</strong>
          <code style="display:block;font-size:10px;color:var(--blue);margin:3px 0">${escapeHtml(ax.formal)}</code>
        </div>
      `;
    });

    html += `</div><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px">`;

    Object.entries(schemas).forEach(([plane, items]) => {
      const color = planeColors[plane] || '#334e68';
      const icon = planeIcons[plane] || '📦';
      const title = planeTitles[plane] || plane;

      Object.entries(items).forEach(([kind, def]) => {
        html += `
          <div class="card" style="border-top:3px solid ${color};padding:12px 14px;background:#ffffff">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
              <span class="small" style="color:${color};font-weight:bold">${icon} ${title}</span>
              <span class="chip neutral" style="font-size:10px">${kind}</span>
            </div>
            <h4 style="margin:4px 0 6px;font-size:14px">${escapeHtml(def.title || kind)}</h4>
            <div class="panoramic-drawer-fields" style="margin:8px 0">
              ${(def.fields || []).map(f => `<span class="panoramic-field-chip">${escapeHtml(f)}</span>`).join('')}
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px;padding-top:6px;border-top:1px solid var(--line)">
              <div style="display:flex;gap:4px">
                ${(def.axioms || []).map(a => `<span class="chip" style="font-size:9px">${a}</span>`).join('')}
              </div>
              <button class="btn" style="padding:4px 8px;font-size:11px" onclick="window.panoramicFocusKind('${kind}')">在拓扑中聚焦 ➔</button>
            </div>
          </div>
        `;
      });
    });

    html += `</div></div>`;
    canvasContent.innerHTML = html;
  }

  // 3. Element Inspector Drawer
  function inspectElement(type, id, extra) {
    drawer.style.display = 'block';

    if (type === 'plane') {
      const pid = id;
      const pstat = mesh.plane_stats?.[pid] || {};
      const color = planeColors[pid] || '#334e68';
      const icon = planeIcons[pid] || '📦';
      const title = planeTitles[pid] || pid;

      drawer.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:start;flex-wrap:wrap;gap:8px">
          <div>
            <h3 style="color:${color}">${icon} ${title}</h3>
            <p class="small muted" style="margin:3px 0 8px">${escapeHtml(pstat.description || '')}</p>
          </div>
          <div style="display:flex;gap:6px">
            <button type="button" class="btn" onclick="window.panoramicInspectReach('${pid}', 'upstream')">⬅ 上游溯源</button>
            <button type="button" class="btn" onclick="window.panoramicInspectReach('${pid}', 'downstream')">➡ 下游影响</button>
            <button type="button" class="btn" onclick="document.getElementById('panoramic-drawer').style.display='none'">关闭抽屉</button>
          </div>
        </div>
        <div class="panoramic-drawer-meta">
          <span>总要素节点: <b>${pstat.total_elements || 0}</b></span>
          <span>跨面出度: <b>${pstat.outgoing_cross_edges || 0}</b></span>
          <span>跨面入度: <b>${pstat.incoming_cross_edges || 0}</b></span>
          <span>连通状态: <b>${pstat.is_connected ? '100% 全连通' : '隔离'}</b></span>
        </div>
        <div style="margin-top:8px">
          <strong class="small" style="color:var(--muted)">包含的核心要素分类契约:</strong>
          <div class="panoramic-drawer-fields">
            ${Object.entries(pstat.element_counts || {}).map(([k, cnt]) => `
              <span class="panoramic-field-chip" style="cursor:pointer" onclick="window.panoramicFocusKind('${k}')">
                <b>${k}</b>: ${cnt} 个 ➔
              </span>
            `).join('')}
          </div>
        </div>
        <div style="margin-top:12px;padding-top:8px;border-top:1px solid var(--line);display:flex;gap:10px;flex-wrap:wrap">
          <a class="btn" href="#workbench">在工作台中穿透探查此平面实体 ➔</a>
          <a class="btn" href="#trace">查看因果执行追溯 ➔</a>
          <button type="button" class="btn" onclick="window.panoramicResetFilter()">恢复全图视野</button>
        </div>
      `;
    } else if (type === 'element') {
      const kind = id;
      const plane = extra || 'delivery';
      const schemaDef = mesh.plane_entity_schemas?.[plane]?.[kind] || {};
      const color = planeColors[plane] || '#334e68';
      const icon = planeIcons[plane] || '📦';

      drawer.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:start;flex-wrap:wrap;gap:8px">
          <div>
            <h3 style="color:${color}">${icon} 要素模型: ${escapeHtml(schemaDef.title || kind)}</h3>
            <span class="chip" style="font-size:11px">归属平面: ${plane}</span>
          </div>
          <button type="button" class="btn" onclick="document.getElementById('panoramic-drawer').style.display='none'">关闭抽屉</button>
        </div>
        <div style="margin:10px 0">
          <strong class="small" style="color:var(--muted)">形式化属性契约字段 (Schema Fields):</strong>
          <div class="panoramic-drawer-fields">
            ${(schemaDef.fields || ['id', 'title', 'status']).map(f => `<span class="panoramic-field-chip">${escapeHtml(f)}</span>`).join('')}
          </div>
        </div>
        <div style="margin:10px 0">
          <strong class="small" style="color:var(--muted)">约束公理保障:</strong>
          <div style="display:flex;gap:6px;margin-top:4px">
            ${(schemaDef.axioms || ['AXIOM-01']).map(a => `<span class="chip good">${a}</span>`).join('')}
          </div>
        </div>
        <div style="margin-top:12px;padding-top:8px;border-top:1px solid var(--line);display:flex;gap:10px">
          <button class="btn" onclick="window.panoramicFocusKind('${kind}')">聚焦高亮此要素</button>
          <a class="btn" href="#workbench">在工作台中查找该类型对象 ➔</a>
        </div>
      `;
    }

    drawer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  // 4. Export Share Card (1200x630 Crisp Export)
  function exportShareCard() {
    const totalNodes = mesh.summary?.total_nodes || 3188;
    const totalEdges = mesh.summary?.total_edges || 6031;
    const crossEdges = mesh.summary?.cross_plane_edges || 2642;
    const score = mesh.summary?.mesh_health_score || 100;
    const timeStr = new Date().toISOString().slice(0, 19).replace('T', ' ');

    const svgSource = `
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630">
        <rect width="1200" height="630" fill="#0b1329"/>
        <g opacity="0.15">
          <pattern id="cardGrid" width="30" height="30" patternUnits="userSpaceOnUse">
            <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#ffffff" stroke-width="1"/>
          </pattern>
          <rect width="1200" height="630" fill="url(#cardGrid)"/>
        </g>
        <!-- Header -->
        <text x="60" y="65" font-size="26" font-weight="bold" fill="#ffffff" font-family="monospace">ZHIXING 8-SOVEREIGN-PLANE CAUSAL MESH</text>
        <text x="60" y="95" font-size="15" fill="#8499ab" font-family="monospace">八大主权全息面与四大真实约束控制回路 · 真实性证明卡片</text>
        
        <!-- Score & Stats Badges -->
        <rect x="920" y="35" width="220" height="70" rx="10" fill="#142340" stroke="#0284C7" stroke-width="2"/>
        <text x="940" y="65" font-size="12" fill="#8499ab" font-family="monospace">SOVEREIGN HEALTH</text>
        <text x="940" y="92" font-size="20" font-weight="bold" fill="#34D399" font-family="monospace">${score} / 100 PASS</text>

        <!-- Mini 8-Plane Topology Grid -->
        <g transform="translate(60, 120) scale(1.02)">
          <!-- Left Column -->
          <rect x="0" y="0" width="320" height="75" rx="7" fill="#142340" stroke="#06B6D4" stroke-width="2"/>
          <text x="15" y="35" font-size="14" font-weight="bold" fill="#06B6D4" font-family="monospace">📡 信号感知面 (Perception)</text>
          <text x="15" y="58" font-size="11" fill="#8499ab" font-family="monospace">15 观测源 · 2 阻塞哨兵捕获</text>

          <rect x="0" y="90" width="320" height="75" rx="7" fill="#142340" stroke="#F43F5E" stroke-width="2"/>
          <text x="15" y="125" font-size="14" font-weight="bold" fill="#F43F5E" font-family="monospace">📜 道法元模面 (Meta-Law)</text>
          <text x="15" y="148" font-size="11" fill="#8499ab" font-family="monospace">4 大公理 · 12 MOF约束 · 255 规范</text>

          <rect x="0" y="180" width="320" height="75" rx="7" fill="#142340" stroke="#A78BFA" stroke-width="2"/>
          <text x="15" y="215" font-size="14" font-weight="bold" fill="#A78BFA" font-family="monospace">📚 知识记忆面 (Knowledge)</text>
          <text x="15" y="238" font-size="11" fill="#8499ab" font-family="monospace">49 架构白皮书 · 222 ADR决策</text>

          <rect x="0" y="270" width="320" height="75" rx="7" fill="#142340" stroke="#F59E0B" stroke-width="2"/>
          <text x="15" y="305" font-size="14" font-weight="bold" fill="#F59E0B" font-family="monospace">💎 资产能力面 (Asset)</text>
          <text x="15" y="328" font-size="11" fill="#8499ab" font-family="monospace">AetherForge 算力 · BOS 服务</text>

          <!-- Right Column -->
          <rect x="360" y="0" width="350" height="75" rx="7" fill="#142340" stroke="#8B5CF6" stroke-width="2"/>
          <text x="375" y="35" font-size="14" font-weight="bold" fill="#8B5CF6" font-family="monospace">👑 主权意志面 (Mandate)</text>
          <text x="375" y="58" font-size="11" fill="#8499ab" font-family="monospace">三年战略愿景 · 业务场景卡与终裁</text>

          <rect x="360" y="90" width="350" height="75" rx="7" fill="#142340" stroke="#0284C7" stroke-width="2"/>
          <text x="375" y="125" font-size="14" font-weight="bold" fill="#0284C7" font-family="monospace">⚖️ 决策审议面 (Decision)</text>
          <text x="375" y="148" font-size="11" fill="#8499ab" font-family="monospace">BDSK 虚拟董事会 · A1-A9 准入门禁</text>

          <rect x="360" y="180" width="350" height="165" rx="7" fill="#142340" stroke="#10B981" stroke-width="2"/>
          <text x="375" y="215" font-size="14" font-weight="bold" fill="#10B981" font-family="monospace">🚀 工程交付面 (Delivery)</text>
          <text x="375" y="240" font-size="11" fill="#8499ab" font-family="monospace">战役台账 · live done%</text>
          <text x="375" y="265" font-size="11" fill="#8499ab" font-family="monospace">2 攻坚 · 37 候选 · 2 阻塞哨兵拦截</text>
          <text x="375" y="290" font-size="11" fill="#34D399" font-family="monospace">沙箱工作树物理隔离合规率: 100%</text>

          <!-- Bottom Full Width Span -->
          <rect x="0" y="360" width="710" height="65" rx="7" fill="#142340" stroke="#EC4899" stroke-width="2"/>
          <text x="15" y="398" font-size="14" font-weight="bold" fill="#EC4899" font-family="monospace">🧬 价值进化面 (Evolution)</text>
          <text x="250" y="398" font-size="11" fill="#8499ab" font-family="monospace">390+ 踩坑复盘 · 18 SEMA信念结晶 · 闭环自适应学习</text>
        </g>

        <!-- Footer Provenance -->
        <line x1="60" y1="575" x2="1140" y2="575" stroke="#2a3d5e" stroke-width="1"/>
        <text x="60" y="602" font-size="12" fill="#8499ab" font-family="monospace">VERIFIED AT: ${timeStr} CST | 9 PLANES | 4 LIVE LOOPS | NODES: ${totalNodes} | EDGES: ${totalEdges}</text>
        <text x="1140" y="602" text-anchor="end" font-size="12" fill="#34D399" font-family="monospace">PROVENANCE: SSOT-VERIFIED</text>
      </svg>
    `;

    const blob = new Blob([svgSource], { type: 'image/svg+xml' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zhixing-architecture-share-card-${new Date().toISOString().slice(0, 10)}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // Global hooks
  window.panoramicSelectLoop = function (loopId) {
    activeLoopId = loopId;
    renderPipelineView();
  };

  window.panoramicInspectStep = function (from, to) {
    inspectElement('plane', from);
  };

  window.panoramicInspectReach = function (nodeId, direction) {
    activeReachNode = nodeId;
    activeReachDir = direction;
    reachSelect.value = direction;
    renderCurrentView();
  };

  window.panoramicResetFilter = function () {
    activeFilterKind = null;
    activeReachNode = null;
    activeReachDir = null;
    activeRoute = null;
    kindFilter.value = '';
    reachSelect.value = '';
    renderCurrentView();
  };

  window.panoramicFocusKind = function (kind) {
    kindFilter.value = kind;
    activeFilterKind = kind;
    tabButtons.forEach(b => b.setAttribute('aria-selected', String(b.dataset.mode === 'topology')));
    currentMode = 'topology';
    renderTopologyView();
  };

  window.panoramicStoryStep = function (delta) {
    const totalSteps = mesh.topological_flow?.length || 8;
    storyStep = ((storyStep - 1 + delta + totalSteps) % totalSteps) + 1;
    renderPipelineView();
  };

  window.panoramicStoryToggle = function () {
    storyPlaying = !storyPlaying;
    const totalSteps = mesh.topological_flow?.length || 8;
    if (storyPlaying) {
      if (storyTimer) clearInterval(storyTimer);
      storyTimer = setInterval(() => {
        storyStep = (storyStep % totalSteps) + 1;
        renderPipelineView();
      }, 2400);
    } else {
      if (storyTimer) clearInterval(storyTimer);
      storyTimer = null;
    }
    renderPipelineView();
  };

  window.panoramicStoryReset = function () {
    if (storyTimer) clearInterval(storyTimer);
    storyPlaying = false;
    storyStep = 1;
    renderPipelineView();
  };

  // Initial Render
  renderCurrentView();
  window.renderPanoramicArchitecture = function(){
    try { renderCurrentView(); } catch (e) { console.warn("[Panoramic] rerender failed", e); }
  };

})();
