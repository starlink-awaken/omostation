/**
 * next_ui.js — 【织星主权战役演进雷达与下一步法定行动中枢 (#next)】可视化引擎
 * 
 * 五大子系统架构:
 * 1. 战役波次演进漏斗与推进看板 (Horizon Waves & Funnel Overview)
 * 2. 阻塞消除法定动作因果拓扑图 (Unblocking Action DAG & Breaker Topology)
 * 3. 下一步法定行动排程矩阵 (Next Legal Action Sequencing Matrix)
 * 4. 演进路线时序甘特与阶段里程碑 (Roadmap Milestones G0–G8 Timeline)
 * 5. 全景穿透联动中枢与操作台 (Cross-Section Penetration & Quick Navigation)
 */

(function () {
  'use strict';
  const D = window.D || {};

  // 1. Safe Helper Utilities
  const $ = id => document.getElementById(id);
  const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  function getDashData() {
    if (typeof window.zxData === 'function') {
      try { const d = window.zxData(); if (d && typeof d === 'object') return d; } catch (e) {}
    }
    if (window.__zxLiveData && typeof window.__zxLiveData === 'object' && Object.keys(window.__zxLiveData).length) {
      return window.__zxLiveData;
    }
    if (window.D && typeof window.D === 'object') return window.D;
    const el = document.getElementById('snapshot');
    if (el && el.textContent) {
      try { return JSON.parse(el.textContent); } catch (e) {}
    }
    return {};
  }

  function copyToClipboard(text, btnEl) {
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => {
        const orig = btnEl.innerText;
        btnEl.innerText = '✓ 已复制';
        setTimeout(() => { btnEl.innerText = orig; }, 1800);
      }).catch(() => {});
    }
  }
  window.nextCopyCmd = copyToClipboard;

  function scrollToSection(id) {
    const name = id.replace('#', '');
    if (window.go) {
      window.go(name);
    }
    location.hash = '#' + name;
  }
  window.nextGoSection = scrollToSection;

  function deriveFunnelFromPortfolio(P) {
    const bets = Array.isArray(P.bet_records) ? P.bet_records : [];
    const counts = P.counts || {};
    const total = Number(P.actual || bets.length || 0);
    const done = Number(counts.done != null ? counts.done : bets.filter(b => ['done','complete','resolved'].includes(String(b.status||'').toLowerCase())).length);
    const blocked = Number(counts.blocked != null ? counts.blocked : (P.nonterminal||[]).filter(b => String(b.status||'').toLowerCase()==='blocked').length);
    const active = (P.nonterminal||[]).filter(b => ['in_progress','active'].includes(String(b.status||'').toLowerCase())).length;
    const candidate = Math.max(0, total - done - blocked - active);
    const meta = {
      H1: { name: 'Horizon 1 · 基石构筑与认知网格 (Y1Q1~Y1Q4)', focus: '主权协议基石、拓扑、工作树与本地算力' },
      H2: { name: 'Horizon 2 · 场景飞跃与多领域自适应 (Y2Q1~Y2Q4)', focus: '健康/家庭/公文与多智能体' },
      H3: { name: 'Horizon 3 · 超级个体数字分身与常驻协同 (Y3H1~Y3H2)', focus: '数字分身、assisted→routine' }
    };
    const buckets = { H1: {total:0,done:0,active:0,blocked:0,candidate:0}, H2: {total:0,done:0,active:0,blocked:0,candidate:0}, H3: {total:0,done:0,active:0,blocked:0,candidate:0} };
    bets.forEach(b => {
      const w = String(b.window || '');
      const hid = w.startsWith('Y1') ? 'H1' : w.startsWith('Y2') ? 'H2' : w.startsWith('Y3') ? 'H3' : null;
      if (!hid) return;
      buckets[hid].total += 1;
      const st = String(b.status || '').toLowerCase();
      if (['done','complete','resolved'].includes(st)) buckets[hid].done += 1;
      else if (st === 'blocked') buckets[hid].blocked += 1;
      else if (['active','in_progress'].includes(st)) buckets[hid].active += 1;
      else buckets[hid].candidate += 1;
    });
    return {
      summary: {
        total_bets: total,
        done_bets: done,
        active_bets: active,
        blocked_bets: blocked,
        candidate_bets: candidate,
        fulfillment_rate_pct: total ? Math.round(done / total * 1000) / 10 : 0,
        source: 'portfolio.derived'
      },
      horizons: Object.keys(meta).map(id => {
        const b = buckets[id];
        return Object.assign({ id }, meta[id], b, {
          completion_rate_pct: b.total ? Math.round(b.done / b.total * 1000) / 10 : 0,
          status: !b.total ? 'no_data' : (b.blocked ? 'partial_blocked' : (b.done >= b.total ? 'closed' : 'in_progress')),
          source: 'portfolio.bet_records.window'
        });
      })
    };
  }

  function deriveBlockedFromPortfolio(P) {
    const rows = (P.nonterminal || []).filter(b => String(b.status || '').toLowerCase() === 'blocked');
    return rows.map(b => ({
      id: b.id,
      title: b.title || b.id,
      blocker_reason: (b.depends_on && b.depends_on.length) ? ('依赖未满足: ' + b.depends_on.join(', ')) : (b.goal || '台账标记 blocked'),
      status: 'BLOCKED',
      severity: String(b.priority || 'P1').toUpperCase(),
      plane: 'delivery',
      breaker_axiom: 'AXIOM-04 (工作树沙箱隔离)',
      unblocking_chain: [
        { step: 1, action: '认领隔离工作树', cmd: 'bash bin/gac/gac-worktree.sh claim ' + b.id, owner: b.owner || 'Execution Steward' },
        { step: 2, action: '启动受管工作流', cmd: 'uv run python bin/agent-workflow.py start bet-execution --profile executor --bet ' + b.id, owner: 'Governance Steward' },
        { step: 3, action: '本地门禁闭环', cmd: 'make gac-local-gate', owner: 'Independent Verifier' }
      ],
      release_gate: (b.depends_on && b.depends_on.length) ? 'depends_on' : 'A1-A5',
      source: 'portfolio.nonterminal'
    }));
  }

  function deriveActionsFromLive(D, meshActions) {
    if (Array.isArray(meshActions) && meshActions.length) return meshActions;
    const top = Array.isArray(D.next_actions) ? D.next_actions : [];
    if (!top.length) return [];
    return top.map((a, i) => ({
      id: 'ACT-' + String(i + 1).padStart(2, '0'),
      sequence: i + 1,
      title: a.title || ('Action ' + (i + 1)),
      short_title: (a.title || ('A' + (i + 1))).slice(0, 8),
      owner: a.owner || '—',
      plane: a.plane || 'delivery',
      plane_name: a.plane_name || a.plane || '交付面',
      state: a.state || '—',
      badge_type: /fail|block|待前置/i.test(String(a.state || '')) ? 'bad' : (/ok|pass|运行/i.test(String(a.state || '')) ? 'good' : 'warn'),
      gate: a.gate || '—',
      acceptance_criteria: a.acceptance_criteria || '以 live 证据为准',
      circuit_breaker: a.circuit_breaker || '无直接证据不得宣称完成',
      recommended_cmd: a.recommended_cmd || 'make gac-local-gate',
      target_route: a.target_route || '#gov',
      source: 'D.next_actions'
    }));
  }

  // 2. Main Render Entrypoint
  function renderNextHub() {
    const nextSec = $('next');
    if (!nextSec) return;

    const D = getDashData();
    const S = D.strategic || {};
    const mesh = S.cross_plane_mesh || {};
    const P = D.portfolio || {};
    const R = D.roadmap || {};

    const funnelData = (mesh.horizon_funnel && mesh.horizon_funnel.horizons && mesh.horizon_funnel.horizons.length)
      ? mesh.horizon_funnel
      : deriveFunnelFromPortfolio(P);

    const blockedBets = (Array.isArray(mesh.blocked_bets_detail) && mesh.blocked_bets_detail.length)
      ? mesh.blocked_bets_detail
      : deriveBlockedFromPortfolio(P);

    const actionList = deriveActionsFromLive(D, mesh.structured_next_actions);

    // 渲染各个子模块
    renderPenetrationBar(D);
    renderHorizonFunnel(funnelData);
    renderUnblockingDAG(blockedBets);
    renderNextActionMatrix(actionList);
    renderRoadmapTimeline(R, D);
  }

  // =========================================================================
  // 子系统 5: 全景穿透快捷导航栏
  // =========================================================================
  function renderPenetrationBar(D) {
    const el = $('next-penetration-bar');
    if (!el) return;
    const actual = (D && D.portfolio && D.portfolio.actual != null) ? D.portfolio.actual : '—';
    const caps = (D && D.catalog && D.catalog.counts && D.catalog.counts.capabilities != null)
      ? D.catalog.counts.capabilities
      : '—';

    const links = [
      { id: 'workbench', title: '工作台任务调度', icon: '💻', desc: '进入单兵执行工作台' },
      { id: 'arch', title: '全景因果拓扑', icon: '🌐', desc: '查看跨面因果网格' },
      { id: 'ledger', title: actual + ' 战役台账', icon: '📋', desc: '查看全部战役状态' },
      { id: 'gov', title: '道法门禁守卫', icon: '🛡️', desc: '查看 GaC 规则与熔断' },
      { id: 'loops', title: '四大控制回路', icon: '⚡', desc: '实时遥测与闭环健康' },
      { id: 'capabilities', title: caps + ' 项主权能力', icon: '🧩', desc: '查看能力与工具网格' }
    ];

    el.innerHTML = `
      <div class="next-quick-nav-bar">
        <div class="next-nav-label">
          <span class="next-pulse-dot"></span>
          <strong>主权穿透协同中枢</strong>
          <span class="small muted">跨板块无缝联动：</span>
        </div>
        <div class="next-nav-chips">
          ${links.map(item => `
            <a href="#${item.id}" class="next-nav-btn" onclick="window.nextGoSection('${item.id}'); return false;" title="${esc(item.desc)}">
              <span class="next-nav-icon">${item.icon}</span>
              <span>${esc(item.title)}</span>
              <span class="next-nav-arrow">→</span>
            </a>
          `).join('')}
        </div>
      </div>
    `;
  }

  // =========================================================================
  // 子系统 1: 战役波次演进漏斗与推进看板
  // =========================================================================
  function renderHorizonFunnel(funnel) {
    const el = $('next-horizon-funnel');
    if (!el) return;

    const sum = funnel.summary || {};
    const horizons = funnel.horizons || [];
    const total = Number(sum.total_bets || 0);
    const done = Number(sum.done_bets || 0);
    const active = Number(sum.active_bets || 0);
    const blocked = Number(sum.blocked_bets || 0);
    const candidate = Number(sum.candidate_bets || 0);
    const rate = sum.fulfillment_rate_pct != null ? sum.fulfillment_rate_pct : (total ? Math.round(done / total * 1000) / 10 : null);
    const pct = (n) => (total > 0 ? ((Number(n || 0) / total) * 100).toFixed(1) : '0.0');

    if (!total && !horizons.length) {
      el.innerHTML = `
        <div class="next-card-head">
          <div class="next-card-eyebrow">HORIZON RADAR &amp; FUNNEL</div>
          <h2>宏观推进总览</h2>
          <p class="small muted">本轮无 portfolio / horizon_funnel → NO_DATA</p>
        </div>`;
      return;
    }

    el.innerHTML = `
      <div class="next-card-head">
        <div class="next-card-eyebrow">HORIZON RADAR &amp; FUNNEL · 三年战役演进漏斗</div>
        <div class="next-title-row">
          <h2>宏观推进总览：${total || '—'} 项战役演化漏斗</h2>
          <a href="#ledger" class="btn small" onclick="window.nextGoSection('ledger'); return false;">在战役看板中查看全量台账 ➔</a>
        </div>
        <p class="small muted">来源 ${esc(sum.source || 'portfolio')} · Horizon 按 bet_records.window 派生，不做硬编码伪装。</p>
      </div>

      <div class="next-stat-grid">
        <div class="next-stat-box">
          <div class="next-stat-num">${total || '—'}</div>
          <div class="next-stat-title">全量战役台账</div>
          <div class="next-stat-sub">${esc(sum.source || 'portfolio.actual')}</div>
        </div>
        <div class="next-stat-box highlight-good">
          <div class="next-stat-num">${done}</div>
          <div class="next-stat-title">已记 Done</div>
          <div class="next-stat-sub">达成率 <strong>${rate != null ? rate : '—'}%</strong></div>
        </div>
        <div class="next-stat-box highlight-warn">
          <div class="next-stat-num">${active}</div>
          <div class="next-stat-title">攻坚进行中</div>
          <div class="next-stat-sub">in_progress / active</div>
        </div>
        <div class="next-stat-box highlight-bad">
          <div class="next-stat-num">${blocked}</div>
          <div class="next-stat-title">硬约束熔断</div>
          <div class="next-stat-sub">blocked 非终态</div>
        </div>
        <div class="next-stat-box">
          <div class="next-stat-num">${candidate}</div>
          <div class="next-stat-title">其余非终态</div>
          <div class="next-stat-sub">total − done − active − blocked</div>
        </div>
      </div>

      <div class="next-progress-container">
        <div class="next-progress-labels">
          <span>战役履约总体推进度：<strong>${done} / ${total || '—'} (${rate != null ? rate : '—'}%)</strong></span>
          <span class="small muted">${done} 完工 · ${active} 攻坚 · ${blocked} 熔断 · ${candidate} 其余</span>
        </div>
        <div class="next-progress-bar">
          <div class="next-seg seg-done" style="width: ${pct(done)}%;" title="已完成 ${done} 项 (${rate != null ? rate : '—'}%)"></div>
          <div class="next-seg seg-active" style="width: ${pct(active)}%;" title="攻坚中 ${active} 项"></div>
          <div class="next-seg seg-blocked" style="width: ${pct(blocked)}%;" title="阻塞熔断 ${blocked} 项"></div>
          <div class="next-seg seg-candidate" style="width: ${pct(candidate)}%;" title="其余非终态 ${candidate} 项"></div>
        </div>
      </div>

      <!-- 三年波次演进阶梯 (Horizon 1 / 2 / 3) -->
      <div class="next-horizon-tiers">
        ${horizons.map(h => `
          <div class="next-tier-card ${h.id === 'H1' ? 'tier-active' : 'tier-idle'}">
            <div class="next-tier-head">
              <div>
                <span class="next-tier-badge">${esc(h.id)}</span>
                <strong class="next-tier-name">${esc(h.name)}</strong>
              </div>
              <span class="next-tier-pct ${h.completion_rate_pct > 0 ? 'text-good' : 'text-muted'}">${h.completion_rate_pct}% 达成</span>
            </div>
            <div class="next-tier-focus small">${esc(h.focus)}</div>
            <div class="next-tier-counts">
              <span class="tag tag-done">完工: ${h.done}</span>
              <span class="tag tag-active">攻坚: ${h.active}</span>
              <span class="tag tag-blocked">阻塞: ${h.blocked}</span>
              <span class="tag tag-cand">候选: ${h.candidate}</span>
              <span class="tag tag-total">总量: ${h.total}</span>
            </div>
            <div class="next-tier-bar">
              <div class="next-tier-bar-fill" style="width: ${h.completion_rate_pct}%;"></div>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  // =========================================================================
  // 子系统 2: 阻塞消除法定动作因果拓扑图
  // =========================================================================
  function renderUnblockingDAG(blockedBets) {
    const el = $('next-unblocking-dag');
    if (!el) return;
    const rows = Array.isArray(blockedBets) ? blockedBets : [];

    if (!rows.length) {
      el.innerHTML = `
        <div class="next-card-head">
          <div class="next-card-eyebrow">UNBLOCKING DAG · 阻塞消除因果图谱与断路器</div>
          <div class="next-title-row">
            <h2>当前熔断战役因果排查与前置法定解锁链</h2>
            <span class="chip good">0 项 blocked</span>
          </div>
          <p class="small muted">本轮 portfolio 无 blocked 非终态 → 不渲染历史假阻塞卡片。</p>
        </div>`;
      return;
    }

    const flowHtml = rows.slice(0, 4).map(b => {
      const steps = (b.unblocking_chain || []).slice(0, 3);
      return `
        <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:10px 0;padding:10px;background:#f8fafc;border:1px solid var(--line,#d5e2ec);border-radius:8px">
          <div>
            <div class="small muted">STAGE 1 · 阻塞哨兵</div>
            <strong class="mono">${esc(b.id)}</strong>
            <div class="small">${esc((b.title || '').slice(0, 36))}</div>
          </div>
          <div>
            <div class="small muted">STAGE 2 · 公理</div>
            <strong>${esc(b.breaker_axiom || '—')}</strong>
            <div class="small">${esc((b.blocker_reason || '').slice(0, 48))}</div>
          </div>
          <div>
            <div class="small muted">STAGE 3 · 解阻链</div>
            ${(steps.map(s => `<div class="small">${esc(s.step)}. ${esc(s.action)}</div>`).join('')) || '<div class="small">NO_DATA</div>'}
          </div>
          <div>
            <div class="small muted">STAGE 4 · 放行门</div>
            <strong>${esc(b.release_gate || '—')}</strong>
            <div class="small">${esc(b.window || b.track || '')}</div>
          </div>
        </div>`;
    }).join('');

    el.innerHTML = `
      <div class="next-card-head">
        <div class="next-card-eyebrow">UNBLOCKING DAG · 阻塞消除因果图谱与断路器</div>
        <div class="next-title-row">
          <h2>当前熔断战役因果排查与前置法定解锁链</h2>
          <span class="chip bad">${rows.length} 项硬约束阻断</span>
        </div>
        <p class="small muted">数据源：portfolio.nonterminal / mesh.blocked_bets_detail（本轮派生，非硬编码历史 BET）。</p>
      </div>
      ${flowHtml}
      <div class="next-unblock-cards">
        ${rows.map(b => `
          <div class="next-unblock-card">
            <div class="next-unblock-head">
              <div>
                <span class="chip bad">${esc(b.id)}</span>
                <strong>${esc(b.title)}</strong>
              </div>
              <span class="small text-bad">触碰公理: ${esc(b.breaker_axiom || '—')}</span>
            </div>
            <div class="next-unblock-reason">
              <strong>阻断根因：</strong>${esc(b.blocker_reason || 'NO_DATA')}
            </div>
            <div class="next-chain-box">
              <div class="small muted" style="margin-bottom: 6px;">前置法定解锁动作链 (顺序执行)：</div>
              <ol class="next-step-list">
                ${(b.unblocking_chain || []).map(step => `
                  <li>
                    <div class="next-step-row">
                      <span class="next-step-num">${step.step}</span>
                      <div class="next-step-info">
                        <strong>${esc(step.action)}</strong> · <span class="small muted">${esc(step.owner)}</span>
                        <div class="next-cmd-box">
                          <code>${esc(step.cmd)}</code>
                          <button class="btn small next-copy-btn" onclick="window.nextCopyCmd('${esc(step.cmd)}', this)">复制命令</button>
                        </div>
                      </div>
                    </div>
                  </li>
                `).join('')}
              </ol>
            </div>
            <div class="next-release-footer">
              <span>放行目标门禁：<strong class="text-good">${esc(b.release_gate || '—')}</strong></span>
              <a href="#workbench" class="btn small" onclick="window.nextGoSection('workbench'); return false;">进入工作台执行解除 ➔</a>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  // =========================================================================
  // 子系统 3: 下一步法定行动排程矩阵
  // =========================================================================
  let currentPlaneFilter = 'ALL';

  function renderNextActionMatrix(actions) {
    const el = $('next-action-matrix');
    if (!el) return;

    window.__NEXT_ACTIONS__ = actions;

    if (!actions || !actions.length) {
      el.innerHTML = `
        <div class="next-card-head">
          <div class="next-card-eyebrow">NEXT ACTIONS</div>
          <h2>下一步法定行动排程矩阵</h2>
          <p class="small muted">本轮无 structured_next_actions / next_actions → NO_DATA</p>
        </div>`;
      return;
    }

    const planes = [
      { key: 'ALL', name: '全部行动 (' + actions.length + ')' },
      { key: 'mandate', name: '意志面' },
      { key: 'delivery', name: '交付面' },
      { key: 'meta_law', name: '道法面' },
      { key: 'asset', name: '资产面' },
      { key: 'perception', name: '感知面' },
      { key: 'evolution', name: '演进面' }
    ];

    const filtered = currentPlaneFilter === 'ALL'
      ? actions
      : actions.filter(a => a.plane === currentPlaneFilter);

    el.innerHTML = `
      <div class="next-card-head">
        <div class="next-card-eyebrow">ACTION SEQUENCING MATRIX · 下一步法定行动矩阵</div>
        <div class="next-title-row">
          <h2>法定行动排程清单 (绑定 8 大主权全息面与门禁)</h2>
          <span class="small muted">显示 ${filtered.length} / ${actions.length} 项行动</span>
        </div>
        <p class="small muted">按严格序次推进。每一步均具有明确的主权归属面、责任角色、准入进入门、三维验收标准与硬性熔断红线。</p>
      </div>

      <!-- 全息面筛选器 -->
      <div class="next-filter-toolbar">
        <span class="small muted" style="margin-right: 8px;">按全息面筛选：</span>
        <div class="next-filter-chips">
          ${planes.map(p => `
            <button class="next-filter-chip ${currentPlaneFilter === p.key ? 'active' : ''}" onclick="window.nextFilterPlane('${p.key}')">
              ${esc(p.name)}
            </button>
          `).join('')}
        </div>
      </div>

      <!-- 行动卡片网格 -->
      <div class="next-matrix-grid">
        ${filtered.map(a => `
          <div class="next-action-card border-${a.badge_type || 'neutral'}">
            <div class="next-action-top">
              <div class="next-action-seq-badge">ACT-0${a.sequence}</div>
              <div class="next-action-plane-chip chip-${a.plane}">
                ${esc(a.plane_name)}
              </div>
              <span class="chip ${a.badge_type || 'neutral'} next-action-status">${esc(a.state)}</span>
            </div>

            <h3 class="next-action-title">${esc(a.title)}</h3>
            <div class="next-action-owner">
              <span class="small muted">责任角色：</span><strong>${esc(a.owner)}</strong>
            </div>

            <div class="next-action-details">
              <div class="next-detail-item">
                <span class="next-detail-tag tag-gate">准入门禁 (Entry)</span>
                <p class="small">${esc(a.gate)}</p>
              </div>
              <div class="next-detail-item">
                <span class="next-detail-tag tag-accept">验收标准 (Exit)</span>
                <p class="small">${esc(a.acceptance_criteria)}</p>
              </div>
              <div class="next-detail-item">
                <span class="next-detail-tag tag-breaker">熔断条件 (Breaker)</span>
                <p class="small text-bad">${esc(a.circuit_breaker)}</p>
              </div>
            </div>

            <div class="next-action-cmd-row">
              <div class="next-cmd-preview">
                <code>${esc(a.recommended_cmd)}</code>
              </div>
              <button class="btn small next-copy-btn" onclick="window.nextCopyCmd('${esc(a.recommended_cmd)}', this)">复制</button>
            </div>

            <div class="next-action-footer">
              <a href="${esc(a.target_route)}" class="btn small btn-outline" onclick="window.nextGoSection('${esc(a.target_route)}'); return false;">
                穿透至 ${esc(a.target_route)} 处理 ➔
              </a>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  window.nextFilterPlane = function (planeKey) {
    currentPlaneFilter = planeKey;
    renderNextActionMatrix(window.__NEXT_ACTIONS__ || []);
  };

  // =========================================================================
  // 子系统 4: 演进路线时序甘特与阶段里程碑
  // =========================================================================
  function renderRoadmapTimeline(roadmap, D) {
    const el = $('next-roadmap-timeline');
    if (!el) return;

    const milestones = Array.isArray(roadmap.milestones) ? roadmap.milestones : [];
    const currentCrit = (roadmap.dashboard_projection && roadmap.dashboard_projection.current && roadmap.dashboard_projection.current.critical_path) || 'NO_DATA';
    const critParts = String(currentCrit).split(/[-_to]+/i).map(s => s.trim().toUpperCase()).filter(Boolean);
    const failGates = (D && Array.isArray(D.gates))
      ? D.gates.filter(g => /FAIL|UNAVAILABLE|NOT_ADMITTED/i.test(String(g.verdict || g.status || ''))).map(g => g.id)
      : [];

    if (!milestones.length) {
      el.innerHTML = `
        <div class="next-card-head">
          <div class="next-card-eyebrow">ROADMAP TIMELINE</div>
          <h2>系统演化里程碑时序链条</h2>
          <p class="small muted">本轮 roadmap.milestones 缺失 → NO_DATA（不渲染硬编码 G0–G8）</p>
        </div>`;
      return;
    }

    const stateLabel = (st) => {
      const s = String(st || '').toLowerCase();
      if (s === 'blocked') return { text: '熔断受阻', cls: 'bad', node: 'node-blocked' };
      if (s === 'in_review') return { text: '审阅中', cls: 'warn', node: 'node-review' };
      if (s === 'done' || s === 'accepted' || s === 'complete') return { text: '已验收', cls: 'good', node: 'node-review' };
      if (s === 'active' || s === 'in_progress') return { text: '推进中', cls: 'warn', node: 'node-review' };
      return { text: s || 'NO_DATA', cls: 'neutral', node: 'node-planned' };
    };

    el.innerHTML = `
      <div class="next-card-head">
        <div class="next-card-eyebrow">ROADMAP TIMELINE · 阶段演进阶梯</div>
        <div class="next-title-row">
          <h2>系统演化里程碑时序链条 (关键路径: ${esc(currentCrit)})</h2>
          <span class="chip ${failGates.length ? 'bad' : 'warn'}">${failGates.length ? ('live 红门: ' + failGates.join(', ')) : '无 live FAIL 门禁'}</span>
        </div>
        <p class="small muted">遵循退出标准；上一阶段未获验收收据时，后续阶段禁止写模式入轨。节点状态来自 roadmap.milestones.state。</p>
      </div>

      <div class="next-timeline-container">
        <div class="next-timeline-track">
          ${milestones.map((m) => {
            const meta = stateLabel(m.state);
            const isCurrent = critParts.includes(String(m.id || '').toUpperCase()) || String(m.state||'').toLowerCase() === 'blocked' || String(m.state||'').toLowerCase() === 'in_review';
            return `
              <div class="next-timeline-node ${meta.node} ${isCurrent ? 'node-current' : ''}">
                <div class="next-node-indicator">
                  <span class="next-node-id">${esc(m.id)}</span>
                </div>
                <div class="next-node-card">
                  <div class="next-node-state chip ${meta.cls}">${esc(meta.text)}</div>
                  <h4 class="next-node-title">${esc(m.title || m.id)}</h4>
                  <div class="next-node-meta small muted">
                    <span>并发限制: ${m.writer_limit != null ? m.writer_limit : '—'} 写者</span>
                    ${m.gate_members && m.gate_members.length ? `<br><span>关卡: ${esc(m.gate_members.join(', '))}</span>` : ''}
                  </div>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `;
  }

  // 3. Mount & Auto-Run
  function initNextUI() {
    renderNextHub();
  }

  // Always wait for DOMContentLoaded to ensure all elements exist
  document.addEventListener('DOMContentLoaded', initNextUI);

  window.addEventListener('hashchange', () => {
    const hash = (location.hash || '').replace('#', '').split('?')[0];
    if (hash === 'next') {
      renderNextHub();
    }
  });

  window.renderNextHub = renderNextHub;

})();
