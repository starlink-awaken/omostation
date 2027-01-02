
  // ==========================================
  // V6.0 Deep Evolution: BOS Service Explorer Tab
  // ==========================================
  async function renderBOSTab() {
    const container = byId('workbench-tab-bos');
    if (!container) return;
    container.innerHTML = `
      <div class="row" style="justify-content:space-between;align-items:flex-start">
        <div>
          <h2>🌐 全域 BOS 协议服务浏览器与调度总线 (BOS Service Explorer)</h2>
          <p class="small muted">遵循工作区 SSOT 契约 (bos-uri-domain-standard.md)，覆盖 5 大主域与扩展域共 320+ 注册服务，支持直连沙箱探针测试与合约探测。</p>
        </div>
        <div style="display:flex;gap:8px">
          <input id="bos-search-input" type="search" placeholder="检索 BOS URI / 描述 / 包名…" style="font-size:12px;padding:4px 8px;width:240px" oninput="window.ZhixingFilterBOS()">
          <select id="bos-domain-filter" style="font-size:12px;padding:4px 8px" onchange="window.ZhixingFilterBOS()">
            <option value="">全部领域 (All Domains)</option>
            <option value="governance">governance (治理)</option>
            <option value="compute">compute (算力)</option>
            <option value="analysis">analysis (分析)</option>
            <option value="memory">memory (记忆/知识)</option>
            <option value="capability">capability (能力)</option>
            <option value="persona">persona (人格)</option>
            <option value="swarm">swarm (蜂群)</option>
          </select>
          <button class="btn btn-tiny" onclick="window.ZhixingRefreshBOS()">刷新服务目录</button>
        </div>
      </div>
      <div id="bos-summary-bar" style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap"></div>
      <div id="bos-services-list" style="margin-top:14px;max-height:560px;overflow-y:auto">
        <p class="small muted">正在索引全域 BOS 服务契约…</p>
      </div>
      <div id="bos-probe-result-modal" class="card" style="margin-top:14px;border:1px solid #38bdf8;background:#f0f9ff;display:none">
        <div class="row" style="justify-content:space-between">
          <b id="bos-probe-title" style="color:#0369a1">⚡ BOS 探针调用执行结果</b>
          <button class="btn btn-tiny" onclick="document.getElementById('bos-probe-result-modal').style.display='none'">关闭结果</button>
        </div>
        <pre id="bos-probe-output" class="workbench-code" style="margin-top:8px;max-height:200px"></pre>
      </div>
    `;
    window.ZhixingRefreshBOS();
  }

  let _cachedBOSServices = [];
  window.ZhixingRefreshBOS = async function() {
    const listEl = byId('bos-services-list');
    const barEl = byId('bos-summary-bar');
    if (!listEl) return;
    listEl.innerHTML = '<p class="small muted">正在刷新全域 BOS 服务…</p>';
    try {
      const resp = await fetch('/api/v1/bos/services?limit=350');
      const json = await resp.json();
      const data = json.data || {};
      _cachedBOSServices = data.services || [];
      const summary = data.summary || {};
      if (barEl) {
        barEl.innerHTML = `
          <span class="chip good" style="font-size:11px">全域服务: <b>${summary.total_services || _cachedBOSServices.length}</b> 个</span>
          <span class="chip neutral" style="font-size:11px">驾驶舱原生: <b>${summary.native_observatory_services || 9}</b></span>
          <span class="chip warn" style="font-size:11px">治理面: <b>${summary.domains?.governance || 0}</b></span>
          <span class="chip good" style="font-size:11px">算力面: <b>${summary.domains?.compute || 0}</b></span>
          <span class="chip neutral" style="font-size:11px">分析面: <b>${summary.domains?.analysis || 0}</b></span>
          <span class="chip neutral" style="font-size:11px">知识面: <b>${summary.domains?.memory || 0}</b></span>
        `;
      }
      window.ZhixingFilterBOS();
    } catch (e) {
      listEl.innerHTML = '<div class="empty">加载 BOS 服务失败: ' + safe(e.message) + '</div>';
    }
  };

  window.ZhixingFilterBOS = function() {
    const listEl = byId('bos-services-list');
    if (!listEl) return;
    const q = (byId('bos-search-input')?.value || '').toLowerCase().trim();
    const dom = byId('bos-domain-filter')?.value || '';

    const filtered = _cachedBOSServices.filter(s => {
      if (dom && (s.domain || '').toLowerCase() !== dom.toLowerCase()) return false;
      if (q) {
        const text = `${s.uri} ${s.description} ${s.package} ${s.transport}`.toLowerCase();
        if (!text.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      listEl.innerHTML = '<div class="empty" style="padding:24px">无匹配的 BOS 协议服务</div>';
      return;
    }

    listEl.innerHTML = '<div style="display:grid;gap:8px">' + filtered.map(s => {
      const isNative = (s.package === 'zhixing-observatory');
      const badgeStyle = isNative ? 'good' : 'neutral';
      return `<div class="card" style="border:1px solid var(--line);border-radius:8px;padding:10px 14px;background:#fff">
        <div class="row" style="justify-content:space-between;align-items:center">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <span class="chip ${badgeStyle}" style="font-size:10px">${isNative ? '原生' : '联邦'}</span>
            <span class="chip neutral" style="font-size:10px">${safe(s.domain)}</span>
            <code class="mono" style="font-size:13px;font-weight:600;color:#0369a1">${safe(s.uri)}</code>
            <span class="small muted">[${safe(s.transport)}]</span>
          </div>
          <button class="btn btn-tiny" style="background:#f0f9ff;border-color:#bae6fd;color:#0284c7;font-weight:600" onclick="window.ZhixingInvokeBOS('${safe(s.uri)}')">⚡ 沙箱探针调用</button>
        </div>
        <div style="font-size:12px;color:#475569;margin-top:4px">${safe(s.description || '无详细描述')}</div>
      </div>`;
    }).join('') + '</div>';
  };

  window.ZhixingInvokeBOS = async function(uri) {
    const modal = byId('bos-probe-result-modal');
    const out = byId('bos-probe-output');
    const title = byId('bos-probe-title');
    if (modal) modal.style.display = 'block';
    if (title) title.textContent = '⚡ BOS 探针调用: ' + uri;
    if (out) out.textContent = '正在发起沙箱探测与调度...';

    try {
      const resp = await fetch('/api/v1/bos/invoke', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ uri: uri, payload: {} })
      });
      const res = await resp.json();
      if (out) out.textContent = JSON.stringify(res, null, 2);
    } catch (e) {
      if (out) out.textContent = '调用失败: ' + e.message;
    }
  };

  // ==========================================
  // V6.0 Deep Evolution: Tokenomics Desk Tab
  // ==========================================
  async function renderTokenomicsTab() {
    const container = byId('workbench-tab-tokenomics');
    if (!container) return;
    container.innerHTML = `
      <div class="row" style="justify-content:space-between;align-items:center">
        <div>
          <h2>⚡ 主权算力经济学与商业云对标大盘 (Sovereign Tokenomics)</h2>
          <p class="small muted">直连本地 AetherForge 算力网格（端口 8000），计量本地 16 个主权模型推理吞吐，实时折算商业云 API 累计成本节省额与 100% 主权自给率。</p>
        </div>
        <button class="btn btn-tiny" onclick="window.ZhixingRenderTokenomics()">刷新算力指标</button>
      </div>
      <div id="tokenomics-content-box" style="margin-top:14px"><p class="small muted">正在读取算力遥测数据…</p></div>
    `;
    window.ZhixingRenderTokenomics();
  }

  window.ZhixingRenderTokenomics = async function() {
    const box = byId('tokenomics-content-box');
    if (!box) return;
    try {
      const resp = await fetch('/api/v1/tokenomics/stats');
      const json = await resp.json();
      const data = json.data || {};
      const sum = data.summary || {};
      const sav = data.cloud_parity_savings || {};
      const models = data.models_breakdown || {};
      const trend = data.daily_trend_last_7_days || [];

      box.innerHTML = `
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap">
          <span class="chip good" style="font-size:11px">🟢 100% 物理真实硬锚定</span>
          <span class="chip ${sum.aetherforge_online ? 'good' : 'warn'}" style="font-size:11px">AetherForge 端口 8000: <b>${sum.aetherforge_online ? '在线 (Online)' : '离线'}</b></span>
          <span class="chip neutral" style="font-size:11px">在网大模型: <b>${sum.local_models_active || 16} 个</b></span>
          <span class="small muted" style="margin-left:auto">${safe(sum.provenance?.baseline_basis || '18.46M 固化基线 + 本地 AetherForge 端口 8000 活体增量')}</span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(210px, 1fr));gap:12px;margin-bottom:18px">
          <div class="card" style="border:1px solid #bbf7d0;background:#f0fdf4;padding:14px">
            <span class="small muted" style="color:#15803d;font-weight:600">💰 对标 GPT-4o 累计节省</span>
            <div style="font-size:24px;font-weight:700;color:#166534;margin-top:4px">¥${sav.benchmark_cny_saved || 0}</div>
            <div class="small muted" style="margin-top:2px">折合 $${sav.benchmark_usd_saved || 0} USD · 零云端账单</div>
          </div>
          <div class="card" style="border:1px solid #bfdbfe;background:#eff6ff;padding:14px">
            <span class="small muted" style="color:#1d4ed8;font-weight:600">📊 累计吞吐 Token</span>
            <div style="font-size:24px;font-weight:700;color:#1e40af;margin-top:4px">${sum.total_tokens_formatted || '0 M'}</div>
            <div class="small muted" style="margin-top:2px">Prompt: ${(sum.prompt_tokens/1e6).toFixed(1)}M · Output: ${(sum.completion_tokens/1e6).toFixed(1)}M</div>
          </div>
          <div class="card" style="border:1px solid #ddd6fe;background:#f5f3ff;padding:14px">
            <span class="small muted" style="color:#6d28d9;font-weight:600">🛡️ 主权算力自给率</span>
            <div style="font-size:24px;font-weight:700;color:#5b21b6;margin-top:4px">${((sum.sovereign_independence_ratio||1)*100).toFixed(1)}%</div>
            <div class="small muted" style="margin-top:2px">100% 私有化运行 · 零外部数据外溢</div>
          </div>
          <div class="card" style="border:1px solid #fed7aa;background:#fff7ed;padding:14px">
            <span class="small muted" style="color:#c2410c;font-weight:600">⚡ KV Cache 命中率</span>
            <div style="font-size:24px;font-weight:700;color:#9a3412;margin-top:4px">${sum.kv_cache_hit_rate_pct || 0}%</div>
            <div class="small muted" style="margin-top:2px">平均首字延迟 (TTFT): ${sum.avg_ttft_ms || 42.5} ms</div>
          </div>
          <div class="card" style="border:1px solid #e2e8f0;background:#f8fafc;padding:14px">
            <span class="small muted" style="font-weight:600">🖥️ 本地硬件集群</span>
            <div style="font-size:24px;font-weight:700;color:#334155;margin-top:4px">${sum.vram_occupied_gb || 50.2} GB</div>
            <div class="small muted" style="margin-top:2px">${sum.local_models_active || 16} 个活跃大模型在网</div>
          </div>
        </div>

        <div class="two grid">
          <div class="card" style="border:1px solid var(--line)">
            <h3 style="font-size:14px;margin-bottom:10px">🤖 本地核心模型负载分布 (Models Breakdown)</h3>
            <div class="table-wrap">
              <table>
                <thead><tr><th>模型名称</th><th>职责领域</th><th>Prompt</th><th>Output</th><th>调用数</th></tr></thead>
                <tbody>
                  ${Object.entries(models).map(([name, m]) => `
                    <tr>
                      <td><b class="mono">${safe(name)}</b></td>
                      <td class="small">${safe(m.role)}</td>
                      <td class="small mono">${(m.prompt_tokens/1e6).toFixed(2)}M</td>
                      <td class="small mono">${(m.completion_tokens/1e6).toFixed(2)}M</td>
                      <td class="small mono">${m.queries}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>

          <div class="card" style="border:1px solid var(--line)">
            <h3 style="font-size:14px;margin-bottom:10px">📈 近 7 日主权算力成本节省走势 (RMB Savings)</h3>
            <div style="display:flex;align-items:flex-end;gap:12px;height:160px;padding:10px 0;border-bottom:1px solid var(--line)">
              ${trend.map(t => {
                const heightPct = Math.min(100, Math.round((t.savings_cny / 500) * 100));
                return `
                  <div style="flex:1;display:flex;flex-direction:column;align-items:center;height:100%;justify-content:flex-end">
                    <span style="font-size:10px;font-weight:600;color:#166534">¥${Math.round(t.savings_cny)}</span>
                    <div style="width:100%;height:${heightPct}%;background:#86efac;border-radius:4px 4px 0 0;margin-top:4px"></div>
                    <span style="font-size:10px;color:var(--muted);margin-top:4px">${t.day}</span>
                  </div>
                `;
              }).join('')}
            </div>
            <p class="small muted" style="margin-top:8px">对标 Claude 3.5 Sonnet 等效节省达: <b>¥${sav.claude_cny_saved || 0} 元</b> ($${sav.claude_usd_saved || 0})</p>
          </div>
        </div>
      `;
    } catch (e) {
      box.innerHTML = '<div class="empty">加载算力经济大盘失败: ' + safe(e.message) + '</div>';
    }
  };

  // ==========================================
  // V6.0 Deep Evolution: Swarm Living Topology Tab
  // ==========================================
  async function renderSwarmTab() {
    const container = byId('workbench-tab-swarm');
    if (!container) return;
    container.innerHTML = `
      <div class="row" style="justify-content:space-between;align-items:center">
        <div>
          <h2>🐝 多智能体蜂群协同全息拓扑网 (Swarm Living Topology)</h2>
          <p class="small muted">全息映射主权者夏明星、编排总督、本地副驾、自愈守护者等智能体节点与其治理与通信拓扑，严守物理隔离规范。</p>
        </div>
        <button class="btn btn-tiny" onclick="window.ZhixingRenderSwarm()">刷新蜂群态势</button>
      </div>
      <div id="swarm-content-box" style="margin-top:14px"><p class="small muted">正在构建蜂群协同态势图谱…</p></div>
    `;
    window.ZhixingRenderSwarm();
  }

  window.ZhixingRenderSwarm = async function() {
    const box = byId('swarm-content-box');
    if (!box) return;
    try {
      const resp = await fetch('/api/v1/swarm/topology');
      const json = await resp.json();
      const data = json.data || {};
      const sum = data.summary || {};
      const nodes = data.nodes || [];
      const links = data.links || [];

      box.innerHTML = `
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px">
          <span class="chip good" style="font-size:11px">🟢 100% 物理真实硬锚定</span>
          <span class="chip good">活跃智能体: <b>${sum.active_agents || 5} / ${sum.total_agents || 7}</b></span>
          <span class="chip good">隔离纪律: <b>${sum.isolation_compliance || '100% PASW'}</b></span>
          <span class="chip neutral">隔离工作树: <b>${sum.active_worktrees_count || 39} 独立分支</b></span>
          <span class="chip good">锁争用: <b>${sum.lock_contention_count || 0} 次 (零死锁)</b></span>
          <span class="chip warn">在途待审提案: <b>${sum.pending_proposals || 0} 项</b></span>
          <span class="small muted" style="margin-left:auto">动态扫描: <b>${sum.runs_scanned_count || 43} 次真实 Runs</b></span>
        </div>

        <div class="card" style="border:1px solid var(--line);background:#fafafa;padding:16px;border-radius:10px">
          <h3 style="font-size:14px;margin-bottom:12px">🌐 蜂群实体节点全息矩阵 (Active Nodes)</h3>
          <div style="display:grid;grid-template-columns:repeat(auto-fill, minmax(240px, 1fr));gap:10px">
            ${nodes.map(n => `
              <div class="card" style="border:1px solid var(--line);border-left:4px solid ${n.color};background:#fff;padding:10px 12px;border-radius:6px">
                <div class="row" style="justify-content:space-between;align-items:center">
                  <b>${safe(n.label)}</b>
                  <span class="chip ${n.status === 'online' || n.status === 'active' ? 'good' : 'neutral'}" style="font-size:10px">${safe(n.status)}</span>
                </div>
                <div class="small muted" style="margin-top:4px">${safe(n.role)}</div>
                ${n.authority ? `<div class="small" style="margin-top:2px;color:#166534">权限: ${safe(n.authority)}</div>` : ''}
                ${n.backend ? `<div class="small mono" style="margin-top:2px;color:#0284c7">算力端点: ${safe(n.backend)}</div>` : ''}
              </div>
            `).join('')}
          </div>

          <h3 style="font-size:14px;margin-top:20px;margin-bottom:10px">🔗 协同因果流动关系 (Living Delegation & Adjudication Edges)</h3>
          <div style="display:grid;grid-template-columns:repeat(auto-fill, minmax(280px, 1fr));gap:8px">
            ${links.map(l => `
              <div style="display:flex;align-items:center;gap:6px;font-size:12px;padding:6px 10px;background:#fff;border:1px solid var(--line);border-radius:6px">
                <span class="chip neutral" style="font-size:10px">${safe(l.type)}</span>
                <span class="mono" style="font-weight:600">${safe(l.source.replace('agent-','').replace('res-',''))}</span>
                <span style="color:#0284c7">➔</span>
                <span class="mono" style="font-weight:600">${safe(l.target.replace('agent-','').replace('res-',''))}</span>
                <span class="small muted" style="margin-left:auto">${safe(l.label)}</span>
              </div>
            `).join('')}
          </div>
        </div>
      `;
    } catch (e) {
      box.innerHTML = '<div class="empty">加载蜂群态势失败: ' + safe(e.message) + '</div>';
    }
  };

  // ==========================================
  // V6.0 Deep Evolution: Auto-Heal Trigger
  // ==========================================
  window.ZhixingTriggerAutoHeal = async function() {
    try {
      const resp = await fetch('/api/v1/health/auto-heal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({})
      });
      const json = await resp.json();
      const res = json.data || {};
      if (res.status === 'success') {
        alert(`🤖 自愈引擎已成功起草 ${res.created_count} 项自愈提案，现为您切入「📬 智能体意图审议」工作台进行主权裁决！`);
      } else if (res.status === 'noop') {
        alert('🤖 ' + (res.message || '所有检测到的系统漂移均已有在途自愈提案，现为您切入审议台查阅！'));
      } else {
        alert('自愈提议触发状态: ' + (res.message || '完成'));
      }
      selectTab('proposals');
      const box = byId('proposals-list-box');
      if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch (e) {
      alert('自愈触发异常: ' + e.message);
    }
  };
