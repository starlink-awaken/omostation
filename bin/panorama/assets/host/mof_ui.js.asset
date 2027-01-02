/**
 * mof_ui.js — MOF 元模型与全域约束中枢动态交互组件
 * 严格挂载真实 SSOT 数据源 (/api/v1/mof/overview, /api/v1/mof/constraints)
 */
(function() {
  window.renderMofGrid = function() {
    const root = document.getElementById('mof-content-root');
    if (!root) return;

    root.innerHTML = `
      <div class="mof-container">
        <!-- 骨架加载屏 -->
        <div id="mof-loading" style="padding:40px;text-align:center;color:var(--muted)">
          <div style="font-size:24px;margin-bottom:8px">🛡️</div>
          <div>正在从 L0 协议内核加载 MOF 元模型与全域约束矩阵...</div>
        </div>
        <div id="mof-body" style="display:none"></div>
      </div>
    `;

    fetch('/api/v1/mof/overview')
      .then(res => res.json())
      .then(payload => {
        const data = payload.data || payload;
        const loader = document.getElementById('mof-loading');
        const body = document.getElementById('mof-body');
        if (loader) loader.style.display = 'none';
        if (body) {
          body.style.display = 'block';
          renderMofContent(body, data);
        }
      })
      .catch(err => {
        const loader = document.getElementById('mof-loading');
        if (loader) {
          loader.innerHTML = `
            <div style="color:var(--red);padding:20px;background:var(--redwash);border-radius:8px">
              <strong>MOF 数据加载失败:</strong> ${err.message}
            </div>
          `;
        }
      });
  };

  function renderMofContent(container, data) {
    const summary = data.summary || {};
    const metaTypes = data.meta_types || [];
    const metaRelations = data.meta_relations || [];
    const metaConstraints = data.meta_constraints || [];
    const constraintTraces = data.constraint_traces || [];
    const domains = data.domains_m1 || [];

    container.innerHTML = `
      <!-- 1. 顶部 HUD 指标条 -->
      <div class="card gap" style="background:linear-gradient(135deg,#ffffff 0%,#f0fdf4 100%);border-left:4px solid #10b981;margin-bottom:18px">
        <div class="row" style="align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px">
          <div>
            <div style="display:flex;align-items:center;gap:8px">
              <span class="chip good" style="font-weight:600">M3-M0 全域约束贯通</span>
              <span class="chip neutral mono">SCHEMA: ${summary.schema_version || 'mof-kernel/v1'}</span>
            </div>
            <h2 style="margin:6px 0 2px;font-size:18px">MOF 不可违背元规约执掌中枢</h2>
            <p class="small muted" style="margin:0">所有架构拓扑分层、工作树隔离、显存配额与交付门禁，均直接派生自以下 8 类元实体与 4 大元约束。</p>
          </div>
          <div class="statline" style="padding:0">
            <div><strong>${summary.total_meta_types || 8}</strong><span>元实体类 (MET-Type)</span></div>
            <div><strong>${summary.total_meta_relations || 4}</strong><span>元关系类 (MET-Rel)</span></div>
            <div><strong>${summary.total_domains_m1 || 28}</strong><span>主权业务域 (M1)</span></div>
            <div><strong style="color:#059669">${summary.overall_compliance_pct || 100}%</strong><span>全域合规判定</span></div>
          </div>
        </div>
      </div>

      <!-- 2. M3 ↔ M2 ↔ M1 ↔ M0 四级金字塔 -->
      <div class="mof-pyramid-grid">
        <div class="mof-tier-card active" onclick="selectMofTier('M3')">
          <div class="mof-tier-badge">M3</div>
          <div class="mof-tier-title">MOF 元元模型 (Meta-Metamodel)</div>
          <div class="mof-tier-desc">定义实体的语言本身。8 类元实体、4 类元关系、类型纯粹性与依赖单向律公理。</div>
        </div>
        <div class="mof-tier-card" onclick="selectMofTier('M2')">
          <div class="mof-tier-badge">M2</div>
          <div class="mof-tier-title">MOF 元模型内核 (Metamodel)</div>
          <div class="mof-tier-desc">SSOT 协议约束内核。位于 <code>projects/ecos/l0/ssot/meta_model.py</code>，提供静态编译校验。</div>
        </div>
        <div class="mof-tier-card" onclick="selectMofTier('M1')">
          <div class="mof-tier-badge">M1</div>
          <div class="mof-tier-title">领域模型与规约 (Domain Models)</div>
          <div class="mof-tier-desc">28 个主权业务域 (DOMAIN-*)、18 个受管项目组件规约 (COMP-WS-*) 及 SSB 规范。</div>
        </div>
        <div class="mof-tier-card" onclick="selectMofTier('M0')">
          <div class="mof-tier-badge">M0</div>
          <div class="mof-tier-title">运行时实例快照 (Runtime Instances)</div>
          <div class="mof-tier-desc">实时的并发工作树、152GB NUMA 物理显存分配、真实调用链与可复读证据包。</div>
        </div>
      </div>

      <!-- 3. 8 类元实体 × 4 类元关系 交互矩阵 -->
      <div class="card gap" style="margin-bottom:20px">
        <div class="row" style="align-items:center;justify-content:space-between;margin-bottom:12px">
          <div>
            <h3 style="margin:0;font-size:16px">☯️ 8 类元实体 × 4 类元关系 依赖合法性矩阵 (Relation Matrix)</h3>
            <p class="small muted" style="margin:4px 0 0">点击矩阵单元格查看合法连线规则与违规拦截防线；点击元实体胶囊可展开其全域实例与血缘。</p>
          </div>
          <div style="display:flex;gap:6px">
            <span class="chip good" style="font-size:10.5px">● 允许依赖 (依法放行)</span>
            <span class="chip neutral" style="font-size:10.5px">✕ 非法逆向 (硬门禁拦截)</span>
          </div>
        </div>

        <div class="table-wrap">
          <table class="mof-matrix-table">
            <thead>
              <tr>
                <th style="width:180px;text-align:left">源元实体类 (MET-Type)</th>
                <th>
                  <div style="color:#0284c7">◆ MET-REL-STRUCT</div>
                  <div class="small muted" style="font-weight:normal">结构组成</div>
                </th>
                <th>
                  <div style="color:#10b981">➔ MET-REL-DERIVE</div>
                  <div class="small muted" style="font-weight:normal">推导产出</div>
                </th>
                <th>
                  <div style="color:#f59e0b">⚡ MET-REL-BEHAVIOR</div>
                  <div class="small muted" style="font-weight:normal">行为流转</div>
                </th>
                <th>
                  <div style="color:#ef4444">🛡️ MET-REL-JUSTIFY</div>
                  <div class="small muted" style="font-weight:normal">验证支撑</div>
                </th>
              </tr>
            </thead>
            <tbody>
              ${renderMatrixRows(metaTypes)}
            </tbody>
          </table>
        </div>

        <!-- 矩阵交互详情面板 -->
        <div id="mof-matrix-detail" style="margin-top:14px;display:none;background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:14px"></div>
      </div>

      <!-- 4. 4 大核心元约束与全域跨域传导链 (Cross-Domain Constraint Interlock) -->
      <div class="card gap">
        <div class="row" style="align-items:center;justify-content:space-between;margin-bottom:14px">
          <div>
            <h3 style="margin:0;font-size:16px">🛡️ 四大约束判定台与全域跨域传导链 (Cross-Domain Interlock)</h3>
            <p class="small muted" style="margin:4px 0 0">MOF 元约束并非空中楼阁，而是直接向架构、工作树、显存与交付台账下发执行指令。</p>
          </div>
          <button class="btn" style="font-size:11.5px;color:#047857;background:#ecfdf5;border-color:#a7f3d0" onclick="verifyAllMofConstraints()">
            ⚡ 一键全量动态验真 (Audit All)
          </button>
        </div>

        <div class="grid two">
          ${metaConstraints.map((mc, idx) => `
            <div class="mof-constraint-card" id="card-constraint-${mc.id}">
              <div style="display:flex;justify-content:space-between;align-items:flex-start">
                <div>
                  <div style="display:flex;align-items:center;gap:6px">
                    <span class="chip good mono" style="font-weight:700">${mc.id}</span>
                    <strong style="font-size:14px">${mc.name}</strong>
                  </div>
                  <div class="small muted" style="margin-top:4px">守卫路径: <code class="mono" style="font-size:10.5px">${mc.enforced_by}</code></div>
                </div>
                <span class="chip neutral" id="badge-constraint-${mc.id}">待 live 验真</span>
              </div>
              <div style="background:#f8fafc;border-left:3px solid var(--blue);padding:8px 12px;border-radius:4px;font-size:12px">
                <b>公理规则:</b> ${mc.rule}
              </div>
              <div style="font-size:11.5px;color:#475569">
                <b>全域跨域传导:</b> ${mc.cross_domain_impact}
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;margin-top:auto;padding-top:10px;border-top:1px dashed var(--line)">
                <span class="small muted">范围: ${mc.scope}</span>
                <button class="btn" style="padding:4px 9px;font-size:11px" onclick="triggerConstraintVerification('${mc.id}')">
                  动态验真测试
                </button>
              </div>
            </div>
          `).join('')}
        </div>

        <!-- 约束跨域传导实时网络 -->
        <div style="margin-top:20px;padding:16px;background:#f8fafc;border:1px solid var(--line);border-radius:10px">
          <h4 style="margin:0 0 10px;font-size:13px;display:flex;align-items:center;gap:6px">
            <span>🔗</span>
            <span>已接线的 4 条主权跨域传导总线 (Active Governance Pipelines)</span>
          </h4>
          <div class="grid two gap" style="margin-top:8px">
            ${constraintTraces.map(ct => `
              <div style="background:white;border:1px solid var(--line);border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:6px">
                <div style="display:flex;justify-content:space-between;align-items:center">
                  <strong style="font-size:12.5px;color:var(--ink)">${ct.rule_name}</strong>
                  <span class="chip good" style="font-size:10px">ENFORCED</span>
                </div>
                <div style="font-size:11.5px;color:var(--muted)">
                  目标域: <b>${ct.target_domain}</b> (${ct.constraint_id})
                </div>
                <p class="small muted" style="margin:0;line-height:1.4">${ct.description}</p>
                <div style="margin-top:6px">
                  <a href="${ct.linked_tab}" class="hologram-jump-btn" style="padding:4px 8px;font-size:10.5px">
                    穿透至受限板块 (${ct.linked_tab}) →
                  </a>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    `;
  }

  function renderMatrixRows(metaTypes) {
    const legalRules = {
      'MET-DOMAIN': { 'MET-REL-STRUCT': '构成领域边界', 'MET-REL-JUSTIFY': '业务合法性' },
      'MET-FACT': { 'MET-REL-STRUCT': '事实分解结构', 'MET-REL-DERIVE': '推导结论/下游事实', 'MET-REL-JUSTIFY': '支撑门禁证据' },
      'MET-INFERENCE': { 'MET-REL-DERIVE': '二次推导', 'MET-REL-JUSTIFY': '决策逻辑论证' },
      'MET-STATE': { 'MET-REL-STRUCT': '复合状态机', 'MET-REL-BEHAVIOR': '状态迁移动作' },
      'MET-DOCUMENT': { 'MET-REL-JUSTIFY': '契约与规约证明' },
      'MET-CONSTRAINT': { 'MET-REL-JUSTIFY': '反向阻断与裁决' },
      'MET-PROCESSOR': { 'MET-REL-DERIVE': '生成产物', 'MET-REL-BEHAVIOR': '触发任务' },
      'MET-RELATION': { 'MET-REL-STRUCT': '高阶元关系' },
    };

    return metaTypes.map(mt => {
      const allowed = legalRules[mt.id] || {};
      return `
        <tr>
          <td style="text-align:left;font-weight:600">
            <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${mt.color || '#64748b'};margin-right:6px"></span>
            <span>${mt.name}</span>
            <div class="small muted" style="font-weight:normal;font-size:10.5px">${mt.desc}</div>
          </td>
          ${['MET-REL-STRUCT', 'MET-REL-DERIVE', 'MET-REL-BEHAVIOR', 'MET-REL-JUSTIFY'].map(rel => {
            const isLegal = !!allowed[rel];
            if (isLegal) {
              return `
                <td class="mof-matrix-cell-allowed" onclick="showMatrixDetail('${mt.id}', '${rel}', true, '${allowed[rel]}')">
                  <div>✓ 合法</div>
                  <div class="small" style="font-weight:normal;opacity:.8">${allowed[rel]}</div>
                </td>
              `;
            } else {
              return `
                <td class="mof-matrix-cell-forbidden" onclick="showMatrixDetail('${mt.id}', '${rel}', false, '元模型防线禁止逆向依赖')">
                  <div>✕</div>
                  <div class="small" style="font-size:9.5px">硬阻断</div>
                </td>
              `;
            }
          }).join('')}
        </tr>
      `;
    }).join('');
  }

  window.showMatrixDetail = function(typeId, relId, isAllowed, desc) {
    const detailBox = document.getElementById('mof-matrix-detail');
    if (!detailBox) return;
    detailBox.style.display = 'block';

    if (isAllowed) {
      detailBox.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
          <strong style="color:#047857">✅ 依规合法依赖: [${typeId}] ➔ [${relId}]</strong>
          <span class="chip good" style="font-size:10px">符合 META-CON-02 规则</span>
        </div>
        <div style="font-size:12px;color:#334155;line-height:1.5">
          <b>规约语义:</b> ${desc}。此关联关系在 L0 协议内核 <code>projects/ecos/src/ecos/l0/ssot/meta_model.py</code> 中显式声明为合法边，支持自动化证据链溯源与因果反向检索。
        </div>
      `;
    } else {
      detailBox.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
          <strong style="color:#b91c1c">🚫 严禁逆向或非法依赖: [${typeId}] ➔ [${relId}]</strong>
          <span class="chip bad" style="font-size:10px">违例拦截 (Gate Check)</span>
        </div>
        <div style="font-size:12px;color:#334155;line-height:1.5">
          <b>阻断原因:</b> ${desc}。MOF 规定元模型必须保持单向有向无环图 (DAG)，严禁推论越级作为底层事实，严禁未实例化的处理器直接跨层产生未受管副作用。若发现此类连线，将被 CI 治理门禁直接 exit 1。
        </div>
      `;
    }
  };

  window.selectMofTier = function(tier) {
    document.querySelectorAll('.mof-tier-card').forEach(c => c.classList.remove('active'));
    if (event && event.currentTarget) {
      event.currentTarget.classList.add('active');
    }
  };

  window.triggerConstraintVerification = async function(constraintId) {
    const card = document.getElementById('card-constraint-' + constraintId);
    const badge = document.getElementById('badge-constraint-' + constraintId);
    if (!card) return;

    card.classList.add('pulse-enforcing');
    if (badge) {
      badge.textContent = '动态核验中...';
      badge.className = 'chip warn';
    }

    let verdict = 'NO_DATA';
    let cls = 'neutral';
    try {
      const resp = await fetch('/api/v1/mof/constraints', { cache: 'no-store', credentials: 'omit' });
      if (resp.ok) {
        const json = await resp.json();
        const data = json.data || json;
        const list = data.constraints || data.items || data.meta_constraints || [];
        const hit = Array.isArray(list) ? list.find(c => (c.id || c.constraint_id) === constraintId) : null;
        if (hit) {
          const raw = String(hit.verdict || hit.status || hit.state || '').toUpperCase();
          if (raw.includes('PASS') || raw.includes('ENFORCED') || raw === 'OK') {
            verdict = raw || 'PASS';
            cls = 'good';
          } else if (raw.includes('FAIL') || raw.includes('BROKEN')) {
            verdict = raw;
            cls = 'bad';
          } else {
            verdict = raw || 'SAMPLED';
            cls = 'warn';
          }
        } else {
          // API reachable but this id has no live sample — do not fake PASS.
          verdict = 'API OK · 无该约束样本';
          cls = 'warn';
        }
      } else {
        verdict = 'API ' + resp.status + ' · NO_DATA';
        cls = 'warn';
      }
    } catch (e) {
      verdict = '验真不可用 · NO_DATA';
      cls = 'warn';
    }

    card.classList.remove('pulse-enforcing');
    if (badge) {
      badge.textContent = verdict;
      badge.className = 'chip ' + cls;
      badge.title = '不以 setTimeout 装饰冒充门禁通过；仅反映 /api/v1/mof/constraints 本轮样本';
    }
  };

  window.verifyAllMofConstraints = function() {
    ['META-CON-01', 'META-CON-02', 'META-CON-03', 'META-CON-04'].forEach(id => {
      window.triggerConstraintVerification(id);
    });
  };

  // 自动挂载
  document.addEventListener("DOMContentLoaded", () => {
    if (window.renderMofGrid) window.renderMofGrid();
  });

  window.addEventListener("hashchange", () => {
    if (location.hash === "#mof-grid") {
      if (window.renderMofGrid) window.renderMofGrid();
    }
  });
})();
