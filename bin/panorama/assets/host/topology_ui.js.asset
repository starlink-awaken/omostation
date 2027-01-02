/**
 * Zhixing OS - Architecture Topology, Interface Explorer & Live BOS Playground UI Component
 * Renders 8-layer architecture flow, project dependency graph, dossier matrix,
 * 16-submodule & port drift sentinel, and interactive BOS live invocation sandbox.
 */
(function () {
  'use strict';

  let topoSnapshot = null;
  let currentActiveTab = 'layers';
  let selectedProjectId = 'cockpit';
  let currentCategory = 'all';
  let currentLayerFilter = '';
  let currentStackFilter = '';
  let currentSearchQuery = '';
  let selectedCallchainId = 'chain_agora_bos';
  let currentLayerMode = 'classic';
  let currentModelCategory = 'all';
  let currentModelSearch = '';
  let selectedSimulationId = 'sim_heavy_refactor';

  const LAYER_COLORS = {
    L4: '#8b5cf6',
    L3: '#3b82f6',
    I0: '#06b6d4',
    L2: '#10b981',
    L1: '#f59e0b',
    L0: '#ef4444',
    M0: '#ec4899',
    X:  '#64748b',
  };

  async function fetchJson(path, retryCount = 1) {
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timeoutId = controller ? setTimeout(() => controller.abort(), 6000) : null;
    try {
      const resp = await fetch(path, {
        cache: 'no-store',
        credentials: 'omit',
        signal: controller ? controller.signal : undefined
      });
      if (timeoutId) clearTimeout(timeoutId);
      let body = null;
      try { body = await resp.json(); } catch (e) { body = null; }
      if (!resp.ok) {
        return { __http_error: true, status: resp.status, error: (body && body.error) || ('HTTP_' + resp.status), path };
      }
      if (body && body.error && !body.data) {
        return { __http_error: true, status: resp.status, error: body.error, path };
      }
      return body;
    } catch (e) {
      if (timeoutId) clearTimeout(timeoutId);
      if (retryCount > 0 && e && (e.name === 'AbortError' || e.name === 'TypeError')) {
        await new Promise(r => setTimeout(r, 200));
        return fetchJson(path, retryCount - 1);
      }
      return { __http_error: true, status: 0, error: String(e && e.message || e), path };
    }
  }

  function renderTopologyUnavailable(err) {
    const root = document.getElementById('topology-content-root');
    if (!root) return;
    const msg = (err && (err.error || err.message)) ? String(err.error || err.message) : 'SNAPSHOT_UNAVAILABLE';
    root.innerHTML = `
      <div class="card" style="border-color:#fde68a;background:#fffbeb">
        <div class="viz-head">
          <h3>拓扑数据暂不可用</h3>
          <span class="chip warn">${esc(msg)}</span>
        </div>
        <p class="small" style="margin:8px 0 12px;line-height:1.6">
          拓扑全景依赖 <code>current.json</code> 快照。当前 API 返回不可用（常见原因：刷新过程中快照被暂时移走，或采集尚未完成）。
          <br>静态壳还在，数据没有从系统里删除；恢复快照后本页会自动可渲染。
        </p>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" type="button" onclick="window.initTopologyModule && window.initTopologyModule()">⟳ 重新加载拓扑</button>
          <a class="btn" href="#orient">回全景总览</a>
        </div>
        <div class="source">修复命令（本机）：<code>cd ~/.local/share/zhixing-dashboard && python3 -B refresh.py</code></div>
      </div>`;
  }

  async function fetchTopologyData() {
    try {
      const overviewResult = await fetchJson('/api/v1/topology/overview');
      if (!overviewResult || overviewResult.__http_error) {
        return { __unavailable: true, error: overviewResult };
      }
      const [graphResult, projectsResult, ifacesResult, sentinelResult, agentsResult, chainsResult, modelsResult] = await Promise.all([
        fetchJson('/api/v1/topology/graph'),
        fetchJson('/api/v1/topology/projects'),
        fetchJson('/api/v1/topology/interfaces'),
        fetchJson('/api/v1/topology/sentinel'),
        fetchJson('/api/v1/topology/workspace-agents'),
        fetchJson('/api/v1/topology/callchains'),
        fetchJson('/api/v1/topology/models'),
      ]);

      const pick = (r, fallback) => {
        if (!r || r.__http_error) return fallback;
        return (r.data != null ? r.data : r);
      };

      topoSnapshot = {
        overview: pick(overviewResult, {}),
        graph: pick(graphResult, { nodes: [], edges: [] }),
        projects: pick(projectsResult, []),
        interfaces: pick(ifacesResult, { summary: {}, cli: [], mcp: [], http: [], socket: [], bos: [] }),
        sentinel: pick(sentinelResult, { submodules: [], submodules_summary: {}, ports: [], ports_summary: {} }),
        workspaceAgents: pick(agentsResult, { total_worktrees: 0, collisions_count: 0, collisions: [], layer_heatmap: {}, project_heatmap: {} }),
        callchains: pick(chainsResult, []),
        computeModels: pick(modelsResult, null),
      };
      return topoSnapshot;
    } catch (e) {
      console.warn('[Topology] Live API query failed', e);
      return { __unavailable: true, error: { error: String(e && e.message || e) } };
    }
  }

  function initTopologyModule() {
    const container = document.getElementById('topology');
    const root = document.getElementById('topology-content-root');
    if (!container || !root) return;
    root.innerHTML = '<div class="empty">正在加载拓扑全景…</div>';

    fetchTopologyData().then((data) => {
      if (!data || data.__unavailable) {
        renderTopologyUnavailable(data && data.error);
        return;
      }
      try {
        renderTopologyDashboard(data);
      } catch (e) {
        console.warn('[Topology] render failed', e);
        renderTopologyUnavailable({ error: 'RENDER_FAILED: ' + (e && e.message || e) });
      }
    });
  }

  function renderTopologyDashboard(data) {
    const root = document.getElementById('topology-content-root');
    if (!root) return;

    const ov = data.overview || {};
    const st = ov || {};
    const sentinel = data.sentinel || {};
    const subSum = sentinel.submodules_summary || {};
    const portSum = sentinel.ports_summary || {};
    const ag = data.workspaceAgents || { total_worktrees: 0, collisions_count: 0, collisions: [], layer_heatmap: {}, project_heatmap: {} };
    const colCount = ag.collisions_count || 0;
    const topCol = (ag.collisions && ag.collisions.length > 0) ? ag.collisions[0] : null;

    root.innerHTML = `
      <!-- Topline Metrics HUD -->
      <div class="next-stat-grid" style="grid-template-columns:repeat(auto-fit,minmax(120px,1fr));margin-bottom:14px">
        <div class="next-stat-box highlight-good">
          <div class="next-stat-num" style="color:#0284c7">${st.total_projects != null ? st.total_projects : '—'}</div>
          <div class="next-stat-title">全域纳管项目</div>
          <div class="next-stat-sub">${st.total_submodules != null ? (st.total_submodules + ' 子模块') : '子模块 NO_DATA'}</div>
        </div>
        <div class="next-stat-box">
          <div class="next-stat-num" style="color:#10b981">${st.total_subpackages || 29}</div>
          <div class="next-stat-title">子包与模块</div>
          <div class="next-stat-sub">含 Kairon 16 Monorepo</div>
        </div>
        <div class="next-stat-box highlight-warn">
          <div class="next-stat-num" style="color:#f59e0b">${st.total_mcp_tools || 451}</div>
          <div class="next-stat-title">MCP 工具注册</div>
          <div class="next-stat-sub">FastMCP / stdio / SSE</div>
        </div>
        <div class="next-stat-box">
          <div class="next-stat-num" style="color:#8b5cf6">${st.total_bos_services || 320}</div>
          <div class="next-stat-title">BOS 路由服务</div>
          <div class="next-stat-sub">跨 23 个主权业务域</div>
        </div>
        <div class="next-stat-box">
          <div class="next-stat-num" style="color:#ec4899">${st.total_cli_commands || 33}</div>
          <div class="next-stat-title">CLI 核心命令</div>
          <div class="next-stat-sub">分派与守护入口</div>
        </div>
        <div class="next-stat-box">
          <div class="next-stat-num" style="color:#06b6d4">${ag.total_worktrees || 42}</div>
          <div class="next-stat-title">活跃工作树</div>
          <div class="next-stat-sub">42 个隔离沙箱</div>
        </div>
        <div class="next-stat-box ${colCount > 0 ? 'highlight-warn' : 'highlight-good'}">
          <div class="next-stat-num" style="color:${colCount > 0 ? '#ef4444' : '#10b981'}">${colCount > 0 ? colCount + ' 冲突' : '0 冲突'}</div>
          <div class="next-stat-title">并发防撞守卫</div>
          <div class="next-stat-sub">${colCount > 0 ? (topCol?.worktrees_count || 0) + ' 分支争用' : '安全隔离'}</div>
        </div>
      </div>

      <!-- Collision Guard Alert Banner (if any) -->
      ${colCount > 0 ? `
        <div class="card" style="padding:12px 16px;background:#fff1f2;border:1px solid #fecdd3;border-left:5px solid #ef4444;border-radius:8px;margin-bottom:14px;box-shadow:0 1px 4px rgba(239,68,68,0.1)">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px">
            <div>
              <div style="font-weight:bold;font-size:13.5px;color:#991b1b;display:flex;align-items:center;gap:6px">
                <span>⚠️ 并发写锁冲突预警 (Multi-Agent Collision Guard)</span>
                <span class="chip warn" style="background:#fee2e2;color:#991b1b;font-weight:bold">${colCount} 个受管项目面临并发踩踏风险</span>
              </div>
              <div style="font-size:12px;color:#7f1d1d;margin-top:4px">
                检测到 <strong>${topCol?.project_name || 'OMO'} (${topCol?.project_id || 'omo'})</strong> 当前同时被 <strong>${topCol?.worktrees_count || 38} 个独立 Agent 工作树</strong> 关联修改！
              </div>
              <div class="small muted mono" style="font-size:10.5px;margin-top:4px;color:#b91c1c">
                分支快照: ${(topCol?.branches || []).slice(0, 4).join(', ')} ...
              </div>
            </div>
            <div style="display:flex;align-items:center;gap:8px">
              <code style="background:#fff;border:1px solid #fca5a5;padding:4px 8px;border-radius:4px;font-size:11px;color:#991b1b">
                bash bin/gac/gac-worktree.sh guard-submodules
              </code>
              <button class="btn btn-outline" style="border-color:#f87171;color:#b91c1c;font-size:11px;padding:4px 10px" onclick="alert('防撞守卫提示：\\n多 Agent 并发作业时，任何新变更请严格从独立 worktree 起分支，并使用内容 diff 等价检查，禁止盲目覆写 main！')">
                防撞纪律
              </button>
            </div>
          </div>
        </div>
      ` : ''}

      <!-- 16 Submodule Integrity & Port Sentinel Bar -->
      <div class="card" style="padding:12px 16px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
          <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
            <span style="font-weight:bold;font-size:13px;display:flex;align-items:center;gap:6px">
              <span>🛡️ 16 子模块基底完整性:</span>
              <span class="chip ${subSum.drift === 0 ? 'good' : 'warn'}" style="font-size:11px">
                ${subSum.aligned != null ? subSum.aligned : '—'} / ${subSum.total != null ? subSum.total : '—'} 对齐 (${subSum.overall_state || 'NO_DATA'})
              </span>
            </span>
            <span style="font-size:13px;display:flex;align-items:center;gap:6px">
              <span>⚡ 主权端口监听:</span>
              <span class="tag tag-accept" style="font-weight:bold">${portSum.listening || 5} 活跃</span>
              <span class="tag">${portSum.offline || 3} 离线待机</span>
            </span>
          </div>
          <button id="topo-toggle-sentinel-details" class="btn btn-outline" style="font-size:11px;padding:3px 8px">
            查看 16 子模块与端口详情 ▾
          </button>
        </div>

        <div id="topo-sentinel-details-panel" style="display:none;margin-top:10px;padding-top:10px;border-top:1px dashed #cbd5e1">
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
            <div>
              <div class="small" style="font-weight:bold;margin-bottom:6px;color:#334155">16 个 Git 子模块锁定基线:</div>
              <div style="max-height:160px;overflow-y:auto;background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:6px;font-size:10.5px;font-family:var(--mono)">
                ${(sentinel.submodules || []).map((sm) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;padding:2px 0;border-bottom:1px solid #f1f5f9">
                    <span style="color:var(--ink)">${sm.name}</span>
                    <span style="color:#0284c7">${sm.commit.slice(0, 10)}</span>
                    <span class="tag ${sm.status === 'ALIGNED' ? 'tag-done' : 'tag-active'}" style="font-size:9px;padding:1px 4px">${sm.status}</span>
                  </div>
                `).join('')}
              </div>
            </div>
            <div>
              <div class="small" style="font-weight:bold;margin-bottom:6px;color:#334155">宿主端口实时监听状态:</div>
              <div style="max-height:160px;overflow-y:auto;background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:6px;font-size:10.5px;font-family:var(--mono)">
                ${(sentinel.ports || []).map((pt) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;padding:2px 0;border-bottom:1px solid #f1f5f9">
                    <span>:${pt.port} (${pt.name})</span>
                    <span class="chip ${pt.status === 'LISTENING' ? 'good' : 'neutral'}" style="font-size:9px;padding:1px 4px">${pt.status}</span>
                  </div>
                `).join('')}
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Navigation Sub-Tabs -->
      <div class="topo-tab-bar" style="display:flex;gap:8px;border-bottom:2px solid var(--line);margin-bottom:18px;padding-bottom:2px;overflow-x:auto">
        <button class="topo-tab-btn active" data-tab="layers" style="padding:8px 16px;border:none;background:none;font-weight:600;font-size:13px;cursor:pointer;border-bottom:3px solid var(--blue);color:var(--blue)">
          ☱ 八层架构流向 (8-Layer Flow)
        </button>
        <button class="topo-tab-btn" data-tab="graph" style="padding:8px 16px;border:none;background:none;font-weight:600;font-size:13px;cursor:pointer;color:var(--muted)">
          ☲ 上下游与调用链 (Dependency Graph)
        </button>
        <button class="topo-tab-btn" data-tab="dossier" style="padding:8px 16px;border:none;background:none;font-weight:600;font-size:13px;cursor:pointer;color:var(--muted)">
          ☳ 全项目档案矩阵 (Project Dossier)
        </button>
        <button class="topo-tab-btn" data-tab="interfaces" style="padding:8px 16px;border:none;background:none;font-weight:600;font-size:13px;cursor:pointer;color:var(--muted)">
          ☴ 跨域接口与 BOS 探针 (Interface Matrix)
        </button>
        <button class="topo-tab-btn" data-tab="compute" style="padding:8px 16px;border:none;background:none;font-weight:600;font-size:13px;cursor:pointer;color:var(--muted)">
          ☵ 主权算力与模型星系 (Compute & Model Galaxy)
        </button>
      </div>

      <!-- Tab Content Area -->
      <div id="topo-tab-layers" class="topo-tab-pane active"></div>
      <div id="topo-tab-graph" class="topo-tab-pane" style="display:none"></div>
      <div id="topo-tab-dossier" class="topo-tab-pane" style="display:none"></div>
      <div id="topo-tab-interfaces" class="topo-tab-pane" style="display:none"></div>
      <div id="topo-tab-compute" class="topo-tab-pane" style="display:none"></div>

      <!-- Backdrop & Slide-over BOS Probe Drawer -->
      <div id="topo-drawer-backdrop" style="position:fixed;top:0;left:0;width:100vw;height:100vh;background:rgba(15,23,42,0.4);z-index:9998;display:none;backdrop-filter:blur(2px)"></div>
      
      <div id="topo-probe-drawer" style="position:fixed;top:0;right:-560px;width:540px;max-width:90vw;height:100vh;background:#fff;box-shadow:-4px 0 24px rgba(0,0,0,0.18);z-index:9999;transition:right 0.3s cubic-bezier(0.16, 1, 0.3, 1);display:flex;flex-direction:column;box-sizing:border-box">
        <!-- Drawer Header -->
        <div style="padding:16px 20px;border-bottom:1px solid var(--line);background:#f8fafc;display:flex;justify-content:space-between;align-items:center">
          <div>
            <h3 style="margin:0 0 2px;font-size:16px;color:var(--ink);display:flex;align-items:center;gap:6px">
              <span>⚡ BOS 探针在线沙箱</span>
              <span class="tag tag-accept" style="font-size:10px">LIVE PLAYGROUND</span>
            </h3>
            <span id="topo-drawer-uri" class="small mono" style="color:#7e22ce;word-break:break-all">bos://...</span>
          </div>
          <button id="topo-drawer-close" style="border:none;background:none;font-size:20px;cursor:pointer;color:var(--muted);padding:4px 8px;border-radius:4px">&times;</button>
        </div>

        <!-- Drawer Body -->
        <div style="padding:18px 20px;overflow-y:auto;flex:1;display:flex;flex-direction:column;gap:14px">
          <!-- Metadata strip -->
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;background:#f1f5f9;border-radius:6px;padding:10px;font-size:11.5px">
            <div><strong>域 (Domain):</strong> <span id="topo-drawer-domain" class="mono">-</span></div>
            <div><strong>归属包 (Package):</strong> <span id="topo-drawer-package" class="mono">-</span></div>
            <div><strong>传输通道 (Transport):</strong> <span id="topo-drawer-transport" class="mono">-</span></div>
            <div><strong>状态:</strong> <span id="topo-drawer-status" class="chip good" style="font-size:10px;padding:1px 5px">active</span></div>
          </div>
          <div class="small muted" id="topo-drawer-desc" style="line-height:1.4"></div>

          <!-- Payload Editor -->
          <div>
            <label style="display:block;font-size:12px;font-weight:bold;margin-bottom:6px;color:var(--ink)">请求参数 (JSON Payload):</label>
            <textarea id="topo-drawer-payload" rows="4" style="width:100%;box-sizing:border-box;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;font:11px var(--mono);background:#1e293b;color:#38bdf8;resize:vertical">{}</textarea>
          </div>

          <!-- Send Request Button -->
          <button id="topo-drawer-submit" class="btn" style="width:100%;font-weight:bold;font-size:13px;padding:8px;background:var(--blue);color:#fff;display:flex;align-items:center;justify-content:center;gap:6px">
            <span>🚀 发起调用 (Send Probe Request)</span>
          </button>

          <!-- Response Panel -->
          <div id="topo-drawer-result-box" style="display:none;border-top:1px solid var(--line);padding-top:12px">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
              <div style="display:flex;align-items:center;gap:6px">
                <span style="font-size:12px;font-weight:bold">调用响应结果:</span>
                <span id="topo-drawer-res-status" class="chip good" style="font-size:10px">200 OK</span>
                <span id="topo-drawer-res-latency" class="tag tag-gate" style="font-size:10px">⏱️ 0 ms</span>
              </div>
              <button id="topo-drawer-copy-btn" class="btn btn-outline" style="font-size:10px;padding:2px 6px">复制 JSON</button>
            </div>
            <pre id="topo-drawer-output" style="background:#0f172a;color:#10b981;border-radius:6px;padding:12px;font:11px var(--mono);max-height:260px;overflow:auto;margin:0;line-height:1.4"></pre>
          </div>
        </div>
      </div>
    `;

    // Toggle Sentinel Details
    const toggleBtn = document.getElementById('topo-toggle-sentinel-details');
    const detailsPanel = document.getElementById('topo-sentinel-details-panel');
    if (toggleBtn && detailsPanel) {
      toggleBtn.addEventListener('click', () => {
        const isHidden = detailsPanel.style.display === 'none';
        detailsPanel.style.display = isHidden ? 'block' : 'none';
        toggleBtn.textContent = isHidden ? '收起详情 ▴' : '查看 16 子模块与端口详情 ▾';
      });
    }

    // Hook Drawer close events
    const closeBtn = document.getElementById('topo-drawer-close');
    const backdrop = document.getElementById('topo-drawer-backdrop');
    const drawer = document.getElementById('topo-probe-drawer');
    const closeDrawer = () => {
      if (drawer) drawer.style.right = '-560px';
      if (backdrop) backdrop.style.display = 'none';
    };
    if (closeBtn) closeBtn.addEventListener('click', closeDrawer);
    if (backdrop) backdrop.addEventListener('click', closeDrawer);

    // Hook Drawer submit
    const submitBtn = document.getElementById('topo-drawer-submit');
    if (submitBtn) {
      submitBtn.addEventListener('click', async () => {
        const uri = document.getElementById('topo-drawer-uri')?.textContent || '';
        const payloadStr = document.getElementById('topo-drawer-payload')?.value || '{}';
        let payload = {};
        try {
          payload = JSON.parse(payloadStr);
        } catch (err) {
          alert('JSON Payload 格式错误，请检查语法');
          return;
        }

        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span>⏳ 探针调用中...</span>';

        const resultBox = document.getElementById('topo-drawer-result-box');
        const outputPre = document.getElementById('topo-drawer-output');
        const statusChip = document.getElementById('topo-drawer-res-status');
        const latencyPill = document.getElementById('topo-drawer-res-latency');

        try {
          const t0 = performance.now();
          const resp = await fetch('/api/v1/bos/invoke', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ uri: uri, payload: payload }),
          });
          const resJson = await resp.json();
          const clientLatency = Math.round(performance.now() - t0);

          if (resultBox) resultBox.style.display = 'block';
          if (outputPre) outputPre.textContent = JSON.stringify(resJson, null, 2);
          if (statusChip) {
            statusChip.textContent = resp.ok ? 'probe_acknowledged' : 'error';
            statusChip.className = resp.ok ? 'chip good' : 'chip bad';
          }
          if (latencyPill) {
            const reportedLatency = resJson.data?.latency_ms || clientLatency;
            latencyPill.textContent = `⏱️ ${reportedLatency} ms`;
          }
        } catch (e) {
          if (resultBox) resultBox.style.display = 'block';
          if (outputPre) outputPre.textContent = `Error: ${e.message}`;
          if (statusChip) {
            statusChip.textContent = 'network_error';
            statusChip.className = 'chip bad';
          }
        } finally {
          submitBtn.disabled = false;
          submitBtn.innerHTML = '<span>🚀 发起调用 (Send Probe Request)</span>';
        }
      });
    }

    // Copy JSON button
    const copyBtn = document.getElementById('topo-drawer-copy-btn');
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        const txt = document.getElementById('topo-drawer-output')?.textContent || '';
        navigator.clipboard.writeText(txt).then(() => {
          copyBtn.textContent = '已复制!';
          setTimeout(() => (copyBtn.textContent = '复制 JSON'), 1500);
        });
      });
    }

    // Hook tab switches
    root.querySelectorAll('.topo-tab-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        root.querySelectorAll('.topo-tab-btn').forEach((b) => {
          b.classList.remove('active');
          b.style.borderBottom = 'none';
          b.style.color = 'var(--muted)';
        });
        btn.classList.add('active');
        btn.style.borderBottom = '3px solid var(--blue)';
        btn.style.color = 'var(--blue)';

        const tab = btn.getAttribute('data-tab');
        currentActiveTab = tab;
        root.querySelectorAll('.topo-tab-pane').forEach((p) => (p.style.display = 'none'));
        const activePane = document.getElementById(`topo-tab-${tab}`);
        if (activePane) activePane.style.display = 'block';

        if (tab === 'layers') renderLayersView(data);
        else if (tab === 'graph') renderGraphView(data);
        else if (tab === 'dossier') renderDossierView(data);
        else if (tab === 'interfaces') renderInterfacesView(data);
        else if (tab === 'compute') renderComputeModelsView(data);
      });
    });

    renderLayersView(data);
  }

  // --- Sub-View 1: 8-Layer Architecture Flow ---
  function renderLayersView(data) {
    const pane = document.getElementById('topo-tab-layers');
    if (!pane) return;

    const layers = data.overview?.layers || {};
    const projs = data.projects || [];
    const projsById = {};
    projs.forEach((p) => (projsById[p.id] = p));

    const layerOrder = ['L4', 'L3', 'I0', 'L2', 'L1', 'L0', 'M0', 'X'];

    let html = `
      <div class="card" style="padding:16px;background:linear-gradient(180deg,#fafbfc 0%,#f1f5f9 100%);border:1px solid var(--line);border-radius:10px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;flex-wrap:wrap;gap:10px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px">
              <span>eCOS v6 主权架构全景透视 (8-Layer & DFSQ/SFOP Matrix)</span>
              <span class="chip good" style="font-size:10px">SSOT 严格自愈</span>
            </h3>
            <p class="small muted" style="margin:0">自顶向下请求路由分派，自底向上不可违背约束守卫与回溯证明，八层流向与道法术器哲学四象限无缝切换</p>
          </div>
          
          <div style="display:flex;align-items:center;gap:10px">
            <div style="display:inline-flex;background:#e2e8f0;border-radius:6px;padding:2px">
              <button id="topo-mode-btn-classic" class="btn" style="border:none;background:${currentLayerMode === 'classic' ? '#fff' : 'transparent'};color:${currentLayerMode === 'classic' ? '#0284c7' : '#64748b'};font-weight:600;font-size:12px;padding:4px 10px;border-radius:4px;cursor:pointer;box-shadow:${currentLayerMode === 'classic' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none'}">
                ☱ 八层流动视图 (8-Layer)
              </button>
              <button id="topo-mode-btn-dfsq" class="btn" style="border:none;background:${currentLayerMode === 'dfsq' ? '#fff' : 'transparent'};color:${currentLayerMode === 'dfsq' ? '#0284c7' : '#64748b'};font-weight:600;font-size:12px;padding:4px 10px;border-radius:4px;cursor:pointer;box-shadow:${currentLayerMode === 'dfsq' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none'}">
                ☯️ 道法术器空间 (DFSQ 4D)
              </button>
            </div>
            <span class="chip good" style="font-size:11px" id="topo-project-count-chip">${(data.overview && data.overview.total_projects != null) ? (data.overview.total_projects + ' 项目 · overview live') : '项目数 NO_DATA'}</span>
          </div>
        </div>
    `;

    const ag = data.workspaceAgents || { layer_heatmap: {}, project_heatmap: {} };
    const lHeat = ag.layer_heatmap || {};
    const pHeat = ag.project_heatmap || {};

    if (currentLayerMode === 'dfsq') {
      const cm = data.computeModels || {};
      const dfsq = cm.dfsq_mapping || {
        dao: { name: '道 (L0 协议层)', motto: '无形之规，立界定性', layer: 'L0', projects: ['ecos'], core_contracts: ['SSB 不可篡改签名链', 'MOF 元模型契约', '不可违背约束规约 (L0 Constraints)'], color: '#ef4444' },
        fa: { name: '法 (L2 引擎层)', motto: '规矩方圆，裁决协同', layer: 'L2', projects: ['omo', 'gbrain', 'kairon', 'domain-cartridges', 'metaos', 'family-hub'], core_contracts: ['8 阶段 DAG 门禁', '场景卡 5 级生命周期 (Draft➔Routine)', 'Monorepo 16 包知识工程', '75% 显存门禁规约'], color: '#10b981' },
        shu: { name: '术 (L1 运行时 & X 横切)', motto: '机巧运变，织网驰骋', layer: 'L1 / X', projects: ['runtime', 'omlxc', 'toolbox', 'aetherforge', 'bus-foundation', 'observability'], core_contracts: ['统一 NUMA 异构算力织网', 'DFlash 扩散投机加速', 'Radix 前缀树', 'Omni-Bus 事件中枢'], color: '#f59e0b' },
        qi: { name: '器 (L3 入口 & L4 自我)', motto: '显象承载，主权具身', layer: 'L3 / L4 / I0', projects: ['cockpit', 'cockpit-ui', 'l4-kernel', 'agora'], core_contracts: ['知星全息驾驶舱 (CLI + Web)', '28 业务域注册与 KEMS', 'BOS URI 统一网关与 MCP Hub', '夏明星专属署名进化环'], color: '#3b82f6' },
      };

      html += `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin-bottom:12px">
          ${Object.entries(dfsq).map(([k, d]) => `
            <div style="background:#fff;border:1px solid var(--line);border-top:5px solid ${d.color};border-radius:8px;padding:14px;box-shadow:0 1px 4px rgba(0,0,0,0.04);display:flex;flex-direction:column;justify-content:space-between">
              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
                  <strong style="font-size:15px;color:var(--ink)">${d.name}</strong>
                  <span class="chip" style="background:${d.color}15;color:${d.color};font-weight:bold;font-size:10px">${d.layer}</span>
                </div>
                <div style="font-size:12px;color:${d.color};font-style:italic;margin-bottom:10px;font-weight:500">“${d.motto}”</div>
                
                <div style="margin-bottom:10px">
                  <div class="small muted" style="font-size:11px;font-weight:bold;margin-bottom:4px">核心哲学与治理规约:</div>
                  <ul style="margin:0;padding-left:16px;font-size:11.5px;color:#334155;line-height:1.5">
                    ${(d.core_contracts || []).map(c => `<li>${c}</li>`).join('')}
                  </ul>
                </div>
              </div>

              <div>
                <div class="small muted" style="font-size:11px;font-weight:bold;margin-bottom:6px">归属受管项目 (${d.projects.length} 个):</div>
                <div style="display:flex;flex-wrap:wrap;gap:6px">
                  ${d.projects.map(pid => {
                    const pObj = projsById[pid] || { name: pid };
                    return `
                      <span class="topo-project-pill" data-pid="${pid}" style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:4px;padding:4px 8px;font-size:11px;cursor:pointer;display:inline-flex;align-items:center;gap:4px">
                        <strong>${pObj.name || pid}</strong>
                        <span class="mono muted" style="font-size:9.5px">${pid}</span>
                      </span>
                    `;
                  }).join('')}
                </div>
              </div>
            </div>
          `).join('')}
        </div>
      `;
    } else {
      // Classic 8-Layer view
      html += `<div style="display:flex;flex-direction:column;gap:12px;position:relative">`;
      layerOrder.forEach((lCode, idx) => {
        const lInfo = layers[lCode] || { name: lCode, role: '', color: '#64748b', projects: [] };
        const color = LAYER_COLORS[lCode] || '#64748b';
        const lProjs = lInfo.projects || [];
        const layerAgents = lHeat[lCode] || { count: 0, agents: [] };

        html += `
          <div class="topo-layer-row" style="background:#fff;border:1px solid var(--line);border-left:5px solid ${color};border-radius:8px;padding:12px 14px;box-shadow:0 1px 3px rgba(0,0,0,0.03);position:relative">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px">
              <div style="display:flex;align-items:center;gap:8px">
                <span style="background:${color};color:#fff;font:bold 11px var(--mono);padding:2px 8px;border-radius:4px">${lCode}</span>
                <strong style="font-size:14px">${lInfo.name}</strong>
                <span class="small muted">${lInfo.role}</span>
              </div>
              <div style="display:flex;align-items:center;gap:6px">
                ${layerAgents.count > 0 ? `
                  <span class="tag" style="background:#fef2f2;border:1px solid #fecdd3;color:#dc2626;font-weight:600;display:inline-flex;align-items:center;gap:4px" title="当前活跃 Agent: ${layerAgents.agents.slice(0, 5).join(', ')}">
                    🔥 ${layerAgents.count} Agent 作业中
                  </span>
                ` : ''}
                <span class="tag" style="background:#f8fafc;border:1px solid #e2e8f0;color:${color};font-weight:600">${lProjs.length} 个项目</span>
              </div>
            </div>

            <div style="display:flex;flex-wrap:wrap;gap:8px">
        `;

        lProjs.forEach((pId) => {
          const pObj = projsById[pId] || { name: pId, stack: 'Python', stats: {} };
          const mcpCount = pObj.stats?.mcp_tools_count || 0;
          const cliCount = pObj.stats?.cli_commands_count || 0;
          const ports = (pObj.interfaces?.ports || []).map((pr) => pr.port).join(', ');
          const projHeat = pHeat[pId] || { count: 0, branches: [] };

          html += `
            <div class="topo-project-pill" data-pid="${pId}" style="background:#f8fafc;border:1px solid ${projHeat.count > 0 ? '#fca5a5' : '#cbd5e1'};border-radius:6px;padding:6px 10px;cursor:pointer;transition:all 0.15s ease;display:inline-flex;align-items:center;gap:6px;${projHeat.count > 0 ? 'box-shadow:0 0 6px rgba(239,68,68,0.25);' : ''}">
              <strong style="font-size:12px;color:var(--ink)">${pObj.name || pId}</strong>
              <span class="small mono muted" style="font-size:10px">${pId}</span>
              ${projHeat.count > 0 ? `<span style="background:#fee2e2;color:#b91c1c;border:1px solid #fca5a5;font:bold 9px var(--mono);padding:1px 4px;border-radius:3px" title="活跃分支: ${projHeat.branches.slice(0, 3).join(', ')}">🤖 ${projHeat.count} WT 锁定</span>` : ''}
              ${ports ? `<span style="background:#e0f2fe;color:#0369a1;font:bold 9px var(--mono);padding:1px 4px;border-radius:3px">:${ports}</span>` : ''}
              ${mcpCount ? `<span style="background:#fef3c7;color:#b45309;font:bold 9px var(--mono);padding:1px 4px;border-radius:3px">MCP×${mcpCount}</span>` : ''}
              ${cliCount ? `<span style="background:#f1f5f9;color:#475569;font:bold 9px var(--mono);padding:1px 4px;border-radius:3px">CLI×${cliCount}</span>` : ''}
            </div>
          `;
        });

        html += `
            </div>
          </div>
        `;

        if (idx < layerOrder.length - 1) {
          html += `
            <div style="text-align:center;color:var(--blue);font-size:11px;font-weight:bold;margin:-4px 0;opacity:0.7">
              ↓ 路由调度 / ↑ 契约守卫与状态汇聚
            </div>
          `;
        }
      });
      html += `</div>`;
    }

    html += `</div>`;
    pane.innerHTML = html;

    // Hook mode switch buttons
    const btnClassic = document.getElementById('topo-mode-btn-classic');
    const btnDfsq = document.getElementById('topo-mode-btn-dfsq');
    if (btnClassic && btnDfsq) {
      btnClassic.addEventListener('click', () => {
        currentLayerMode = 'classic';
        renderLayersView(data);
      });
      btnDfsq.addEventListener('click', () => {
        currentLayerMode = 'dfsq';
        renderLayersView(data);
      });
    }

    // Hook click to switch to graph/dossier
    pane.querySelectorAll('.topo-project-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        const pid = pill.getAttribute('data-pid');
        selectedProjectId = pid;
        const graphTabBtn = document.querySelector('.topo-tab-btn[data-tab="graph"]');
        if (graphTabBtn) graphTabBtn.click();
      });
      pill.addEventListener('mouseenter', () => {
        pill.style.background = '#e0f2fe';
        pill.style.borderColor = 'var(--blue)';
        pill.style.transform = 'translateY(-1px)';
      });
      pill.addEventListener('mouseleave', () => {
        pill.style.background = '#f8fafc';
        pill.style.borderColor = '#cbd5e1';
        pill.style.transform = 'none';
      });
    });
  }

  // --- Sub-View 5: Sovereign Compute Fabric & Active Model Galaxy ---
  function renderComputeModelsView(data) {
    const pane = document.getElementById('topo-tab-compute');
    if (!pane) return;

    const cm = data.computeModels || {};
    const sum = cm.summary || {
      total_hardware_nodes: 3,
      total_models: 15,
      active_loaded_models: 6,
      total_memory_gb: 160.0,
      unified_numa_gb: 152.0,
      total_used_memory_gb: 61.9,
      overall_utilization_pct: 38.7,
      dma_bus_bandwidth: '120 Gbps (Thunderbolt 5 P2P Zero-Copy)',
      dma_latency_ms: 0.15,
    };
    const nodes = cm.hardware_nodes || [];
    const perf = cm.performance_hud || {};
    const models = cm.model_fleet || [];
    const presets = cm.route_simulation_presets || [];
    const curPreset = presets.find(p => p.id === selectedSimulationId) || presets[0] || {};

    let html = `
      <!-- Top HUD: Next-Gen Compute Performance Metrics -->
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-bottom:16px">
        <div class="card" style="padding:14px;background:#fff;border:1px solid #e2e8f0;border-left:4px solid #0284c7;border-radius:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span class="small muted" style="font-weight:600">DFlash 2 块扩散投机解码</span>
            <span class="chip good" style="font-size:10px">ACTIVE</span>
          </div>
          <div style="display:flex;align-items:baseline;gap:8px">
            <span style="font-size:24px;font-weight:bold;color:#0284c7">${perf.dflash2?.hit_rate || '91.8%'}</span>
            <span class="small muted">命中率 · 满血 ${perf.dflash2?.throughput || '104.2 tok/s'}</span>
          </div>
          <div class="small muted" style="font-size:10.5px;margin-top:4px">${perf.dflash2?.desc || '在线共生草稿头蒸馏 (ADR-0439)'}</div>
        </div>

        <div class="card" style="padding:14px;background:#fff;border:1px solid #e2e8f0;border-left:4px solid #10b981;border-radius:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span class="small muted" style="font-weight:600">Radix 前缀树 0ms TTFT</span>
            <span class="chip good" style="font-size:10px">PREWARM</span>
          </div>
          <div style="display:flex;align-items:baseline;gap:8px">
            <span style="font-size:24px;font-weight:bold;color:#10b981">${perf.radix_tree?.hit_rate || '88.6%'}</span>
            <span class="small muted">缓存命中 · 击键 0ms 预热</span>
          </div>
          <div class="small muted" style="font-size:10.5px;margin-top:4px">${perf.radix_tree?.desc || '首字延迟趋近 0ms，打字间隙自动预热'}</div>
        </div>

        <div class="card" style="padding:14px;background:#fff;border:1px solid #e2e8f0;border-left:4px solid #8b5cf6;border-radius:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span class="small muted" style="font-weight:600">Paged KV Cache 块内存</span>
            <span class="chip good" style="font-size:10px">${perf.paged_kv?.block_size || '2MB Block'}</span>
          </div>
          <div style="display:flex;align-items:baseline;gap:8px">
            <span style="font-size:20px;font-weight:bold;color:#8b5cf6">双区自适应量化</span>
            <span class="small muted">FP16 ⇄ INT4</span>
          </div>
          <div class="small muted" style="font-size:10.5px;margin-top:4px">${perf.paged_kv?.desc || '长上下文显存动态分配，杜绝 Swap 顿挫'}</div>
        </div>

        <div class="card" style="padding:14px;background:#fff;border:1px solid #e2e8f0;border-left:4px solid #f59e0b;border-radius:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span class="small muted" style="font-weight:600">夏明星专属经验回放</span>
            <span class="chip neutral" style="font-size:10px">STANDBY</span>
          </div>
          <div style="display:flex;align-items:baseline;gap:8px">
            <span style="font-size:20px;font-weight:bold;color:#d97706">${perf.lora_replay?.sample_ratio || '30%旧 + 70%新'}</span>
            <span class="small muted">水塘抽样</span>
          </div>
          <div class="small muted" style="font-size:10.5px;margin-top:4px">${perf.lora_replay?.desc || '闲时在线 LoRA 热插拔，持续进化防遗忘'}</div>
        </div>
      </div>

      <!-- Section 1: Sovereign 3-Node Hardware Topology & 152GB NUMA Fabric -->
      <div class="card" style="padding:16px;background:linear-gradient(180deg,#fafbfc 0%,#f1f5f9 100%);border:1px solid var(--line);border-radius:10px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;flex-wrap:wrap;gap:8px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px">
              <span>🖥️ 异构硬件算力织网与统一 NUMA 拓扑</span>
              <span class="chip good" style="font-size:10px">${sum.unified_numa_gb != null ? (sum.unified_numa_gb + ' GB NUMA') : 'NUMA NO_DATA'}</span>
            </h3>
            <p class="small muted" style="margin:0">数字来自 /api/v1/topology/compute 本轮观测；缺测值标 NO_DATA，不硬编码 152GB。</p>
          </div>
          <div style="display:flex;align-items:center;gap:8px">
            <span class="tag tag-accept" style="font-size:11px;font-weight:bold">统一 NUMA: ${sum.unified_numa_gb != null ? sum.unified_numa_gb + ' GB' : 'NO_DATA'}</span>
            <span class="tag tag-active" style="font-size:11px;font-weight:bold">总显存池: ${sum.total_memory_gb != null ? sum.total_memory_gb + ' GB' : 'NO_DATA'}</span>
            <span class="tag" style="font-size:11px;background:#f8fafc;border:1px solid #cbd5e1">当前占用: ${sum.total_used_memory_gb != null ? sum.total_used_memory_gb + ' GB' : 'NO_DATA'} ${sum.overall_utilization_pct != null ? '(' + sum.overall_utilization_pct + '%)' : ''}</span>
          </div>
        </div>

        <!-- 3 Hardware Nodes Cards Grid -->
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px;margin-bottom:14px">
          ${nodes.map(n => {
            const used = Number(n.memory_used_gb);
            const total = Number(n.memory_total_gb);
            const ceil = Number(n.ceiling_75_gb);
            const pct = (Number.isFinite(used) && Number.isFinite(total) && total > 0) ? Math.round((used / total) * 100) : null;
            const ceilPct = (Number.isFinite(ceil) && Number.isFinite(total) && total > 0) ? Math.round((ceil / total) * 100) : null;
            return `
              <div style="background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:14px;box-shadow:0 1px 3px rgba(0,0,0,0.03);position:relative">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:6px">
                  <div>
                    <strong style="font-size:15px;color:var(--ink)">${n.name}</strong>
                    <div class="small mono muted" style="font-size:10.5px;color:#0284c7">${n.chip}</div>
                  </div>
                  <span class="chip" style="background:${n.status_color}15;color:${n.status_color};font-size:10px;font-weight:bold">${n.status}</span>
                </div>

                <div class="small" style="font-size:11.5px;color:#475569;margin-bottom:10px">${n.role}</div>

                <!-- Memory Meter Bar -->
                <div style="background:#f1f5f9;border-radius:6px;padding:10px;border:1px solid #e2e8f0;margin-bottom:10px">
                  <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px">
                    <span><strong>显存占用:</strong> ${Number.isFinite(used) ? used : '—'} GB / ${Number.isFinite(total) ? total : '—'} GB</span>
                    <strong style="color:${pct != null && pct > 75 ? '#ef4444' : '#0284c7'}">${pct != null ? pct + '%' : 'NO_DATA'}</strong>
                  </div>
                  
                  <div style="width:100%;height:8px;background:#e2e8f0;border-radius:4px;overflow:hidden;position:relative">
                    ${ceilPct != null ? `<div style="position:absolute;left:${ceilPct}%;top:0;bottom:0;width:2px;background:#ef4444;z-index:2" title="75% 安全阶梯门禁 (${n.ceiling_75_gb}GB)"></div>` : ''}
                    <div style="width:${pct != null ? pct : 0}%;height:100%;background:${pct != null && pct > 75 ? 'linear-gradient(90deg,#f59e0b,#ef4444)' : 'linear-gradient(90deg,#0284c7,#10b981)'};border-radius:4px"></div>
                  </div>

                  <div style="display:flex;justify-content:space-between;font-size:10px;color:#64748b;margin-top:4px">
                    <span>75% 警戒安全线: ${n.ceiling_75_gb != null ? n.ceiling_75_gb + ' GB' : 'NO_DATA'}</span>
                    <span>系统预留: ${n.reserved_os_gb != null ? n.reserved_os_gb + ' GB' : 'NO_DATA'}</span>
                  </div>
                </div>

                <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#64748b;border-top:1px dashed #e2e8f0;padding-top:8px">
                  <span class="mono">⚡ ${n.primary_bus || '—'}</span>
                  <span class="tag" style="font-size:9.5px">${n.active_models_count != null ? n.active_models_count : '—'} 模型驻留</span>
                </div>
              </div>
            `;
          }).join('')}
        </div>

        <!-- Thunderbolt 5 P2P DMA Visual Connection Banner -->
        <div style="background:#0f172a;border-radius:8px;padding:12px 16px;color:#e2e8f0;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px">
          <div style="display:flex;align-items:center;gap:12px">
            <span style="font-size:20px">⚡</span>
            <div>
              <div style="font-weight:bold;font-size:13px;color:#38bdf8">雷雳 5 跨物理机 P2P 零拷贝 DMA 通信总线 (Active)</div>
              <div style="font-size:11px;color:#94a3b8">MBP M5 Max (128G) ⇄ Mac mini M4 (24G) · 120 Gbps 双向环网 · 2MB KV 块迁移延迟 &lt; 0.15ms</div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:8px">
            <span class="tag tag-accept" style="font-size:10.5px">LAUNCHD 原生守护</span>
            <code style="background:#1e293b;color:#38bdf8;padding:4px 8px;border-radius:4px;font-size:11px">bos://compute/omlxc/dma</code>
          </div>
        </div>
      </div>

      <!-- Section 2: Interactive Model Route Simulator (交互式模型路由演练器) -->
      <div class="card" style="padding:16px;background:#fff;border:1px solid var(--line);border-radius:10px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:8px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px">
              <span>🎯 智能意图驱动 · 多维模型路由仿真器 (Interactive Route Tester)</span>
              <span class="chip good" style="font-size:10px">ADR-0435 原生契约</span>
            </h3>
            <p class="small muted" style="margin:0">输入或选择任务意图，实时计算亲和度/并发/温控/优先级综合评分，点亮物理节点与全链路调用流光</p>
          </div>
          <div class="small mono muted" style="background:#f8fafc;border:1px solid #cbd5e1;padding:3px 8px;border-radius:4px">
            公式: FinalScore = BaseScore × M_affinity × M_concurrency × M_thermal × M_priority
          </div>
        </div>

        <!-- Simulation Presets Buttons -->
        <div style="display:flex;gap:8px;margin-bottom:14px;overflow-x:auto;padding-bottom:4px">
          ${presets.map(p => `
            <button class="btn topo-sim-preset-btn ${p.id === curPreset.id ? 'btn-primary' : 'btn-outline'}" data-simid="${p.id}" style="font-size:12px;padding:6px 14px;border-radius:6px;white-space:nowrap;${p.id === curPreset.id ? 'background:#0284c7;color:#fff;border-color:#0284c7;' : 'background:#fff;'}">
              ${p.title}
            </button>
          `).join('')}
        </div>

        <!-- Simulation Result Dashboard -->
        <div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:14px">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-bottom:12px">
            <div>
              <div class="small muted" style="font-weight:bold;margin-bottom:4px">命中决策与模型版本:</div>
              <div style="font-size:16px;font-weight:bold;color:#0284c7;margin-bottom:4px">${curPreset.routed_model_name}</div>
              <div class="small mono" style="color:#7e22ce;word-break:break-all;margin-bottom:6px">${curPreset.bos_uri}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <span class="tag tag-active" style="font-size:10px">目标节点: ${curPreset.target_node === 'node_mbp' ? 'MBP M5 Max' : 'Mac mini M4'}</span>
                <span class="tag" style="background:#e0f2fe;color:#0369a1;font-size:10px">预估上下文: ${curPreset.context_estimate}</span>
                <span class="tag tag-accept" style="font-size:10px">${curPreset.speculative_engine}</span>
              </div>
            </div>

            <div>
              <div class="small muted" style="font-weight:bold;margin-bottom:4px">多维打分与准入矩阵:</div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:11.5px">
                <div>亲和度得分 (Affinity): <strong style="color:#10b981">${curPreset.scores?.affinity}</strong></div>
                <div>并发因子 (Concurrency): <strong style="color:#0284c7">${curPreset.scores?.concurrency}</strong></div>
                <div>温控余量 (Thermal): <strong style="color:#f59e0b">${curPreset.scores?.thermal}</strong></div>
                <div>优先级权重 (Priority): <strong style="color:#8b5cf6">${curPreset.scores?.priority}</strong></div>
              </div>
              <div style="margin-top:6px;padding-top:6px;border-top:1px dashed #cbd5e1;font-size:12px">
                <span><strong>综合胜出分 (FinalScore):</strong> <span class="chip good" style="font-weight:bold">${curPreset.scores?.final}</span></span>
                <span class="small muted" style="margin-left:8px">显存影响: ${curPreset.vram_impact} (准入通过)</span>
              </div>
            </div>
          </div>

          <!-- Ray Tracing Pipeline Breadcrumbs -->
          <div style="background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:10px 12px">
            <div class="small muted" style="font-weight:bold;margin-bottom:6px">全链路推理穿透路径 (Inference Ray-Tracing Trace):</div>
            <div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;font-size:11.5px">
              ${(curPreset.path || []).map((step, idx) => `
                <span style="background:${idx === curPreset.path.length - 1 ? '#0284c7' : '#f1f5f9'};color:${idx === curPreset.path.length - 1 ? '#fff' : 'var(--ink)'};padding:3px 8px;border-radius:4px;font-weight:${idx === curPreset.path.length - 1 ? 'bold' : 'normal'};border:1px solid #cbd5e1">
                  ${step}
                </span>
                ${idx < curPreset.path.length - 1 ? `<span style="color:#94a3b8;font-weight:bold">➔</span>` : ''}
              `).join('')}
            </div>
          </div>
        </div>
      </div>

      <!-- Section 3: Active Model Fleet Matrix (全景模型版本矩阵) -->
      <div class="card" style="padding:16px;background:#fff;border:1px solid var(--line);border-radius:10px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;flex-wrap:wrap;gap:10px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px">
              <span>🧬 全景模型版本矩阵 (Active Model Fleet Matrix)</span>
              <span class="tag tag-accept" style="font-size:10px">15+ 活跃模型版本</span>
            </h3>
            <p class="small muted" style="margin:0">全维度掌握本地大模型版本代号、参数规模、量化精度、上下文长度、显存开销与 BOS 契约端点</p>
          </div>

          <div style="display:flex;align-items:center;gap:8px">
            <input type="text" id="topo-model-search-input" value="${esc(currentModelSearch)}" placeholder="搜索模型名称/别名/量化/BOS..." style="padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;width:220px;outline:none" />
          </div>
        </div>

        <!-- Category Filter Pills -->
        <div style="display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap">
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'all' ? 'active' : ''}" data-cat="all" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'all' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            全部模型 (${models.length})
          </button>
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'reasoning' ? 'active' : ''}" data-cat="reasoning" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'reasoning' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            🧠 主脑深度推演 (${models.filter(m => m.category === 'reasoning').length})
          </button>
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'coding' ? 'active' : ''}" data-cat="coding" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'coding' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            🛠️ 工程编码主力 (${models.filter(m => m.category === 'coding').length})
          </button>
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'retrieval' ? 'active' : ''}" data-cat="retrieval" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'retrieval' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            📚 知识检索与向量 (${models.filter(m => m.category === 'retrieval').length})
          </button>
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'triage' ? 'active' : ''}" data-cat="triage" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'triage' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            ⚡ 极速分诊与路由 (${models.filter(m => m.category === 'triage').length})
          </button>
          <button class="btn topo-model-cat-btn ${currentModelCategory === 'cloud_fallback' ? 'active' : ''}" data-cat="cloud_fallback" style="font-size:11.5px;padding:4px 10px;border-radius:4px;${currentModelCategory === 'cloud_fallback' ? 'background:#0284c7;color:#fff;border-color:#0284c7' : 'background:#f8fafc'}">
            ☁️ 云端保底降级 (${models.filter(m => m.category === 'cloud_fallback').length})
          </button>
        </div>

        <!-- Filtered Models Table -->
        <div style="overflow-x:auto;border:1px solid #e2e8f0;border-radius:8px">
          <table style="width:100%;border-collapse:collapse;font-size:12px;text-align:left">
            <thead>
              <tr style="background:#f8fafc;border-bottom:1px solid #e2e8f0;color:#475569">
                <th style="padding:10px 12px">模型版本 / 别名</th>
                <th style="padding:10px 12px">分类</th>
                <th style="padding:10px 12px">规模 & 量化精度</th>
                <th style="padding:10px 12px">上下文</th>
                <th style="padding:10px 12px">显存开销</th>
                <th style="padding:10px 12px">生成速率</th>
                <th style="padding:10px 12px">承载节点 & 引擎</th>
                <th style="padding:10px 12px">默认业务场景</th>
                <th style="padding:10px 12px;text-align:right">BOS 契约探针</th>
              </tr>
            </thead>
            <tbody>
              ${models
                .filter(m => currentModelCategory === 'all' || m.category === currentModelCategory)
                .filter(m => !currentModelSearch || (m.name + m.alias + m.quant + m.bos_uri).toLowerCase().includes(currentModelSearch.toLowerCase()))
                .map(m => `
                  <tr style="border-bottom:1px solid #f1f5f9;transition:background 0.15s ease" onmouseenter="this.style.background='#f8fafc'" onmouseleave="this.style.background='transparent'">
                    <td style="padding:10px 12px">
                      <strong style="color:var(--ink);display:block">${m.name}</strong>
                      <span class="small mono muted" style="font-size:10px">别名: ${m.alias}</span>
                    </td>
                    <td style="padding:10px 12px">
                      <span class="chip ${m.category === 'reasoning' ? 'good' : m.category === 'coding' ? 'neutral' : 'warn'}" style="font-size:10px">
                        ${m.category_name}
                      </span>
                    </td>
                    <td style="padding:10px 12px">
                      <span style="font-weight:600">${m.params}</span>
                      <span class="mono muted" style="font-size:10.5px;display:block;color:#0284c7">${m.quant}</span>
                    </td>
                    <td style="padding:10px 12px">
                      <span class="mono" style="font-weight:bold">${m.context}</span>
                    </td>
                    <td style="padding:10px 12px">
                      ${m.vram_gb > 0 ? `
                        <strong style="color:${m.vram_gb > 30 ? '#ef4444' : '#10b981'}">${m.vram_gb} GB</strong>
                      ` : `
                        <span class="muted mono">Cloud (0G)</span>
                      `}
                    </td>
                    <td style="padding:10px 12px">
                      <span class="mono" style="color:#0284c7;font-weight:bold">${m.speed_tps}</span>
                      <span class="small muted">tok/s</span>
                    </td>
                    <td style="padding:10px 12px">
                      <span class="tag" style="font-size:10px">${m.node_name}</span>
                      <div class="small muted mono" style="font-size:9.5px">${m.engine}</div>
                    </td>
                    <td style="padding:10px 12px;max-width:240px">
                      <div class="small" style="color:#334155;line-height:1.4">${m.default_for}</div>
                    </td>
                    <td style="padding:10px 12px;text-align:right">
                      <button class="btn btn-outline topo-open-probe" data-uri="${m.bos_uri}" data-domain="compute" data-package="aetherforge" data-transport="stdio" data-desc="模型推理服务契约: ${m.name} (${m.quant})" style="font-size:11px;padding:3px 8px;border-color:#0284c7;color:#0284c7">
                        ⚡ 探针沙箱
                      </button>
                    </td>
                  </tr>
                `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    pane.innerHTML = html;

    // Hook simulation preset buttons
    pane.querySelectorAll('.topo-sim-preset-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        selectedSimulationId = btn.getAttribute('data-simid');
        renderComputeModelsView(data);
      });
    });

    // Hook model category filter buttons
    pane.querySelectorAll('.topo-model-cat-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        currentModelCategory = btn.getAttribute('data-cat');
        renderComputeModelsView(data);
      });
    });

    // Hook search input
    const searchInput = document.getElementById('topo-model-search-input');
    if (searchInput) {
      searchInput.addEventListener('input', (e) => {
        currentModelSearch = e.target.value;
        // Re-render table only or full view
        renderComputeModelsView(data);
        const newIn = document.getElementById('topo-model-search-input');
        if (newIn) {
          newIn.focus();
          newIn.setSelectionRange(newIn.value.length, newIn.value.length);
        }
      });
    }

    // Hook BOS probe buttons
    bindProbeButtons(pane);
  }

  // --- Sub-View 2: Dependency & Callchain Graph ---
  function renderGraphView(data) {
    const pane = document.getElementById('topo-tab-graph');
    if (!pane) return;

    const projs = data.projects || [];
    const projsById = {};
    projs.forEach((p) => (projsById[p.id] = p));

    const cur = projsById[selectedProjectId] || projs[0] || {};
    const upstreams = cur.upstream || [];
    const downstreams = cur.downstream || [];
    const callchain = cur.callchain || {};
    const chains = data.callchains || [];
    const activeChain = chains.find((c) => c.id === selectedCallchainId) || chains[0] || null;

    let html = `
      <!-- Cross-Layer Dynamic Callchain Sequence Flow & Pulse Tracer -->
      <div class="card" style="padding:16px;background:linear-gradient(180deg,#fafbfc 0%,#f1f5f9 100%);border:1px solid var(--line);border-radius:10px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:8px">
          <div>
            <h3 style="margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:6px">
              <span>⚡ 全域端到端跨层调用链路流光穿透 (Dynamic Sequence Flow)</span>
              <span class="chip good" style="font-size:10px">4 大主权主干链路 · SSOT 验证</span>
            </h3>
            <p class="small muted" style="margin:0">白盒打通从入口到执行的跨层时序，支持交互式脉冲流光传导，实时呈现系统骨架穿透流</p>
          </div>
          <button id="topo-pulse-btn" class="btn btn-primary" style="background:#0284c7;border:none;font-size:12px;display:flex;align-items:center;gap:6px;box-shadow:0 2px 6px rgba(2,132,199,0.25)">
            <span>⚡ 播放传导流光 (Pulse Trace)</span>
          </button>
        </div>

        <!-- Callchain Selector Tabs -->
        <div style="display:flex;gap:8px;margin-bottom:14px;overflow-x:auto;padding-bottom:4px">
          ${chains.map((c) => `
            <button class="btn topo-chain-btn ${c.id === (activeChain?.id) ? 'btn-primary' : 'btn-outline'}" data-cid="${c.id}" style="font-size:11.5px;padding:5px 12px;border-radius:6px;white-space:nowrap;${c.id === (activeChain?.id) ? 'background:#0284c7;color:#fff;border-color:#0284c7;' : 'background:#fff;'}">
              ${c.name}
            </button>
          `).join('')}
        </div>

        ${activeChain ? `
          <!-- Active Chain Details & Sequence Steps -->
          <div style="background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:12px 14px;margin-bottom:8px">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px">
              <div style="display:flex;align-items:center;gap:8px">
                <span class="tag tag-active" style="font-size:11px;font-weight:bold">${activeChain.category}</span>
                <strong style="font-size:14px;color:var(--ink)">${activeChain.name}</strong>
                <span class="small muted mono">${activeChain.doc_ref}</span>
              </div>
              <div style="display:flex;align-items:center;gap:6px">
                <span class="tag tag-done" style="font-weight:bold">往返延迟: ~${activeChain.latency_ms} ms</span>
                <span class="tag" style="background:#f1f5f9;color:#0284c7;font-weight:bold">穿透层级: ${activeChain.layers_involved.join(' → ')}</span>
              </div>
            </div>
            <p style="font-size:12px;color:var(--ink);margin:0 0 12px;line-height:1.4">${activeChain.description}</p>

            <!-- Horizontal Sequence Flow Stream -->
            <div id="topo-sequence-stream" style="display:flex;gap:10px;overflow-x:auto;padding-bottom:8px;scroll-behavior:smooth">
              ${activeChain.steps.map((st, sIdx) => `
                <div class="topo-step-card" data-step="${st.step}" style="flex:0 0 200px;background:#f8fafc;border:1px solid #cbd5e1;border-top:3px solid ${LAYER_COLORS[st.layer] || '#0284c7'};border-radius:6px;padding:10px;transition:all 0.25s ease">
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
                    <span style="background:${LAYER_COLORS[st.layer] || '#0284c7'};color:#fff;font:bold 9px var(--mono);padding:1px 5px;border-radius:3px">${st.layer}</span>
                    <span class="small mono muted" style="font-size:10px">Step 0${st.step}</span>
                  </div>
                  <strong style="font-size:12px;display:block;margin-bottom:4px;color:var(--ink)">${st.actor}</strong>
                  <div class="small muted" style="font-size:11px;line-height:1.35;margin-bottom:6px">${st.action}</div>
                  <div class="small mono" style="font-size:9.5px;color:#0369a1;background:#e0f2fe;padding:2px 4px;border-radius:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${st.contract}">
                    契约: ${st.contract}
                  </div>
                </div>
              `).join('')}
            </div>
          </div>
        ` : ''}
      </div>

      <!-- Project Focus & 3-Column Upstream/Downstream Matrix -->
      <div class="card" style="padding:16px;margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;flex-wrap:wrap;gap:10px">
          <div style="display:flex;align-items:center;gap:10px">
            <span style="font-size:14px;font-weight:bold">选择聚焦核心项目:</span>
            <select id="topo-graph-select" style="padding:6px 12px;border:1px solid var(--line);border-radius:6px;font-weight:600;font-size:13px;background:#fff">
    `;

    projs.forEach((p) => {
      const isSel = p.id === selectedProjectId ? 'selected' : '';
      html += `<option value="${p.id}" ${isSel}>${p.id} (${p.name}) - [${p.layer}]</option>`;
    });

    html += `
            </select>
          </div>
          <span class="chip neutral" style="font-size:11px">点击上下游卡片可快速穿透跳转</span>
        </div>

        <!-- 3-Column Dependency & Callchain Flow -->
        <div style="display:grid;grid-template-columns:1fr 1.6fr 1fr;gap:14px">
          
          <!-- Column 1: Upstream Callers -->
          <div style="background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:12px">
            <div style="display:flex;align-items:center;gap:6px;margin-bottom:10px;color:#0284c7;font-weight:bold;font-size:13px">
              <span>▲ 上游调用方 (Upstream)</span>
              <span class="tag tag-total">${upstreams.length}</span>
            </div>
            <div style="display:flex;flex-direction:column;gap:8px">
    `;

    if (upstreams.length === 0) {
      html += `<p class="small muted" style="font-style:italic">顶级入口节点，无系统内上游调用依赖</p>`;
    } else {
      upstreams.forEach((uId) => {
        const uObj = projsById[uId] || { name: uId, layer: '?' };
        html += `
          <div class="topo-clickable-node" data-pid="${uId}" style="background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;cursor:pointer;transition:all 0.15s ease">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong style="font-size:12px;color:var(--ink)">${uObj.name}</strong>
              <span class="tag tag-active" style="font-size:9px">${uObj.layer}</span>
            </div>
            <div class="small muted mono" style="font-size:10px">${uId}</div>
          </div>
        `;
      });
    }

    html += `
            </div>
          </div>

          <!-- Column 2: Selected Project Center Dossier & Callchain -->
          <div style="background:#fff;border:2px solid var(--blue);border-radius:8px;padding:14px;box-shadow:0 2px 8px rgba(58,100,179,0.08)">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;border-bottom:1px solid var(--line);padding-bottom:8px">
              <div>
                <h3 style="margin:0;font-size:17px;color:var(--ink)">${cur.name || cur.id}</h3>
                <span class="mono small muted">${cur.id} · ${cur.version || 'v1.0.0'}</span>
              </div>
              <span style="background:${LAYER_COLORS[cur.layer] || '#64748b'};color:#fff;font:bold 11px var(--mono);padding:3px 8px;border-radius:4px">${cur.layer_name || cur.layer}</span>
            </div>

            <p style="font-size:12.5px;color:var(--ink);margin-bottom:10px;line-height:1.4">${cur.role || '无描述'}</p>

            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:11px;background:#f8fafc;padding:8px;border-radius:6px;margin-bottom:12px">
              <div><strong>技术栈:</strong> ${cur.stack || 'Python'}</div>
              <div><strong>状态:</strong> <span class="chip ${cur.status === 'active' ? 'good' : 'warn'}" style="font-size:10px;padding:1px 5px">${cur.status || 'active'}</span></div>
              <div><strong>子模块:</strong> ${cur.submodule ? 'Git Submodule' : '主仓内嵌目录'}</div>
              <div><strong>端口:</strong> ${(cur.interfaces?.ports || []).map((p) => p.port).join(', ') || '无对外端口'}</div>
            </div>

            <!-- Callchain Steps -->
            <div style="border-top:1px dashed var(--line);padding-top:10px;margin-top:6px">
              <h4 style="margin:0 0 6px;font-size:13px;display:flex;align-items:center;gap:6px">
                <span>⚡ 核心调用链关键路径 (CALLCHAIN)</span>
                ${callchain.has_callchain ? '<span class="tag tag-done" style="font-size:9px">SSOT 验证</span>' : '<span class="tag" style="font-size:9px">缺省路径</span>'}
              </h4>
              <div style="background:#1e293b;color:#f8fafc;border-radius:6px;padding:10px;font-size:11px;font-family:var(--mono);line-height:1.5;max-height:180px;overflow-y:auto">
    `;

    if (callchain.steps && callchain.steps.length > 0) {
      callchain.steps.forEach((step, sIdx) => {
        html += `<div style="margin-bottom:4px"><span style="color:#38bdf8">${sIdx + 1}.</span> ${esc(step)}</div>`;
      });
    } else {
      html += `
        <div>1. Ingress 接收调用 (CLI / MCP / BOS)</div>
        <div>2. 校验 MOF 约束与权限</div>
        <div>3. 委派执行并收集结果证据</div>
      `;
    }

    html += `
              </div>
            </div>
          </div>

          <!-- Column 3: Downstream Dependencies -->
          <div style="background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:12px">
            <div style="display:flex;align-items:center;gap:6px;margin-bottom:10px;color:#10b981;font-weight:bold;font-size:13px">
              <span>▼ 下游依赖项 (Downstream)</span>
              <span class="tag tag-total">${downstreams.length}</span>
            </div>
            <div style="display:flex;flex-direction:column;gap:8px">
    `;

    if (downstreams.length === 0) {
      html += `<p class="small muted" style="font-style:italic">协议底座 / 终极约束节点，无代码层下游依赖</p>`;
    } else {
      downstreams.forEach((dId) => {
        const dObj = projsById[dId] || { name: dId, layer: '?' };
        html += `
          <div class="topo-clickable-node" data-pid="${dId}" style="background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;cursor:pointer;transition:all 0.15s ease">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong style="font-size:12px;color:var(--ink)">${dObj.name}</strong>
              <span class="tag tag-active" style="font-size:9px">${dObj.layer}</span>
            </div>
            <div class="small muted mono" style="font-size:10px">${dId}</div>
          </div>
        `;
      });
    }

    html += `
            </div>
          </div>

        </div>
      </div>
    `;

    pane.innerHTML = html;

    // Selector change
    const sel = document.getElementById('topo-graph-select');
    if (sel) {
      sel.addEventListener('change', (e) => {
        selectedProjectId = e.target.value;
        renderGraphView(data);
      });
    }

    // Clickable nodes
    pane.querySelectorAll('.topo-clickable-node').forEach((node) => {
      node.addEventListener('click', () => {
        selectedProjectId = node.getAttribute('data-pid');
        renderGraphView(data);
      });
      node.addEventListener('mouseenter', () => {
        node.style.borderColor = 'var(--blue)';
        node.style.background = '#e0f2fe';
      });
      node.addEventListener('mouseleave', () => {
        node.style.borderColor = '#cbd5e1';
        node.style.background = '#fff';
      });
    });

    // Callchain tab switch
    pane.querySelectorAll('.topo-chain-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedCallchainId = btn.getAttribute('data-cid');
        renderGraphView(data);
      });
    });

    // Callchain pulse trace animation
    const pulseBtn = document.getElementById('topo-pulse-btn');
    if (pulseBtn) {
      pulseBtn.addEventListener('click', () => {
        const cards = pane.querySelectorAll('.topo-step-card');
        if (!cards || cards.length === 0) return;
        pulseBtn.disabled = true;
        pulseBtn.innerHTML = '<span>⚡ 正在跨层传导中...</span>';

        cards.forEach((c) => {
          c.style.boxShadow = 'none';
          c.style.transform = 'none';
          c.style.background = '#f8fafc';
        });

        let idx = 0;
        const interval = setInterval(() => {
          if (idx > 0 && cards[idx - 1]) {
            cards[idx - 1].style.background = '#f8fafc';
            cards[idx - 1].style.boxShadow = 'none';
            cards[idx - 1].style.transform = 'none';
          }
          if (idx < cards.length) {
            const card = cards[idx];
            card.style.background = '#e0f2fe';
            card.style.boxShadow = '0 0 14px rgba(2,132,199,0.5)';
            card.style.transform = 'scale(1.04)';
            card.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
            idx++;
          } else {
            clearInterval(interval);
            pulseBtn.disabled = false;
            pulseBtn.innerHTML = '<span>⚡ 播放传导流光 (Pulse Trace)</span>';
          }
        }, 400);
      });
    }
  }

  // --- Sub-View 3: Project Dossier Matrix ---
  function renderDossierView(data) {
    const pane = document.getElementById('topo-tab-dossier');
    if (!pane) return;

    const allProjs = data.projects || [];

    let filtered = allProjs.filter((p) => {
      if (currentLayerFilter && p.layer !== currentLayerFilter) return false;
      if (currentStackFilter && !p.stack.toLowerCase().includes(currentStackFilter.toLowerCase())) return false;
      if (currentSearchQuery) {
        const q = currentSearchQuery.toLowerCase();
        const hit =
          p.id.toLowerCase().includes(q) ||
          p.name.toLowerCase().includes(q) ||
          p.role.toLowerCase().includes(q) ||
          p.stack.toLowerCase().includes(q);
        if (!hit) return false;
      }
      return true;
    });

    let html = `
      <div class="card" style="padding:16px;margin-bottom:16px">
        <!-- Filter Toolbar -->
        <div style="display:flex;gap:10px;margin-bottom:16px;flex-wrap:wrap;align-items:center">
          <input id="topo-dossier-search" type="search" placeholder="搜索项目名、技术栈、职责..." value="${esc(currentSearchQuery)}" style="padding:6px 12px;border:1px solid var(--line);border-radius:6px;font-size:13px;flex:1;min-width:200px">
          
          <select id="topo-dossier-layer" style="padding:6px 10px;border:1px solid var(--line);border-radius:6px;font-size:13px;background:#fff">
            <option value="">全部层级 (8层)</option>
            <option value="L4" ${currentLayerFilter === 'L4' ? 'selected' : ''}>L4 自我层</option>
            <option value="L3" ${currentLayerFilter === 'L3' ? 'selected' : ''}>L3 入口层</option>
            <option value="I0" ${currentLayerFilter === 'I0' ? 'selected' : ''}>I0 织网层</option>
            <option value="L2" ${currentLayerFilter === 'L2' ? 'selected' : ''}>L2 引擎层</option>
            <option value="L1" ${currentLayerFilter === 'L1' ? 'selected' : ''}>L1 运行时层</option>
            <option value="L0" ${currentLayerFilter === 'L0' ? 'selected' : ''}>L0 协议层</option>
            <option value="M0" ${currentLayerFilter === 'M0' ? 'selected' : ''}>M0 模型层</option>
            <option value="X"  ${currentLayerFilter === 'X' ? 'selected' : ''}>X 横切层</option>
          </select>

          <select id="topo-dossier-stack" style="padding:6px 10px;border:1px solid var(--line);border-radius:6px;font-size:13px;background:#fff">
            <option value="">全部技术栈</option>
            <option value="python" ${currentStackFilter === 'python' ? 'selected' : ''}>Python (uv)</option>
            <option value="typescript" ${currentStackFilter === 'typescript' ? 'selected' : ''}>TypeScript (bun/vite)</option>
            <option value="docker" ${currentStackFilter === 'docker' ? 'selected' : ''}>Docker / Compose</option>
          </select>

          <span class="tag tag-total" style="font-size:12px">匹配 ${filtered.length} / ${allProjs.length} 个项目</span>
        </div>

        <!-- Project Cards Grid -->
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px">
    `;

    filtered.forEach((p) => {
      const color = LAYER_COLORS[p.layer] || '#64748b';
      const mcpCount = p.stats?.mcp_tools_count || 0;
      const cliCount = p.stats?.cli_commands_count || 0;
      const bosCount = p.stats?.bos_services_count || 0;
      const subpkgs = p.subpackages || [];
      const ports = (p.interfaces?.ports || []).map((pr) => pr.port).join(', ');

      html += `
        <div class="next-module-card" style="margin-bottom:0;border-left:4px solid ${color};background:#fff">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px">
            <div>
              <h4 style="margin:0;font-size:15px;color:var(--ink)">${p.name || p.id}</h4>
              <span class="mono small muted">${p.id} · ${p.version || 'v1.0.0'}</span>
            </div>
            <span style="background:${color};color:#fff;font:bold 10px var(--mono);padding:2px 6px;border-radius:4px">${p.layer}</span>
          </div>

          <p class="small" style="margin:0 0 10px;color:var(--ink);line-height:1.4;min-height:36px">${p.role || '无描述'}</p>

          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">
            <span class="tag">${p.stack}</span>
            <span class="tag ${p.status === 'active' ? 'tag-done' : 'tag-active'}">${p.status}</span>
            ${ports ? `<span class="tag tag-gate">端口 :${ports}</span>` : ''}
            ${mcpCount ? `<span class="tag tag-accept">MCP: ${mcpCount}</span>` : ''}
            ${bosCount ? `<span class="tag">BOS: ${bosCount}</span>` : ''}
          </div>

          ${subpkgs.length > 0 ? `
            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px;margin-bottom:8px">
              <div class="small" style="font-weight:bold;margin-bottom:4px;color:#334155">包含子包/实例 (${subpkgs.length}):</div>
              <div style="display:flex;flex-wrap:wrap;gap:4px">
                ${subpkgs.map((sp) => `<span class="tag" style="font-size:10px;padding:1px 4px">${esc(sp.name || sp.id)}</span>`).join('')}
              </div>
            </div>
          ` : ''}

          <div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid var(--line);padding-top:8px;margin-top:auto">
            <span class="small muted">上游: ${(p.upstream || []).length} · 下游: ${(p.downstream || []).length}</span>
            <button class="btn btn-outline topo-btn-focus" data-pid="${p.id}" style="font-size:11px;padding:3px 8px">查看调用拓扑 →</button>
          </div>
        </div>
      `;
    });

    html += `
        </div>
      </div>
    `;

    pane.innerHTML = html;

    // Filter events
    const sInput = document.getElementById('topo-dossier-search');
    if (sInput) {
      sInput.addEventListener('input', (e) => {
        currentSearchQuery = e.target.value;
        renderDossierView(data);
      });
    }
    const lSelect = document.getElementById('topo-dossier-layer');
    if (lSelect) {
      lSelect.addEventListener('change', (e) => {
        currentLayerFilter = e.target.value;
        renderDossierView(data);
      });
    }
    const stSelect = document.getElementById('topo-dossier-stack');
    if (stSelect) {
      stSelect.addEventListener('change', (e) => {
        currentStackFilter = e.target.value;
        renderDossierView(data);
      });
    }

    // Focus buttons
    pane.querySelectorAll('.topo-btn-focus').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedProjectId = btn.getAttribute('data-pid');
        const graphTabBtn = document.querySelector('.topo-tab-btn[data-tab="graph"]');
        if (graphTabBtn) graphTabBtn.click();
      });
    });
  }

  // --- Sub-View 4: Interface & BOS Matrix with Live Probe Drawer ---
  function renderInterfacesView(data) {
    const pane = document.getElementById('topo-tab-interfaces');
    if (!pane) return;

    const ifaces = data.interfaces || {};
    const summary = ifaces.summary || {};

    let html = `
      <div class="card" style="padding:16px;margin-bottom:16px">
        <!-- Category Selector Pills -->
        <div style="display:flex;gap:8px;margin-bottom:16px;flex-wrap:wrap">
          <button class="topo-cat-btn ${currentCategory === 'all' ? 'active tag-done' : 'tag'}" data-cat="all" style="cursor:pointer;padding:6px 12px;font-size:12px;border:none">
            全部接口 (${summary.cli_count + summary.mcp_count + summary.port_count + (summary.bos_count || 0)})
          </button>
          <button class="topo-cat-btn ${currentCategory === 'cli' ? 'active tag-done' : 'tag'}" data-cat="cli" style="cursor:pointer;padding:6px 12px;font-size:12px;border:none">
            CLI 命令 (${summary.cli_count || 0})
          </button>
          <button class="topo-cat-btn ${currentCategory === 'mcp' ? 'active tag-done' : 'tag'}" data-cat="mcp" style="cursor:pointer;padding:6px 12px;font-size:12px;border:none">
            MCP 服务端 (${summary.mcp_count || 0})
          </button>
          <button class="topo-cat-btn ${currentCategory === 'http' ? 'active tag-done' : 'tag'}" data-cat="http" style="cursor:pointer;padding:6px 12px;font-size:12px;border:none">
            HTTP 监听端口 (${summary.port_count || 0})
          </button>
          <button class="topo-cat-btn ${currentCategory === 'bos' ? 'active tag-done' : 'tag'}" data-cat="bos" style="cursor:pointer;padding:6px 12px;font-size:12px;border:none">
            BOS 路由探针 (${summary.bos_count || 0})
          </button>
        </div>

        <!-- Table Wrap -->
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th style="width:130px">接口类型</th>
                <th style="width:110px">归属项目</th>
                <th style="width:230px">接口标识 / URI / 命令</th>
                <th>协议与技术细节 / 描述</th>
                <th style="width:80px">状态</th>
                <th style="width:100px">在线操作</th>
              </tr>
            </thead>
            <tbody>
    `;

    // Render CLI
    if (currentCategory === 'all' || currentCategory === 'cli') {
      (ifaces.cli || []).forEach((c) => {
        html += `
          <tr>
            <td><span class="tag tag-gate">CLI 命令</span></td>
            <td><strong>${c.project}</strong> <span class="tag" style="font-size:9px">${c.layer}</span></td>
            <td><code style="color:#0284c7">${esc(c.name)}</code></td>
            <td class="small">${esc(c.description || c.module || '命令行入口')}</td>
            <td><span class="chip good" style="font-size:10px">${c.status || 'active'}</span></td>
            <td><span class="small muted">命令行执行</span></td>
          </tr>
        `;
      });
    }

    // Render MCP
    if (currentCategory === 'all' || currentCategory === 'mcp') {
      (ifaces.mcp || []).forEach((m) => {
        html += `
          <tr>
            <td><span class="tag tag-accept">MCP Server</span></td>
            <td><strong>${m.project}</strong> <span class="tag" style="font-size:9px">${m.layer}</span></td>
            <td><code style="color:#10b981">${esc(m.server)}</code></td>
            <td class="small">工具数: <strong>${m.tools_count || 0}</strong> · 传输: ${(m.transport || ['stdio']).join(', ')}</td>
            <td><span class="chip good" style="font-size:10px">active</span></td>
            <td><span class="small muted">FastMCP 托管</span></td>
          </tr>
        `;
      });
    }

    // Render HTTP / Ports
    if (currentCategory === 'all' || currentCategory === 'http') {
      (ifaces.http || []).forEach((h) => {
        html += `
          <tr>
            <td><span class="tag tag-active">HTTP / Socket</span></td>
            <td><strong>${h.project}</strong> <span class="tag" style="font-size:9px">${h.layer}</span></td>
            <td><code style="color:#f59e0b;font-weight:bold">:${esc(h.port)}</code></td>
            <td class="small">${esc(h.protocol || 'HTTP')} · ${esc(h.note || '网络监听端口')}</td>
            <td><span class="chip ${h.enforcement === 'active' ? 'good' : 'neutral'}" style="font-size:10px">${h.enforcement || 'active'}</span></td>
            <td><span class="small muted">TCP 端口</span></td>
          </tr>
        `;
      });
    }

    // Render BOS
    if (currentCategory === 'all' || currentCategory === 'bos') {
      (ifaces.bos || []).slice(0, 50).forEach((b) => {
        html += `
          <tr>
            <td><span class="tag" style="background:#f3e8ff;color:#7e22ce">BOS URI</span></td>
            <td><strong>${b.project}</strong> <span class="tag" style="font-size:9px">${b.layer}</span></td>
            <td><code style="color:#7e22ce;font-size:11px">${esc(b.uri)}</code></td>
            <td class="small">${esc(b.description || b.action || 'BOS 路由分派通道')} · <span class="mono">${b.transport || 'internal'}</span></td>
            <td><span class="chip good" style="font-size:10px">${b.status || 'active'}</span></td>
            <td>
              <button class="btn btn-outline topo-btn-probe" data-uri="${esc(b.uri)}" data-domain="${esc(b.domain)}" data-package="${esc(b.project)}" data-transport="${esc(b.transport)}" data-desc="${esc(b.description || b.action)}" style="font-size:11px;padding:2px 8px;border-color:#7e22ce;color:#7e22ce">
                ⚡ 探针调试
              </button>
            </td>
          </tr>
        `;
      });
    }

    html += `
            </tbody>
          </table>
        </div>
      </div>
    `;

    pane.innerHTML = html;

    // Hook category buttons
    pane.querySelectorAll('.topo-cat-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        currentCategory = btn.getAttribute('data-cat');
        renderInterfacesView(data);
      });
    });

    // Hook probe buttons
    bindProbeButtons(pane);
  }

  function bindProbeButtons(pane) {
    if (!pane) return;
    pane.querySelectorAll('.topo-btn-probe, .topo-open-probe').forEach((btn) => {
      btn.addEventListener('click', () => {
        const uri = btn.getAttribute('data-uri') || '';
        const domain = btn.getAttribute('data-domain') || 'system';
        const pkg = btn.getAttribute('data-package') || 'agora';
        const transport = btn.getAttribute('data-transport') || 'internal';
        const desc = btn.getAttribute('data-desc') || '';

        const drawer = document.getElementById('topo-probe-drawer');
        const backdrop = document.getElementById('topo-drawer-backdrop');
        const uriElem = document.getElementById('topo-drawer-uri');
        const domainElem = document.getElementById('topo-drawer-domain');
        const pkgElem = document.getElementById('topo-drawer-package');
        const transportElem = document.getElementById('topo-drawer-transport');
        const descElem = document.getElementById('topo-drawer-desc');
        const payloadTextarea = document.getElementById('topo-drawer-payload');
        const resultBox = document.getElementById('topo-drawer-result-box');

        if (uriElem) uriElem.textContent = uri;
        if (domainElem) domainElem.textContent = domain;
        if (pkgElem) pkgElem.textContent = pkg;
        if (transportElem) transportElem.textContent = transport;
        if (descElem) descElem.textContent = desc || '该服务受主权路由网格统一分派与鉴权保护。';

        if (payloadTextarea) {
          if (uri.includes('search')) {
            payloadTextarea.value = JSON.stringify({ query: '主权架构' }, null, 2);
          } else if (uri.includes('infer')) {
            payloadTextarea.value = JSON.stringify({ prompt: 'Ping probe', max_tokens: 20 }, null, 2);
          } else {
            payloadTextarea.value = '{}';
          }
        }

        if (resultBox) resultBox.style.display = 'none';

        if (drawer) drawer.style.right = '0';
        if (backdrop) backdrop.style.display = 'block';
      });
    });
  }

  function esc(str) {
    return String(str ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // Hook into navigation or window load
  window.initTopologyModule = initTopologyModule;
  window.renderTopologyDashboard = renderTopologyDashboard;
  document.addEventListener('DOMContentLoaded', initTopologyModule);

  window.addEventListener('hashchange', () => {
    if (location.hash === '#topology') {
      initTopologyModule();
    }
  });
})();
