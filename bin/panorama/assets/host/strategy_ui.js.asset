/* Strategic observatory extension. Presentation only: no dispatch or SSOT writes. */
(function () {
  'use strict';
  const D = window.D || {};
  if (document.getElementById('strategy-ui-styles')) return;

  const byId = id => document.getElementById(id);
  const list = value => Array.isArray(value) ? value : [];
  const value = input => input == null ? '' : (typeof input === 'object' ? JSON.stringify(input) : String(input));
  const safe = input => esc(value(input));
  const lower = input => value(input).toLocaleLowerCase();
  const unique = values => [...new Set(values.map(value).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const S = D.strategic;
  const strategy = S || { source_states: [], documents: [], model: { macro: { nodes: [], edges: [] }, loops: [] }, trace: { nodes: [], edges: [], gaps: [], root_ids: [], cycles: [] }, metrics: [], records: {}, proposals: [], reports: {} };
  const observed = strategy.observed_at || D.observed_at || D.generated_at;

  function bindFilter(element, handler) {
    if (!element) return;
    // Search blur can emit change between pointerdown and click. A redraw there
    // detaches the pressed result. Text inputs use input only; selects change only.
    const select = element.tagName === 'SELECT';
    element.oninput = select ? null : handler;
    element.onchange = select ? handler : null;
  }

  function optionList(values, allLabel) {
    return '<option value="">' + safe(allLabel) + '</option>' + unique(values).map(item => '<option value="' + safe(item) + '">' + safe(item) + '</option>').join('');
  }

  function sourcePath(source) { return value(source?.path || source || '来源未提供'); }
  function sourceLine(source) { return source && typeof source === 'object' && source.line != null ? ' · line ' + value(source.line) : ''; }
  function hashScopeText(source) {
    const scope = source && typeof source === 'object' ? value(source.hash_scope || source.sha256_scope || source.digest_basis) : '';
    if (!scope) return '摘要范围未提供；不据此声称全文件摘要';
    if (/^prefix/i.test(scope)) return scope + ' · 仅前缀 / 非全文件摘要';
    return scope + ' · 按来源声明的摘要范围';
  }
  function factText(facts) {
    if (!facts || typeof facts !== 'object') return value(facts) || '未提供';
    return Object.entries(facts).map(([key, item]) => key + ': ' + value(item)).join('\n') || '未提供';
  }
  function sourceRefsText(refs) {
    return list(refs).map(ref => {
      if (!ref || typeof ref !== 'object') return value(ref);
      return [sourcePath(ref) + sourceLine(ref), ref.sha256 ? 'sha256 ' + value(ref.sha256) : 'sha256 未提供', hashScopeText(ref), ref.observed_at ? 'observed ' + value(ref.observed_at) : ''].filter(Boolean).join('\n');
    }).filter(Boolean).join('\n') || '无来源引用';
  }
  function setText(id, input) { const node = byId(id); if (node) node.textContent = value(input); }
  function setPairs(container, pairs) {
    container.replaceChildren();
    const dl = document.createElement('dl'); dl.className = 'strategy-detail-grid';
    pairs.forEach(([term, description]) => {
      const dtNode = document.createElement('dt'); dtNode.textContent = value(term);
      const dd = document.createElement('dd'); dd.textContent = description === undefined || description === null || description === '' ? '未提供' : value(description);
      dl.append(dtNode, dd);
    });
    container.appendChild(dl);
  }
  function download(name, body, type) {
    const blob = new Blob([body], { type });
    const anchor = document.createElement('a');
    anchor.href = URL.createObjectURL(blob); anchor.download = name; anchor.click();
    setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
  }
  function panel(id, eyebrow, title, lead) {
    const section = document.createElement('section');
    section.id = id; section.className = 'section strategy-section'; section.setAttribute('aria-labelledby', 'title-' + id);
    section.innerHTML = '<div class="section-head"><div class="eyebrow">' + safe(eyebrow) + '</div><h1 id="title-' + safe(id) + '">' + safe(title) + '</h1><p class="lead">' + safe(lead) + '</p></div>';
    const footer = document.querySelector('footer.foot');
    byId('main').insertBefore(section, footer || null);
    return section;
  }
  function empty(message) { return '<div class="empty">' + safe(message) + '</div>'; }

  const styles = document.createElement('style');
  styles.id = 'strategy-ui-styles';
  styles.textContent = `
    .strategy-section{min-width:0}.strategy-boundary{border-left:3px solid var(--blue);background:#e9f0f7;padding:13px 16px;border-radius:0 9px 9px 0;color:#38546c;font-size:12px}.strategy-grid{display:grid;gap:18px}.strategy-two{grid-template-columns:minmax(0,1.55fr) minmax(260px,.75fr)}.strategy-three{grid-template-columns:repeat(3,minmax(0,1fr))}.strategy-toolbar{display:flex;align-items:end;gap:10px;flex-wrap:wrap;margin:14px 0}.strategy-toolbar label{display:flex;flex-direction:column;gap:4px;min-width:130px;color:var(--muted);font-size:11px}.strategy-toolbar label.grow{flex:1;min-width:190px}.strategy-toolbar input,.strategy-toolbar select{width:100%;max-width:100%;min-width:0}.strategy-scroll{max-width:100%;overflow:auto;border:1px solid var(--line);border-radius:11px;background:#f8fafc}.strategy-macro-layout{display:grid;gap:13px;min-width:0}.strategy-svg{display:block;min-width:780px;width:max(100%,var(--strategy-svg-width,780px));max-width:none;height:auto}.strategy-svg [role=button]{cursor:pointer;outline-offset:-3px}.strategy-svg [role=button]:hover rect,.strategy-svg [role=button]:focus rect{stroke:var(--blue);stroke-width:2.5}.strategy-svg [role=button] text{pointer-events:none}.strategy-macro-detail-wrap{border:1px solid var(--line);border-radius:10px;background:#f5f8fb;padding:0 14px}.strategy-macro-detail-wrap>summary{font-weight:600}.strategy-detail{background:#f5f8fb;border:1px solid var(--line);border-radius:10px;padding:15px;min-width:0;overflow-wrap:anywhere}.strategy-macro-detail-wrap .strategy-detail{border:0;padding:4px 0 14px}.strategy-detail h3{font-family:var(--display);font-size:18px}.strategy-detail-grid{display:grid;grid-template-columns:108px minmax(0,1fr);gap:7px 13px;margin:0;font-size:12px}.strategy-detail-grid dt{color:var(--muted)}.strategy-detail-grid dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.strategy-source-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}.strategy-source-state{padding:12px;border:1px solid var(--line);border-radius:9px;background:#f7f9fb;min-width:0}.strategy-source-state p{margin:5px 0;overflow-wrap:anywhere}.strategy-source-state.failed{border-color:#d8b7a9;background:#fff8ee}.strategy-source-table{min-width:860px}.strategy-pager{display:flex;justify-content:flex-end;align-items:center;gap:10px;flex-wrap:wrap;margin-top:13px}.strategy-pager .btn:disabled{opacity:.45;cursor:default}.strategy-legend{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:10px 0;color:var(--muted);font-size:11px}.strategy-legend i{width:19px;height:9px;display:inline-block;margin-right:5px;background:var(--bluewash);border:1px solid #96abc2}.strategy-legend i.dashed{background:transparent;border-style:dashed}.strategy-lens-note{font-size:11px;color:var(--muted)}
    .strategy-trace-layout{display:grid;grid-template-columns:minmax(280px,1.25fr) minmax(250px,.75fr);gap:15px}.strategy-trace-tree{max-height:650px;overflow:auto;border:1px solid var(--line);border-radius:10px;padding:11px;background:#f7f9fb}.strategy-tree-row{display:grid;grid-template-columns:18px minmax(0,1fr) auto;align-items:start;gap:7px;padding:7px;border-bottom:1px solid #e2e9ef}.strategy-tree-row:last-child{border:0}.strategy-tree-row button{border:0;background:transparent;color:var(--ink);text-align:left;padding:0;min-width:0;overflow-wrap:anywhere}.strategy-tree-row button:hover,.strategy-tree-row button:focus{color:var(--blue);text-decoration:underline}.strategy-tree-branch{color:#91a4b6;font-family:var(--mono)}.strategy-cycle{color:var(--amber);font:10px var(--mono)}.strategy-gap-list{display:grid;gap:8px}.strategy-gap{padding:11px;border:1px dashed #bd8b59;border-radius:8px;background:#fff9ef;overflow-wrap:anywhere}.strategy-doc{padding:12px;border-bottom:1px solid var(--line)}.strategy-doc:last-child{border:0}.strategy-heading{padding:5px 0;overflow-wrap:anywhere}.strategy-heading-code{font:10px var(--mono);color:var(--muted)}
    .strategy-radar-shell{display:grid;grid-template-columns:minmax(340px,.85fr) minmax(240px,1.15fr);gap:18px;align-items:start}.strategy-radar{width:100%;max-width:520px;height:auto;margin:auto}.strategy-radar text{font-family:var(--body);font-size:11px;fill:var(--muted)}.strategy-radar .radar-grid{fill:none;stroke:#dbe4eb;stroke-width:1}.strategy-radar .radar-axis{stroke:#ccd9e4}.strategy-radar .radar-axis.unknown{stroke:var(--amber);stroke-dasharray:4 5}.strategy-radar .radar-observation{stroke:var(--blue);stroke-width:2.5;fill:none}.strategy-radar .radar-known{fill:var(--blue);stroke:white;stroke-width:2}.strategy-radar .radar-unknown{fill:var(--amber);font:bold 15px var(--mono)}.strategy-scorecards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.strategy-score{padding:13px;border:1px solid var(--line);background:#f8fafc;border-radius:9px;min-width:0;overflow-wrap:anywhere}.strategy-score strong{display:block;overflow-wrap:anywhere}.strategy-score .score-value{font:22px var(--mono);margin:7px 0}.strategy-score-reason{margin:0;color:var(--muted);font-size:11px;overflow-wrap:anywhere}.strategy-score details{max-width:100%;overflow-wrap:anywhere}.strategy-score [data-axis-reason-full]{font:10px/1.55 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}.strategy-table{min-width:980px}.strategy-obligations{display:grid;gap:8px}.strategy-obligation{border-left:3px solid var(--amber);background:#fff7e9;padding:10px 12px;font-size:12px;min-width:0;overflow-wrap:anywhere}
    .strategy-loop-canvas{display:grid;grid-template-columns:repeat(3,minmax(120px,1fr));gap:10px;align-items:stretch}.strategy-loop-part{padding:12px;border:1px solid var(--line);border-radius:9px;background:#f7f9fb;min-height:88px;overflow-wrap:anywhere}.strategy-loop-part strong{display:block;font:10px var(--mono);color:var(--blue);letter-spacing:.8px;margin-bottom:6px}.strategy-loop-edges{display:grid;gap:7px}.strategy-loop-edge{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:8px;align-items:center;padding:9px;border-bottom:1px solid var(--line);font-size:12px}.strategy-loop-sign{font:10px var(--mono);color:var(--blue);white-space:nowrap}.strategy-legal-links{display:flex;gap:8px;flex-wrap:wrap}.strategy-legal-links a{text-decoration:none}.strategy-conflict{border:1px solid #dbc9a7;border-radius:9px;background:#fffbf2;margin-top:9px;padding:0 13px}.strategy-conflict summary{font-weight:600}.strategy-conflict-ref{padding:11px;border-top:1px dashed #d7c39e;overflow-wrap:anywhere}.strategy-conflict-ref blockquote{margin:7px 0;padding:8px 11px;border-left:3px solid var(--amber);background:white}.strategy-conflict-ref a{overflow-wrap:anywhere}
    .strategy-tabs{display:flex;gap:4px;overflow-x:auto;padding:3px;border:1px solid var(--line);border-radius:10px;background:#e6edf3}.strategy-tabs button{border:0;border-radius:7px;padding:8px 12px;background:transparent;color:var(--muted);white-space:nowrap}.strategy-tabs button[aria-selected=true]{background:white;color:var(--ink);box-shadow:var(--shadow)}.strategy-records{display:grid;gap:9px}.strategy-record{padding:13px;border:1px solid var(--line);border-radius:9px;background:#f8fafc;overflow-wrap:anywhere}.strategy-record h3{margin-bottom:5px}.strategy-record pre{max-width:100%;white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere}.strategy-record-meta{display:flex;gap:7px;flex-wrap:wrap}.strategy-memory-lanes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}.strategy-memory-lane{padding:9px;border:1px dashed #aabccd;border-radius:8px;color:var(--muted);font-size:11px}.strategy-report-layout{display:grid;grid-template-columns:minmax(220px,.65fr) minmax(0,1.35fr);gap:15px}.strategy-report-preview{white-space:pre-wrap;background:#f7f9fb;border:1px solid var(--line);border-radius:9px;padding:13px;font:11px/1.65 var(--mono);max-height:290px;overflow:auto}.strategy-candidate{padding:13px;border:1px solid #dbc9a7;background:#fffbf2;border-radius:9px;overflow-wrap:anywhere}.strategy-warning{color:var(--amber);font-size:12px}.strategy-section .table-wrap{max-width:100%}
    @media(max-width:1100px){.strategy-two,.strategy-radar-shell{grid-template-columns:1fr}.strategy-source-strip,.strategy-scorecards{grid-template-columns:repeat(2,minmax(0,1fr))}}
    @media(max-width:720px){aside nav{display:flex!important;overflow-x:auto;gap:8px;scroll-snap-type:x proximity;padding-bottom:4px}.strategy-two,.strategy-trace-layout,.strategy-report-layout{grid-template-columns:1fr}.strategy-source-strip,.strategy-scorecards,.strategy-memory-lanes{grid-template-columns:1fr}.strategy-toolbar{align-items:stretch}.strategy-toolbar label{flex:1 1 120px}.strategy-toolbar label.grow{flex-basis:100%}.strategy-detail-grid{grid-template-columns:1fr;gap:2px}.strategy-detail-grid dd{margin-bottom:7px}.strategy-loop-canvas{grid-template-columns:1fr 1fr}.strategy-radar-shell{display:block}.strategy-radar{min-width:340px}.strategy-radar-wrap{overflow:auto}.strategy-svg{min-width:760px}.strategy-section{max-width:100%;overflow:hidden}.strategy-scroll{width:100%}}
    @media(max-width:410px){.strategy-loop-canvas{grid-template-columns:1fr}.strategy-section .card{max-width:100%}}
    @media(prefers-reduced-motion:reduce){.strategy-tabs,.strategy-trace-tree{scroll-behavior:auto}}
    @media print{.strategy-toolbar,.strategy-tabs,.strategy-legal-links{display:none}.strategy-scroll{overflow:visible}.strategy-svg{min-width:0}.strategy-two,.strategy-trace-layout,.strategy-report-layout,.strategy-radar-shell{grid-template-columns:1fr}.strategy-section{overflow:visible}}
  `;
  document.head.appendChild(styles);

  // Nav building removed: strategy_ui.js previously built a 5-group nav here,
  // but workbench_ui.js (loaded later in refresh.py concat order) unconditionally
  // overwrites the nav with its own 6-group layout via nav.replaceChildren().
  // This made the entire block above dead code. Nav is now owned by a single
  // canonical array in ui_extensions.js (window.ZHIXING_NAV_GROUPS), consumed by
  // both workbench_ui.js and ecosystem_ui.js -- see BET-Y2Q1-SURFACE-01.

  // panorama/metrics/loops each already have a richer, hand-authored static
  // counterpart in template.html with the SAME id (a long-standing dual-
  // render duplicate-id situation, not introduced here). Both halves were
  // already displaying together via go()'s per-element id===name toggle
  // (see template.html), so nothing was hidden -- but sharing an id is
  // invalid HTML and silently breaks any future getElementById('metrics')-
  // style lookup. Giving this half its own id (kept in sync with the
  // primary route via go()'s RELATED_SECTIONS alias table) fixes that
  // without changing what's visible on either route.
  const panorama = panel('panorama-atlas', 'STRATEGY / PROVENANCE MAP', '从纲领看见合法路径', '用四个镜头阅读目的、体系、控制与执行。图上的线是有来源的设计关系，不是运行遥测或正式绑定。');
  const trace = panel('trace', 'EXECUTION / TRACEABILITY', '每个对象都有来路，也允许断链', '搜索全部已采集实体，沿明确关系查看上下游；循环、缺引用和未关联对象不会被隐藏。');
  const metrics = panel('metrics-evidence', 'EVIDENCE / SIX-DIMENSION VECTOR', '度量证据，不合成愿景进度', '只把有明确标准化和直接数值证明的结果画入六维向量。未知不是零，诊断健康也不是最终目标。');
  const loops = panel('loops-feedback', 'ARCHITECTURE / FEEDBACK LOOPS', '区分设计中的闭环与运行中的反馈', '逐个查看传感、控制、执行、反馈、延迟与刹车。未取得直接运行证据时，成熟度保持未证明。');
  const learning = panel('learning', 'KNOWLEDGE / EVOLUTION', '把问题变成可审议的学习输入', '问题、复盘、知识、报告和候选在这里保持来源与权威边界；本页不写 Ledger、Memory、规则或调度队列。');

  const sourceStates = list(strategy.source_states);
  const sourceObserved = item => /^(OK|AVAILABLE|OBSERVED|CURRENT)$/i.test(value(item.status));
  const sourceError = item => /ERROR|UNAVAILABLE|FAILED|INVALID|MISSING|STALE/i.test(value(item.status));
  const sourcePartial = item => item.partial === true || /^PARTIAL$/i.test(value(item.status));
  function sourceCard(item) {
    const failed = sourceError(item) || sourcePartial(item);
    const previous = item.previous_observed_at || item.last_success_at || item.previous_at;
    return '<article class="strategy-source-state' + (failed ? ' failed' : '') + '"><div class="row"><strong class="mono">' + safe(item.id || 'source') + '</strong>' + chip(item.status || 'UNKNOWN', failed ? 'warn' : 'neutral') + '</div><p class="small">' + safe(sourcePath(item)) + '</p><p class="small mono">SHA-256 ' + safe(item.sha256 || '未提供') + '<br>' + safe(hashScopeText(item)) + '</p><p class="small muted">本次状态观测 ' + safe(dt(item.observed_at || observed)) + '</p>' + (failed ? '<p class="small"><b>失败说明：</b>' + safe(item.reason || '未提供原因') + '<br><b>上次可用观测：</b>' + safe(previous ? dt(previous) : '此前成功时间未提供') + '</p>' : '') + (sourcePartial(item) ? '<p class="strategy-warning">读取标记为 partial。</p>' : '') + '</article>';
  }
  function sourceSummaryMarkup() {
    if (!S) return empty('战略数据尚未注入。等待下一次同代刷新；当前不生成替代事实。');
    if (!sourceStates.length) return empty('本次战略快照没有 source_states；来源完整性不可证明。');
    const observedCount = sourceStates.filter(sourceObserved).length;
    const errorCount = sourceStates.filter(sourceError).length;
    const partialCount = sourceStates.filter(sourcePartial).length;
    return '<div id="strategy-source-summary" class="statline"><div><strong>' + sourceStates.length + '</strong><span>已列来源</span></div><div><strong>' + observedCount + '</strong><span>observed</span></div><div><strong>' + errorCount + '</strong><span>errors</span></div><div><strong>' + partialCount + '</strong><span>partial</span></div></div><p class="small muted">这些是采集来源状态计数，不是服务健康、业务价值或愿景进度。</p>';
  }

  panorama.innerHTML += '<div class="strategy-boundary">展示范围：advisory presentation。OMO 仍是唯一控制面；节点点击只查看来源或跳转既有只读面板，不创建任务。</div><div class="card gap"><div class="row"><div><h2>宏观主图</h2><p class="small muted">最多展示 23 个 source-derived 节点；详细对象进入追溯树。</p></div>' + chip(S ? (strategy.state || 'OBSERVED') : 'UNAVAILABLE', S ? 'neutral' : 'warn') + '</div><div class="strategy-toolbar"><label for="strategy-macro-lens">阅读镜头<select id="strategy-macro-lens"><option value="overall">总体</option><option value="systems">体系</option><option value="control">控制</option><option value="execution">执行</option></select></label><button type="button" class="btn" id="strategy-download-svg">下载当前 SVG</button><span id="strategy-macro-scope" class="strategy-lens-note"></span></div><div class="strategy-macro-layout"><div><div class="strategy-legend"><span><i></i>来源节点</span><span><i class="dashed"></i>advisory / 声明关系</span><span>原尺寸标签 · 图内横向滚动</span></div><div class="strategy-scroll"><div id="strategy-macro-map"></div></div></div><details id="strategy-macro-detail-wrap" class="strategy-macro-detail-wrap"><summary>节点来源详情 · 选择节点后展开</summary><div id="strategy-macro-detail" class="strategy-detail" aria-live="polite"><p class="small muted">这里显示 source key、章节、行号和下钻入口。</p></div></details></div></div><div id="strategy-source-states" class="card gap"><div class="row"><div><h2>来源诊断</h2><p class="small muted">主图优先；这里只摘要异常，完整逐文件索引按需展开。</p></div>' + chip('采集诊断', 'neutral') + '</div>' + sourceSummaryMarkup() + '<div id="strategy-source-preview" class="strategy-source-strip"></div><details id="strategy-source-diagnostics" class="gap"><summary>查看全部来源诊断</summary><div class="strategy-toolbar"><label class="grow" for="strategy-source-search">搜索来源<input id="strategy-source-search" type="search" placeholder="ID、路径、状态、原因、SHA…"></label><label for="strategy-source-status">状态<select id="strategy-source-status"></select></label></div><p id="strategy-source-count" class="small muted" aria-live="polite"></p><div class="table-wrap"><table class="strategy-source-table"><thead><tr><th>来源 / 路径</th><th>状态</th><th>原因 / 时间</th><th>摘要</th></tr></thead><tbody id="strategy-source-rows"></tbody></table></div><div id="strategy-source-pager" class="strategy-pager"></div></details></div>';

  const macro = strategy.model?.macro || {};
  const macroNodes = list(macro.nodes).slice(0, 23);
  const macroEdges = list(macro.edges);
  const detailExample = macro.detail_example || {};
  const detailNodes = list(detailExample.nodes);
  const detailEdges = list(detailExample.relations);
  const detailBand = node => {
    const kind = lower(node.kind);
    if (/result|commitment|contract/.test(kind)) return 'result_to_commitment';
    if (/support|role|queue|cell/.test(kind)) return 'roles_and_capacity';
    if (/assignment|execution|evidence|observation|evaluation/.test(kind)) return 'execution_to_verdict';
    return 'learning_and_amendment';
  };
  const allMacroNodes = [...macroNodes, ...detailNodes];
  function lensMatch(node, lens) {
    if (lens === 'overall') return true;
    const words = lower([node.band, node.kind, node.id, node.label].join(' '));
    if (lens === 'control') return /control|govern|authority|omo|decision|控制|治理|主权/.test(words);
    if (lens === 'execution') return /execut|evidence|run|work|bet|value|执行|证据|运行|价值/.test(words);
    return !/execut|evidence|run|work|bet|control|govern|authority|omo|执行|证据|运行|控制|治理/.test(words);
  }
  function macroSvg(nodes, edges) {
    if (!nodes.length) return '<div class="empty">没有可显示的宏观节点。来源不可用时不绘制占位架构。</div>';
    const encountered = [...new Set(nodes.map(node => value(node.band || 'unclassified')))];
    const semanticOrder = ['sovereignty', 'meta_system', 'core_systems', 'cross_cutting_planes', 'end_to_end_loops', 'institutional_continuity', 'control_levels', 'result_to_commitment', 'roles_and_capacity', 'execution_to_verdict', 'learning_and_amendment'];
    const bands = [...semanticOrder.filter(band => encountered.includes(band)), ...encountered.filter(band => !semanticOrder.includes(band))];
    const grouped = bands.map(band => [band, nodes.filter(node => value(node.band || 'unclassified') === band)]);
    const max = Math.max(...grouped.map(([, items]) => items.length), 1);
    const width = Math.max(780, max * 180 + 100), height = grouped.length * 112 + 60;
    const positions = {};
    grouped.forEach(([band, items], row) => items.forEach((node, col) => { positions[node.id] = { x: 80 + col * 180, y: 42 + row * 112, band }; }));
    const visible = new Set(nodes.map(node => value(node.id)));
    const edgeMarkup = edges.filter(edge => visible.has(value(edge.from)) && visible.has(value(edge.to))).map(edge => {
      const from = positions[edge.from], to = positions[edge.to];
      return '<g><path d="M ' + (from.x + 140) + ' ' + (from.y + 32) + ' C ' + (from.x + 160) + ' ' + (from.y + 32) + ', ' + (to.x - 20) + ' ' + (to.y + 32) + ', ' + to.x + ' ' + (to.y + 32) + '" fill="none" stroke="#8197aa" stroke-width="1.5" stroke-dasharray="5 4" marker-end="url(#strategy-arrow)"/><title>' + safe(edge.label || edge.relation_basis || 'declared relation') + '</title></g>';
    }).join('');
    const bandMarkup = grouped.map(([band], row) => '<text data-macro-band="' + safe(band) + '" x="18" y="' + (76 + row * 112) + '" fill="#60778c" font-size="10" font-family="monospace" transform="rotate(-90 18 ' + (76 + row * 112) + ')">' + safe(band) + '</text><line x1="43" x2="' + (width - 25) + '" y1="' + (134 + row * 112) + '" y2="' + (134 + row * 112) + '" stroke="#e1e8ee"/>' ).join('');
    function labelLines(input) {
      const chars = Array.from(value(input));
      const lines = ['']; let units = 0, truncated = false;
      for (const char of chars) {
        const size = /[^\u0000-\u00ff]/.test(char) ? 2 : 1;
        if (units + size > 16) {
          if (lines.length === 2) { truncated = true; break; }
          lines.push(''); units = 0;
        }
        lines[lines.length - 1] += char; units += size;
      }
      if (truncated) lines[1] = lines[1].replace(/.$/, '') + '…';
      return lines;
    }
    const nodeMarkup = nodes.map(node => {
      const point = positions[node.id], label = value(node.label || node.id), lines = labelLines(label);
      return '<g role="button" tabindex="0" data-macro-id="' + safe(node.id) + '" transform="translate(' + point.x + ' ' + point.y + ')"><rect width="140" height="64" rx="8" fill="#eef3f8" stroke="#9fb3c5"/><text class="strategy-svg-label" x="12" y="19" fill="#203a52" font-size="12" font-family="sans-serif">' + lines.map((line, index) => '<tspan x="12" dy="' + (index ? 15 : 0) + '">' + safe(line) + '</tspan>').join('') + '</text><text x="12" y="55" fill="#60778c" font-size="9" font-family="monospace">' + safe(node.kind || node.band || 'node') + '</text><title>' + safe(label + ' · ' + (node.description || '')) + '</title></g>';
    }).join('');
    return '<svg id="strategy-macro-svg" class="strategy-svg" style="--strategy-svg-width:' + width + 'px" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + width + ' ' + height + '" aria-label="战略宏观来源关系图"><defs><marker id="strategy-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" fill="#8197aa"/></marker></defs>' + bandMarkup + edgeMarkup + nodeMarkup + '</svg>';
  }
  function showMacro(id) {
    const node = allMacroNodes.find(item => value(item.id) === value(id)); if (!node) return;
    const sourceDoc = strategy.model?.source_documents?.[node.source_key] || {};
    const detail = byId('strategy-macro-detail'); detail.replaceChildren();
    const title = document.createElement('h3'); title.textContent = value(node.label || node.id); detail.appendChild(title);
    const description = document.createElement('p'); description.className = 'small'; description.textContent = value(node.description || '未提供说明'); detail.appendChild(description);
    setPairs(detail, [['节点 ID', node.id], ['Band / kind', [node.band || detailBand(node), node.kind].filter(Boolean).join(' · ')], ['来源 key', node.source_key], ['来源文档', sourceDoc.title || sourceDoc.path || 'source_documents 未解析'], ['来源 SHA-256', sourceDoc.sha256], ['摘要范围', hashScopeText(sourceDoc)], ['章节', node.section], ['行号', node.line], ['关系边界', 'design_only / advisory presentation；不是正式绑定或运行遥测']]);
    byId('strategy-macro-detail-wrap').open = true;
    const target = /^[-_a-zA-Z0-9]+$/.test(value(node.ref_panel)) && byId(node.ref_panel) ? node.ref_panel : 'trace';
    const anchor = document.createElement('a'); anchor.className = 'btn'; anchor.href = '#' + target; anchor.textContent = '前往相关只读面板 →'; detail.appendChild(anchor);
    const objectAnchor = document.createElement('a'); objectAnchor.className = 'btn';
    objectAnchor.dataset.observerEntity = 'architecture:' + node.id;
    objectAnchor.href = '#workbench?' + new URLSearchParams({ entity: 'architecture:' + node.id, generation: D.generation_id || '' });
    objectAnchor.textContent = '查看此架构对象的来源与关系 →'; detail.appendChild(objectAnchor);
  }
  function renderMacro() {
    const lens = byId('strategy-macro-lens').value;
    let nodes, edges, scope;
    if (lens === 'execution' && detailNodes.length) {
      const endpointIds = new Set(detailEdges.flatMap(edge => [value(edge.from), value(edge.to)]));
      const context = macroNodes.filter(node => endpointIds.has(value(node.id)));
      nodes = [...context, ...detailNodes.map(node => ({ ...node, band: detailBand(node) }))];
      edges = detailEdges;
      scope = 'design_only advisory drill · ' + detailNodes.length + ' 个关键执行对象；不是 canonical binding';
    } else {
      nodes = macroNodes.filter(node => lensMatch(node, lens)); edges = macroEdges;
      scope = '显示 ' + nodes.length + ' / ' + macroNodes.length + ' 个 source-derived 宏观节点 · ' + lens + ' 镜头';
    }
    byId('strategy-macro-map').innerHTML = macroSvg(nodes, edges);
    setText('strategy-macro-scope', scope + ' · 原尺寸标签（≥12px）· 在图内横向滚动');
    byId('strategy-macro-map').onclick = event => { const item = event.target.closest('[data-macro-id]'); if (item) showMacro(item.dataset.macroId); };
    byId('strategy-macro-map').onkeydown = event => { if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('[data-macro-id]')) { event.preventDefault(); showMacro(event.target.dataset.macroId); } };
  }
  bindFilter(byId('strategy-macro-lens'), renderMacro);
  byId('strategy-download-svg').onclick = () => {
    const svg = byId('strategy-macro-svg');
    if (!svg) return;
    download('zhixing-strategic-' + byId('strategy-macro-lens').value + '.svg', new XMLSerializer().serializeToString(svg), 'image/svg+xml;charset=utf-8');
  };
  renderMacro();

  const sourcePageSize = 25;
  let sourcePage = 0;
  byId('strategy-source-status').innerHTML = optionList(sourceStates.map(item => item.status || 'UNKNOWN'), '全部状态');
  const previewErrors = sourceStates.filter(sourceError).slice(0, 3);
  byId('strategy-source-preview').innerHTML = previewErrors.map(sourceCard).join('') || (sourceStates.length ? '<p class="small muted">本次没有 error / unavailable / stale 状态；partial 仍按上方计数与完整诊断单列。</p>' : empty(S ? '没有 source_states；来源完整性不可证明。' : '等待战略来源快照。'));
  function renderSourceStates() {
    const query = lower(byId('strategy-source-search').value.trim());
    const status = byId('strategy-source-status').value;
    const selected = sourceStates.filter(item => (!query || lower([item.id, item.path, item.status, item.reason, item.sha256, item.hash_scope, item.sha256_scope, item.digest_basis].join(' ')).includes(query)) && (!status || value(item.status || 'UNKNOWN') === status));
    const pages = Math.max(1, Math.ceil(selected.length / sourcePageSize));
    sourcePage = Math.min(sourcePage, pages - 1);
    const visible = selected.slice(sourcePage * sourcePageSize, (sourcePage + 1) * sourcePageSize);
    setText('strategy-source-count', selected.length + ' / ' + sourceStates.length + ' 条来源 · 第 ' + (sourcePage + 1) + ' / ' + pages + ' 页 · 每页 ' + sourcePageSize + ' 条');
    byId('strategy-source-rows').innerHTML = visible.map(item => {
      const failed = sourceError(item) || sourcePartial(item), previous = item.previous_observed_at || item.last_success_at || item.previous_at;
      return '<tr><td><strong class="mono">' + safe(item.id || 'source') + '</strong><div class="small">' + safe(sourcePath(item)) + '</div></td><td>' + chip(item.status || 'UNKNOWN', failed ? 'warn' : 'neutral') + (sourcePartial(item) ? '<div class="strategy-warning">partial</div>' : '') + '</td><td>' + safe(item.reason || '未提供异常原因') + '<div class="small muted">状态观测 ' + safe(dt(item.observed_at || observed)) + '<br>上次可用 ' + safe(previous ? dt(previous) : '未提供') + '</div></td><td class="mono">' + safe(item.sha256 || '无 SHA-256') + '<br>' + safe(hashScopeText(item)) + '</td></tr>';
    }).join('') || '<tr><td colspan="4" class="empty">当前筛选没有来源；原始索引未被改写。</td></tr>';
    byId('strategy-source-pager').innerHTML = '<button type="button" class="btn" data-source-page="previous"' + (sourcePage === 0 ? ' disabled' : '') + '>上一页</button><span class="small muted">' + (sourcePage + 1) + ' / ' + pages + '</span><button type="button" class="btn" data-source-page="next"' + (sourcePage >= pages - 1 ? ' disabled' : '') + '>下一页</button>';
  }
  bindFilter(byId('strategy-source-search'), () => { sourcePage = 0; renderSourceStates(); });
  bindFilter(byId('strategy-source-status'), () => { sourcePage = 0; renderSourceStates(); });
  byId('strategy-source-pager').onclick = event => {
    const button = event.target.closest('[data-source-page]'); if (!button || button.disabled) return;
    sourcePage += button.dataset.sourcePage === 'next' ? 1 : -1; renderSourceStates();
  };
  renderSourceStates();

  trace.innerHTML += '<div class="strategy-boundary">只沿 relation_basis 明确的边导航。树采用 visited、深度 10 和 300 节点预算；被截断、循环和孤立项都会留下标记。</div><div class="card gap"><div class="strategy-toolbar"><label class="grow" for="strategy-trace-search">搜索全部有界实体<input id="strategy-trace-search" type="search" placeholder="ID、标题、来源、facts…"></label><label for="strategy-trace-kind">类型<select id="strategy-trace-kind"></select></label><label for="strategy-trace-status">状态<select id="strategy-trace-status"></select></label><button type="button" class="btn" id="strategy-trace-expand">展开根</button><button type="button" class="btn" id="strategy-trace-collapse">收起根</button></div><p id="strategy-trace-count" class="small muted" aria-live="polite"></p><div class="strategy-trace-layout"><div id="strategy-trace-tree" class="strategy-trace-tree"></div><div id="strategy-trace-detail" class="strategy-detail" aria-live="polite"><h3>选择一个实体</h3><p class="small muted">查看上游、下游、来源和事实字段。</p></div></div></div><div class="strategy-grid strategy-two gap"><article class="card"><h2>缺失引用</h2><div id="strategy-missing-gaps" class="strategy-gap-list"></div></article><article class="card"><h2>未关联分区</h2><div id="strategy-unbound-gaps" class="strategy-gap-list"></div></article></div><article class="card gap"><div class="row"><div><h2>文档章节树</h2><p class="small muted">章节来源和审阅状态与 requirement mapping 分开显示。</p></div>' + chip('需求映射 UNKNOWN', 'warn') + '</div><div id="strategy-document-tree"></div></article>';
  const traceNodes = list(strategy.trace?.nodes);
  const traceEdges = list(strategy.trace?.edges);
  const nodeById = new Map(traceNodes.map(node => [value(node.id), node]));
  function objectLink(id, label, knownOther = false) {
    if (!knownOther && !nodeById.has(id)) return safe(label || id);
    return '<a data-observer-entity="' + safe(id) + '" href="#workbench?' + safe(new URLSearchParams({entity: id, generation: D.generation_id}).toString()) + '">' + safe(label || id) + '</a>';
  }
  const outgoing = new Map(), incoming = new Map();
  traceEdges.forEach(edge => {
    const from = value(edge.from), to = value(edge.to);
    if (!outgoing.has(from)) outgoing.set(from, []); if (!incoming.has(to)) incoming.set(to, []);
    outgoing.get(from).push(edge); incoming.get(to).push(edge);
  });
  byId('strategy-trace-kind').innerHTML = optionList(traceNodes.map(node => node.kind), '全部类型');
  byId('strategy-trace-status').innerHTML = optionList(traceNodes.map(node => node.status), '全部状态');
  let rootsCollapsed = false;
  let selectedTraceId = null;
  function traceMatches(node) {
    const query = lower(byId('strategy-trace-search').value.trim()), kind = byId('strategy-trace-kind').value, status = byId('strategy-trace-status').value;
    return (!query || lower([node.id, node.title, sourcePath(node.source), factText(node.facts)].join(' ')).includes(query)) && (!kind || value(node.kind) === kind) && (!status || value(node.status) === status);
  }
  function traceRow(node, depth, cycle) {
    return '<div class="strategy-tree-row" style="padding-left:' + Math.min(depth, 10) * 15 + 'px"' + (cycle ? ' data-cycle="true"' : '') + '><span class="strategy-tree-branch">' + (depth ? '└' : '◆') + '</span><button type="button" data-trace-id="' + safe(node.id) + '"><strong>' + safe(node.title || node.id) + '</strong><span class="mono">' + safe(node.id) + '</span></button><span>' + (cycle ? '<span class="strategy-cycle">CYCLE</span>' : chip('源声明 ' + value(node.facts?.declared_status ?? node.status ?? 'unknown'), 'neutral')) + '</span></div>';
  }
  function renderTrace() {
    const filtered = traceNodes.filter(traceMatches), filtersActive = Boolean(byId('strategy-trace-search').value || byId('strategy-trace-kind').value || byId('strategy-trace-status').value);
    let markup = '', budget = 300;
    if (filtersActive) markup = filtered.map(node => traceRow(node, 0, false)).join('');
    else if (rootsCollapsed) markup = list(strategy.trace?.root_ids).map(id => nodeById.get(value(id))).filter(Boolean).map(node => traceRow(node, 0, false)).join('');
    else {
      const globalSeen = new Set();
      function walk(id, depth, path) {
        const node = nodeById.get(value(id)); if (!node || budget-- <= 0 || depth > 10) return '';
        const cycle = path.has(value(id)); if (cycle) return traceRow(node, depth, true);
        if (globalSeen.has(value(id))) return '';
        globalSeen.add(value(id)); const nextPath = new Set(path); nextPath.add(value(id));
        return traceRow(node, depth, false) + list(outgoing.get(value(id))).map(edge => walk(edge.to, depth + 1, nextPath)).join('');
      }
      const roots = list(strategy.trace?.root_ids).length ? list(strategy.trace.root_ids) : traceNodes.filter(node => !incoming.has(value(node.id))).map(node => node.id);
      markup = roots.map(id => walk(id, 0, new Set())).join('');
      traceNodes.filter(node => !globalSeen.has(value(node.id))).forEach(node => { markup += traceRow(node, 0, false); });
      if (budget <= 0) markup += '<p class="strategy-warning">达到 300 节点显示预算；请用搜索缩小范围。</p>';
    }
    byId('strategy-trace-tree').innerHTML = markup || empty('当前筛选没有实体；不会把缺失解释为零。');
    setText('strategy-trace-count', '显示 ' + filtered.length + ' / ' + traceNodes.length + ' 个已采集实体 · ' + traceEdges.length + ' 条明确边 · scope ' + value(strategy.trace?.scope || '未提供'));
    byId('strategy-trace-tree').dataset.renderRevision = String(Number(byId('strategy-trace-tree').dataset.renderRevision || 0) + 1);
  }
  function showTrace(id) {
    const node = nodeById.get(value(id)); if (!node) return;
    selectedTraceId = id;
    const upstream = list(incoming.get(value(id))).map(edge => value(edge.from) + ' [' + value(edge.relation) + ' · ' + value(edge.relation_basis) + ']');
    const downstream = list(outgoing.get(value(id))).map(edge => value(edge.to) + ' [' + value(edge.relation) + ' · ' + value(edge.relation_basis) + ']');
    const detail = byId('strategy-trace-detail');
    setPairs(detail, [['实体', node.title || node.id], ['全局视图 ID', node.id], ['类型 / 记录状态', [node.kind, node.status].filter(Boolean).join(' · ')], ['源声明', node.facts?.declared_status ?? node.status], ['本次证明', '此视图未独立复验声明；统一对象视图分别列出证明与新鲜度。'], ['证据层级', node.evidence_class], ['上游 upstream', upstream.join('\n') || '无已采集上游'], ['下游 downstream', downstream.join('\n') || '无已采集下游'], ['事实', factText(node.facts)], ['来源', sourcePath(node.source) + sourceLine(node.source)], ['SHA-256', node.source?.sha256], ['摘要范围', hashScopeText(node.source)], ['来源观测', node.source?.observed_at || node.observed_at]]);
    const linked = [node.id, ...list(incoming.get(value(id))).map(edge => edge.from), ...list(outgoing.get(value(id))).map(edge => edge.to)];
    const navigation = document.createElement('div'); navigation.className = 'strategy-toolbar';
    [...new Set(linked)].filter(key => nodeById.has(value(key))).forEach(key => {
      const target = nodeById.get(value(key)), anchor = document.createElement('a'); anchor.className = 'btn';
      anchor.dataset.observerEntity = key; anchor.href = '#workbench?' + new URLSearchParams({ entity: key, generation: D.generation_id || '' });
      anchor.textContent = (key === node.id ? '统一对象：' : '关联：') + value(target.title || key); navigation.appendChild(anchor);
    });
    detail.appendChild(navigation);
    const inEdges = list(incoming.get(value(id)));
    const outEdges = list(outgoing.get(value(id)));
    detail.appendChild(renderTraceSubgraph(node, inEdges, outEdges));
  }
  function renderTraceSubgraph(node, inEdges, outEdges) {
    const wrap = document.createElement('div');
    wrap.className = 'strategy-trace-subgraph-wrap';
    wrap.style.cssText = 'margin:12px 0;padding:12px;background:#f8fafc;border:1px solid #d0dee8;border-radius:8px;overflow-x:auto;min-width:0;';
    const upNodes = inEdges.map(e => nodeById.get(value(e.from))).filter(Boolean);
    const downNodes = outEdges.map(e => nodeById.get(value(e.to))).filter(Boolean);
    const maxSide = Math.max(upNodes.length, downNodes.length, 1);
    const height = Math.max(140, Math.min(260, maxSide * 55 + 30));
    const width = 580;
    const cy = height / 2;
    const planeColors = {
      control: { stroke: '#b54a54', fill: '#fbf0f1', text: '#9b2c36', sym: '🛡️' },
      business: { stroke: '#ac721a', fill: '#fffbf0', text: '#85540e', sym: '💼' },
      delivery: { stroke: '#2e7e79', fill: '#eef7f4', text: '#1e5e5a', sym: '🚀' },
      swarm: { stroke: '#3a64b3', fill: '#eff6ff', text: '#254b8c', sym: '🤝' },
      knowledge: { stroke: '#15803d', fill: '#f0fdf4', text: '#166534', sym: '📚' },
      evolution: { stroke: '#7c3aed', fill: '#f5f3ff', text: '#5b21b6', sym: '🧬' }
    };
    const cPl = planeColors[(node.plane || '').toLowerCase()] || { stroke: '#3a64b3', fill: '#eef5fb', text: '#1b365d', sym: '▫️' };
    let svgContent = '';
    svgContent += '<defs><marker id="subgraph-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 z" fill="#3a64b3"/></marker></defs>';
    const cWidth = 160, cHeight = 46, cx = (width - cWidth) / 2, cNodeY = cy - cHeight / 2;
    svgContent += '<g class="subgraph-center"><rect x="' + cx + '" y="' + cNodeY + '" width="' + cWidth + '" height="' + cHeight + '" rx="8" fill="' + cPl.fill + '" stroke="' + cPl.stroke + '" stroke-width="2"/>';
    svgContent += '<text x="' + (cx + 10) + '" y="' + (cy + 4) + '" font-size="12">' + cPl.sym + '</text>';
    svgContent += '<text x="' + (cx + 28) + '" y="' + (cy - 3) + '" font-size="11" font-weight="bold" fill="' + cPl.text + '">' + safe((node.title || node.id).slice(0, 14)) + '</text>';
    svgContent += '<text x="' + (cx + 28) + '" y="' + (cy + 13) + '" font-size="9" font-family="monospace" fill="#60778c">' + safe((node.id || '').slice(0, 18)) + '</text></g>';
    if (upNodes.length === 0) {
      svgContent += '<g><rect x="20" y="' + (cy - 16) + '" width="110" height="32" rx="6" fill="#f1f5f9" stroke="#94a3b8" stroke-dasharray="3 3"/><text x="75" y="' + (cy + 4) + '" font-size="10" fill="#64748b" text-anchor="middle">无已采集上游 (Root)</text></g>';
    } else {
      const upSpacing = height / (upNodes.length + 1);
      upNodes.slice(0, 4).forEach((un, idx) => {
        const uy = upSpacing * (idx + 1) - 16;
        const uPl = planeColors[(un.plane || '').toLowerCase()] || { stroke: '#cbd5e1', fill: '#ffffff', text: '#334155', sym: '▫️' };
        svgContent += '<g style="cursor:pointer" data-trace-id="' + safe(un.id) + '">';
        svgContent += '<rect x="15" y="' + uy + '" width="125" height="32" rx="6" fill="' + uPl.fill + '" stroke="' + uPl.stroke + '" stroke-width="1.2"/>';
        svgContent += '<text x="' + 22 + '" y="' + (uy + 20) + '" font-size="10">' + uPl.sym + '</text>';
        svgContent += '<text x="36" y="' + (uy + 15) + '" font-size="10" font-weight="bold" fill="' + uPl.text + '">' + safe((un.title || un.id).slice(0, 11)) + '</text>';
        svgContent += '<text x="36" y="' + (uy + 26) + '" font-size="8" font-family="monospace" fill="#94a3b8">' + safe(un.id.slice(0, 14)) + '</text>';
        svgContent += '<title>点击跳转聚焦: ' + safe(un.title || un.id) + '</title></g>';
        svgContent += '<path d="M 140 ' + (uy + 16) + ' C 170 ' + (uy + 16) + ', 180 ' + cy + ', ' + cx + ' ' + cy + '" fill="none" stroke="' + uPl.stroke + '" stroke-width="1.5" marker-end="url(#subgraph-arrow)"/>';
      });
    }
    if (downNodes.length === 0) {
      svgContent += '<g><rect x="' + (width - 130) + '" y="' + (cy - 16) + '" width="110" height="32" rx="6" fill="#f1f5f9" stroke="#94a3b8" stroke-dasharray="3 3"/><text x="' + (width - 75) + '" y="' + (cy + 4) + '" font-size="10" fill="#64748b" text-anchor="middle">无已采集下游 (Leaf)</text></g>';
    } else {
      const downSpacing = height / (downNodes.length + 1);
      downNodes.slice(0, 4).forEach((dn, idx) => {
        const dy = downSpacing * (idx + 1) - 16;
        const dPl = planeColors[(dn.plane || '').toLowerCase()] || { stroke: '#cbd5e1', fill: '#ffffff', text: '#334155', sym: '▫️' };
        svgContent += '<g style="cursor:pointer" data-trace-id="' + safe(dn.id) + '">';
        svgContent += '<rect x="' + (width - 140) + '" y="' + dy + '" width="125" height="32" rx="6" fill="' + dPl.fill + '" stroke="' + dPl.stroke + '" stroke-width="1.2"/>';
        svgContent += '<text x="' + (width - 133) + '" y="' + (dy + 20) + '" font-size="10">' + dPl.sym + '</text>';
        svgContent += '<text x="' + (width - 119) + '" y="' + (dy + 15) + '" font-size="10" font-weight="bold" fill="' + dPl.text + '">' + safe((dn.title || dn.id).slice(0, 11)) + '</text>';
        svgContent += '<text x="' + (width - 119) + '" y="' + (dy + 26) + '" font-size="8" font-family="monospace" fill="#94a3b8">' + safe(dn.id.slice(0, 14)) + '</text>';
        svgContent += '<title>点击跳转聚焦: ' + safe(dn.title || dn.id) + '</title></g>';
        svgContent += '<path d="M ' + (cx + cWidth) + ' ' + cy + ' C ' + (width - 170) + ' ' + cy + ', ' + (width - 170) + ' ' + (dy + 16) + ', ' + (width - 140) + ' ' + (dy + 16) + '" fill="none" stroke="' + dPl.stroke + '" stroke-width="1.5" marker-end="url(#subgraph-arrow)"/>';
      });
    }
    wrap.innerHTML = '<div style="font-size:12px;font-weight:600;margin-bottom:6px;color:#203a52;display:flex;justify-content:space-between"><span>🔗 动态因果拓扑子图 (Causal Subgraph · 八面贯通)</span><span style="font-size:10px;color:var(--muted);font-weight:normal">点击上下游节点直接重绘聚焦</span></div><svg viewBox="0 0 ' + width + ' ' + height + '" style="width:100%;min-width:480px;height:auto;display:block">' + svgContent + '</svg>';
    wrap.onclick = event => {
      const btn = event.target.closest('[data-trace-id]');
      if (btn && btn.dataset.traceId) showTrace(btn.dataset.traceId);
    };
    return wrap;
  }
  [byId('strategy-trace-search'), byId('strategy-trace-kind'), byId('strategy-trace-status')].forEach(node => bindFilter(node, renderTrace));
  byId('strategy-trace-tree').onclick = event => { const button = event.target.closest('[data-trace-id]'); if (button) showTrace(button.dataset.traceId); };
  byId('strategy-trace-expand').onclick = () => { rootsCollapsed = false; renderTrace(); };
  byId('strategy-trace-collapse').onclick = () => { rootsCollapsed = true; renderTrace(); };
  renderTrace();
  const gapMarkup = items => items.map(gap => '<article class="strategy-gap"><div class="row"><strong>' + safe(gap.title || gap.id) + '</strong>' + chip(gap.severity || gap.kind || 'gap', 'warn') + '</div><p class="small">' + safe(gap.next_action || '需要来源提供明确下一动作') + '</p><p class="small muted mono">' + safe(gap.entity_id || '未绑定实体') + ' · ' + safe(sourcePath(gap.source)) + '</p></article>').join('') || empty('本次有界来源未列出此类缺口；不代表全局不存在。');
  const gaps = list(strategy.trace?.gaps);
  const missingGaps = gaps.filter(gap => /missing|absent|unavailable|缺失/i.test(value(gap.kind)));
  const unboundGaps = gaps.filter(gap => !missingGaps.includes(gap));
  byId('strategy-missing-gaps').innerHTML = gapMarkup(missingGaps);
  byId('strategy-unbound-gaps').innerHTML = gapMarkup(unboundGaps);
  const documents = list(strategy.documents);
  byId('strategy-document-tree').innerHTML = documents.map(doc => '<article class="strategy-doc"><div class="row"><div><strong>' + safe(doc.title || doc.id) + '</strong><div class="mono small">' + safe(doc.id) + '</div></div><div>' + chip(doc.approval_state || 'UNKNOWN', doc.approval_state === 'accepted' ? 'good' : 'neutral') + chip(doc.authority_class || 'UNKNOWN', 'neutral') + '</div></div><p class="small muted">来源 ' + safe(doc.path) + ' · ' + safe(doc.sha256 || '无 SHA') + '<br>' + safe(hashScopeText(doc)) + '</p>' + list(doc.sections).map(section => '<div class="strategy-heading" style="padding-left:' + Math.max(0, Number(section.level || 1) - 1) * 16 + 'px"><span class="strategy-heading-code">' + safe(section.id) + ' · line ' + safe(section.line ?? '?') + '</span> ' + safe(section.title) + '</div>').join('') + '<p class="strategy-warning">需求映射：未知／未建立。章节索引不构成 requirement completeness。</p></article>').join('') || empty('没有已采集文档章节。来源与 requirement mapping 均保持未知。');

  metrics.innerHTML += '<div class="strategy-boundary">禁止显示总体完成率、done/total 愿景进度或加权合成分。下方“距离”只列未满足的证据义务，不估算时间。</div><div class="card gap"><div class="strategy-radar-shell"><div class="strategy-radar-wrap"><div id="strategy-radar"></div></div><div><h2>有证据的目标向量</h2><p class="small">六个结果维度：价值、信任、运行、学习、制度连续性、可持有。只有 normalization.score 为数值且 evidence_class 明确为 proven 的观测进入图形。</p><div id="strategy-axis-status" class="strategy-scorecards"></div><p class="note gap">结构完整率、引用覆盖和来源健康属于诊断指标，不是最终目标达成，也不进入未证明的结果轴。</p></div></div></div><div class="card gap"><div class="strategy-toolbar"><label class="grow" for="strategy-metric-search">搜索指标<input id="strategy-metric-search" type="search" placeholder="标题、单位、证据、缺失原因…"></label><label for="strategy-metric-dimension">维度<select id="strategy-metric-dimension"></select></label><label for="strategy-metric-category">类别<select id="strategy-metric-category"></select></label></div><p id="strategy-metric-count" class="small muted"></p><div class="table-wrap"><table class="strategy-table"><thead><tr><th>指标 / 边界</th><th>类别 / 维度</th><th>Current / baseline</th><th>Target / denominator</th><th>窗口 / exclusions</th><th>来源 / status</th></tr></thead><tbody id="strategy-metric-rows"></tbody></table></div></div><div class="grid two gap"><article class="card"><h2>未满足证据义务</h2><div id="strategy-metric-obligations" class="strategy-obligations"></div></article><article class="card"><h2>诊断健康（单列）</h2><div id="strategy-diagnostic-metrics"></div></article></div>';
  const allMetrics = list(strategy.metrics);
  const axes = [
    ['value', '价值', /^(value|价值)$/i], ['trust', '信任', /^(trust|信任)$/i], ['operation', '运行', /^(operation|operational|operations|runtime|运行)$/i],
    ['learning', '学习', /^(learning|learn|学习)$/i], ['continuity', '制度连续性', /institution|continuity|制度|连续/i], ['holdability', '可持有', /hold|ownership|portable|可持有/i]
  ];
  const allowedEvidence = new Set(['proven_numeric', 'verified_numeric', 'direct_numeric_proof', 'outcome_observation_numeric', 'human_verdict_numeric']);
  const allowedVerdicts = new Set(['PROVEN', 'VERIFIED', 'OBSERVED']);
  const isDiagnostic = metric => lower(metric.category) === 'diagnostic' || /diagnostic|structural|collector_availability/.test(lower(metric.evidence_class));
  const provenMetric = metric => {
    const score = metric?.normalization?.score;
    return !isDiagnostic(metric) && allowedEvidence.has(lower(metric.evidence_class)) && allowedVerdicts.has(value(metric.verdict).toUpperCase()) && typeof metric.current === 'number' && Number.isFinite(metric.current) && typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1 && Boolean(metric.observed_at);
  };
  const axisAssessments = axes.map(([, , pattern]) => {
    const dimensionMetrics = allMetrics.filter(metric => !isDiagnostic(metric) && pattern.test(value(metric.dimension)));
    // axis:* rows are explicit UNKNOWN sentinels from the projection. They
    // provide the empty-axis reason, but do not permanently veto later
    // substantive observations on that same dimension.
    const substantive = dimensionMetrics.filter(metric => !value(metric.id).startsWith('axis:'));
    const required = substantive.length ? substantive : dimensionMetrics;
    const failed = required.filter(metric => !provenMetric(metric));
    if (!required.length || failed.length) return { metric: null, required, failed, reason: !required.length ? '该维度没有已采集必需指标' : failed.map(metric => value(metric.title || metric.id) + ': ' + value(metric.missing_reason || metric.verdict || metric.evidence_class || 'proof missing')).join('；') };
    const weakest = required.reduce((left, right) => left.normalization.score <= right.normalization.score ? left : right);
    return { metric: weakest, required, failed: [], reason: '全部 ' + required.length + ' 项必需指标有直接证明；显示最弱项 ' + value(weakest.title || weakest.id) + '，不取平均' };
  });
  const axisMetrics = axisAssessments.map(item => item.metric);
  function polar(index, radius, center = 180) { const angle = -Math.PI / 2 + index * Math.PI / 3; return [center + Math.cos(angle) * radius, center + Math.sin(angle) * radius]; }
  function renderRadar() {
    const grid = [35, 70, 105, 140].map(radius => '<polygon class="radar-grid" points="' + axes.map((_, index) => polar(index, radius).join(',')).join(' ') + '"/>').join('');
    const knownPoints = axisMetrics.map((metric, index) => metric ? polar(index, Math.max(0, Math.min(1, metric.normalization.score)) * 140) : null);
    const segments = knownPoints.map((point, index) => point && knownPoints[(index + 1) % axes.length] ? '<path class="radar-observation" data-observation="segment" d="M' + point.join(' ') + ' L' + knownPoints[(index + 1) % axes.length].join(' ') + '"/>' : '').join('');
    const axisMarkup = axes.map(([key, label], index) => {
      const end = polar(index, 140), labelPoint = polar(index, 164), point = knownPoints[index], unknown = !point;
      return '<g data-axis-key="' + safe(key) + '" data-axis-state="' + (unknown ? 'unknown' : 'proven') + '"><line class="radar-axis' + (unknown ? ' unknown' : '') + '" x1="180" y1="180" x2="' + end[0] + '" y2="' + end[1] + '"/>' + (point ? '<circle class="radar-known" cx="' + point[0] + '" cy="' + point[1] + '" r="5"/>' : '<text class="radar-unknown" x="' + end[0] + '" y="' + end[1] + '" text-anchor="middle">?</text>') + '<text x="' + labelPoint[0] + '" y="' + labelPoint[1] + '" text-anchor="middle">' + safe(label) + '</text></g>';
    }).join('');
    byId('strategy-radar').innerHTML = '<svg class="strategy-radar" viewBox="0 0 360 360" role="img" aria-label="六维证据雷达，未知轴显示问号和虚线">' + grid + segments + axisMarkup + '</svg>';
    byId('strategy-axis-status').innerHTML = axes.map(([key, label], index) => {
      const reason = value(axisAssessments[index].reason || '原因未提供');
      const summary = reason.length > 88 ? reason.slice(0, 84) + '…' : reason;
      return '<article class="strategy-score"><strong>' + safe(label) + '</strong><div class="score-value">' + (axisMetrics[index] ? safe(Math.round(axisMetrics[index].normalization.score * 100) + '%') : '?') + '</div><p class="strategy-score-reason">' + safe(summary) + '</p><details data-axis-reason><summary>查看完整原因</summary><div data-axis-reason-full>' + safe(reason) + '</div></details></article>';
    }).join('');
  }
  renderRadar();
  byId('strategy-metric-dimension').innerHTML = optionList(allMetrics.map(metric => metric.dimension), '全部维度');
  byId('strategy-metric-category').innerHTML = optionList(allMetrics.map(metric => metric.category), '全部类别');
  const display = item => item === null || item === undefined || item === '' ? 'UNKNOWN' : value(item);
  function renderMetrics() {
    const query = lower(byId('strategy-metric-search').value), dimension = byId('strategy-metric-dimension').value, category = byId('strategy-metric-category').value;
    const selected = allMetrics.filter(metric => (!query || lower(metric).includes(query)) && (!dimension || value(metric.dimension) === dimension) && (!category || value(metric.category) === category));
    setText('strategy-metric-count', selected.length + ' / ' + allMetrics.length + ' 项。UNKNOWN 值不转为 0；表中保留 denominator、window、exclusions 与来源。');
    byId('strategy-metric-rows').innerHTML = selected.map(metric => '<tr><td><strong>' + objectLink('metric:' + metric.id, metric.title || metric.id, true) + '</strong><div class="mono">' + safe(metric.id) + '</div><div class="small muted">' + safe(metric.normalization?.reason || metric.missing_reason || '无标准化说明') + '</div></td><td>' + chip(metric.category || 'UNKNOWN', metric.category === 'diagnostic' ? 'warn' : 'neutral') + '<div>' + safe(metric.dimension || 'UNKNOWN') + '</div></td><td>' + safe(display(metric.current)) + ' ' + safe(metric.unit || '') + '<div class="small muted">baseline ' + safe(display(metric.baseline)) + '</div></td><td>' + safe(metric.operator || '') + ' ' + safe(display(metric.target)) + '<div class="small muted">' + safe(display(metric.numerator)) + ' / ' + safe(display(metric.denominator)) + '</div></td><td>' + safe(metric.window || metric.observation_window || 'UNKNOWN') + '<div class="small muted">排除 ' + safe(list(metric.exclusions).join(' · ') || '未列出') + '</div></td><td><span class="mono">' + safe(sourceRefsText(metric.source_refs)) + '</span><div>' + chip(metric.verdict || metric.evidence_class || 'UNKNOWN', provenMetric(metric) ? 'good' : 'warn') + '</div><div class="small muted">' + safe(dt(metric.observed_at || observed)) + '</div></td></tr>').join('') || '<tr><td colspan="6" class="empty">当前筛选没有指标。</td></tr>';
  }
  [byId('strategy-metric-search'), byId('strategy-metric-dimension'), byId('strategy-metric-category')].forEach(node => bindFilter(node, renderMetrics)); renderMetrics();
  const obligations = allMetrics.filter(metric => !provenMetric(metric) || metric.current == null).map(metric => '<div class="strategy-obligation"><strong>' + safe(metric.title || metric.id) + '</strong><br>' + safe(metric.missing_reason || metric.normalization?.reason || '缺少直接、可标准化的数值证明') + '</div>').concat(gaps.map(gap => '<div class="strategy-obligation"><strong>' + safe(gap.title || gap.id) + '</strong><br>' + safe(gap.next_action || '补充明确证据') + '</div>'));
  byId('strategy-metric-obligations').innerHTML = obligations.join('') || empty('本次有界快照未列出义务；不代表愿景已完成。');
  const diagnostics = allMetrics.filter(isDiagnostic);
  byId('strategy-diagnostic-metrics').innerHTML = diagnostics.map(metric => '<div class="strategy-score"><strong>' + safe(metric.title || metric.id) + '</strong><div class="score-value">' + safe(display(metric.current)) + '</div><span class="small muted">' + safe(metric.verdict || metric.evidence_class) + ' · 仅诊断</span></div>').join('') || empty('没有已采集诊断指标。');

  if (!document.getElementById('strategy-loop-select')) {
    loops.innerHTML += '<div id="loops-dashboard-viz" class="viz-card"></div><div class="grid two gap" id="loops-detail-cards"></div><div class="strategy-boundary">source design ≠ actual telemetry。仅绘制 loops[].links 明确提供的 positive / negative / delay 边；未提供的连线不会推断补齐。</div><div class="card gap"><div class="strategy-toolbar"><label class="grow" for="strategy-loop-select">选择回路<select id="strategy-loop-select"></select></label><span id="strategy-loop-proof"></span></div><div class="strategy-grid strategy-two"><div><div id="strategy-loop-cld-viz" class="strategy-loop-cld-viz"></div><div id="strategy-loop-canvas" class="strategy-loop-canvas"></div><h3 class="gap">已知关系边</h3><div id="strategy-loop-edges" class="strategy-loop-edges"></div></div><div id="strategy-loop-detail" class="strategy-detail"></div></div><div class="note gap">合法动作只进入既有只读面板：定位任务、门、度量和知识后，由 OMO 单控制面承接正式审议与执行。</div><div class="strategy-legal-links gap"><a class="btn" href="#ledger">任务 / BET</a><a class="btn" href="#gov">准入门</a><a class="btn" href="#metrics">度量义务</a><a class="btn" href="#know">知识来源</a><a class="btn" href="#learning">候选审议</a></div></div>';
  }
  else if (typeof window.renderDynamicLoopsDashboard === 'function') {
    try { window.renderDynamicLoopsDashboard(); } catch (_) {}
  }
  if (typeof window.renderDynamicLoopsDashboard === 'function') {
    try { window.renderDynamicLoopsDashboard(); } catch (_) {}
  }
  const loopModels = list(strategy.model?.loops);
  byId('strategy-loop-select').innerHTML = loopModels.map(loop => '<option value="' + safe(loop.id) + '">' + safe((loop.declared_id || loop.id) + ' · ' + (loop.label || 'unnamed') + ' · ' + (loop.section || loop.source_key || 'source')) + '</option>').join('') || '<option value="">没有已采集回路</option>';
  function loopEndpoint(link, side) { return value(link?.[side] || link?.[side + '_id'] || '?'); }
  function loopValue(input) { return Array.isArray(input) ? input.map(item => item && typeof item === 'object' ? value(item.label || item.id || item) : value(item)).filter(Boolean).join(' · ') : value(input); }
  function loopType(input) { const raw = value(input); return /reinforc|^r$/i.test(raw) ? 'R · reinforcing' : /balanc|^b$/i.test(raw) ? 'B · balancing' : raw || 'UNKNOWN'; }
  function renderLoop() {
    const selected = loopModels.find(loop => value(loop.id) === byId('strategy-loop-select').value) || loopModels[0];
    if (!selected) { 
      if (byId('strategy-loop-cld-viz')) byId('strategy-loop-cld-viz').innerHTML = empty('回路图谱不可用');
      byId('strategy-loop-canvas').innerHTML = empty('回路模型不可用；不绘制占位闭环。'); 
      byId('strategy-loop-edges').innerHTML = empty('没有 supplied links。'); 
      setPairs(byId('strategy-loop-detail'), [['证明状态', 'UNAVAILABLE']]); 
      return; 
    }
    const parts = [['SENSOR', selected.sensor], ['CONTROLLER', selected.controller], ['ACTUATOR', selected.actuator], ['FEEDBACK', selected.feedback], ['DELAY', selected.delay], ['BRAKE / STOP', selected.brake]];
    byId('strategy-loop-canvas').innerHTML = parts.map(([label, content]) => '<article class="strategy-loop-part"><strong>' + safe(label) + '</strong>' + safe(loopValue(content) || 'UNKNOWN') + '</article>').join('');
    const known = list(selected.links).filter(link => /^(positive|negative|delay|\+|\-|\/\/)$/i.test(value(link.polarity || link.type || link.sign)));
    byId('strategy-loop-edges').innerHTML = known.map(link => '<div class="strategy-loop-edge"><span>' + safe(loopEndpoint(link, 'from')) + '</span><span class="strategy-loop-sign">— ' + safe(link.polarity || link.type || link.sign) + ' →</span><span>' + safe(loopEndpoint(link, 'to')) + '</span>' + (link.label ? ' <span class="small muted">(' + safe(link.label) + ')</span>' : '') + '</div>').join('') || empty('源模型没有提供 positive / negative / delay 边。');

    // Dynamic Causal Loop Diagram (CLD) SVG Rendering
    const cldViz = byId('strategy-loop-cld-viz');
    if (cldViz) {
      const isReinforcing = /reinforc|^r$/i.test(loopType(selected.type));
      const badgeColor = isReinforcing ? '#2563eb' : '#ea580c';
      const badgeBg = isReinforcing ? '#eff6ff' : '#fff7ed';
      const badgeLetter = isReinforcing ? 'R' : 'B';
      const badgeDesc = isReinforcing ? '增强回路 (Reinforcing · 正向滚雪球)' : '平衡回路 (Balancing · 负反馈收敛)';

      const nodeRoles = [
        { key: 'goal', role: 'GOAL 目标', icon: '🎯' },
        { key: 'sensor', role: 'SENSOR 传感', icon: '👁️' },
        { key: 'controller', role: 'CONTROLLER 控制', icon: '🧠' },
        { key: 'actuator', role: 'ACTUATOR 执行', icon: '⚡' },
        { key: 'feedback', role: 'FEEDBACK 反馈', icon: '🔄' }
      ];
      const angles = [-Math.PI/2, -Math.PI/10, Math.PI*3/10, Math.PI*7/10, Math.PI*11/10];
      const nodePos = {};
      nodeRoles.forEach((nr, idx) => {
        const rad = angles[idx];
        const nx = 245 + 140 * Math.cos(rad);
        const ny = 125 + 75 * Math.sin(rad);
        nodePos[nr.key] = { x: Math.round(nx), y: Math.round(ny), ...nr };
      });

      let linksMarkup = '';
      if (known.length > 0) {
        known.forEach((link, lIdx) => {
          const fromKey = String(link.from || '').toLowerCase();
          const toKey = String(link.to || '').toLowerCase();
          let p1 = null, p2 = null;
          for (const k of Object.keys(nodePos)) {
            if (fromKey.includes(k) || (k === 'goal' && fromKey.includes('mandate'))) p1 = nodePos[k];
            if (toKey.includes(k) || (k === 'feedback' && toKey.includes('observ'))) p2 = nodePos[k];
          }
          if (!p1) p1 = nodePos[nodeRoles[lIdx % nodeRoles.length].key];
          if (!p2) p2 = nodePos[nodeRoles[(lIdx + 1) % nodeRoles.length].key];

          const mx = (p1.x + p2.x) / 2;
          const my = (p1.y + p2.y) / 2;
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          const dist = Math.sqrt(dx*dx + dy*dy) || 1;
          const curv = (lIdx % 2 === 0 ? 28 : -26);
          const cx = Math.round(mx - (dy / dist) * curv);
          const cy = Math.round(my + (dx / dist) * curv);

          const pol = String(link.polarity || link.type || link.sign || '+').toLowerCase();
          const isNeg = pol.includes('-') || pol.includes('neg');
          const isDelay = pol.includes('delay') || pol.includes('//');
          const linkColor = isDelay ? '#9333ea' : isNeg ? '#ea580c' : '#0284c7';
          const linkDash = isDelay ? 'stroke-dasharray="3 3"' : '';
          const polSymbol = isDelay ? '//' : isNeg ? '−' : '+';
          const polBg = isDelay ? '#f3e8ff' : isNeg ? '#fef2f2' : '#e0f2fe';

          linksMarkup += `
            <g class="cld-link-group">
              <path d="M ${p1.x} ${p1.y} Q ${cx} ${cy} ${p2.x} ${p2.y}" fill="none" stroke="${linkColor}" stroke-width="2" ${linkDash} marker-end="url(#cld-arrow-${isNeg ? 'neg' : isDelay ? 'delay' : 'pos'})" opacity="0.88"/>
              <circle cx="${cx}" cy="${cy}" r="9" fill="${polBg}" stroke="${linkColor}" stroke-width="1.5"/>
              <text x="${cx}" y="${cy + 3.5}" font-size="11" font-weight="bold" fill="${linkColor}" text-anchor="middle">${polSymbol}</text>
              ${link.label ? `<text x="${cx}" y="${cy + 17}" font-size="9" font-weight="600" fill="#1e293b" paint-order="stroke" stroke="#ffffff" stroke-width="3px" stroke-linejoin="round" text-anchor="middle">${safe(link.label)}</text>` : ''}
            </g>
          `;
        });
      } else {
        for (let i = 0; i < 5; i++) {
          const p1 = nodePos[nodeRoles[i].key];
          const p2 = nodePos[nodeRoles[(i+1)%5].key];
          const cx = Math.round((p1.x + p2.x)/2 + (245 - (p1.x+p2.x)/2)*0.18);
          const cy = Math.round((p1.y + p2.y)/2 + (125 - (p1.y+p2.y)/2)*0.18);
          linksMarkup += `<path d="M ${p1.x} ${p1.y} Q ${cx} ${cy} ${p2.x} ${p2.y}" fill="none" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="3 2" marker-end="url(#cld-arrow-pos)" opacity="0.6"/>`;
        }
      }

      let nodesMarkup = '';
      nodeRoles.forEach(nr => {
        const p = nodePos[nr.key];
        const roleColor = nr.key === 'goal' ? '#6366f1' : nr.key === 'sensor' ? '#0284c7' : nr.key === 'controller' ? '#2563eb' : nr.key === 'actuator' ? '#16a34a' : '#0d9488';
        nodesMarkup += `
          <g class="cld-node-group" transform="translate(${p.x}, ${p.y})">
            <circle r="19" fill="#ffffff" stroke="${roleColor}" stroke-width="2" filter="url(#cld-glow)"/>
            <text y="5" font-size="13" text-anchor="middle">${nr.icon}</text>
            <rect x="-35" y="22" width="70" height="15" rx="3" fill="${roleColor}" opacity="0.95"/>
            <text x="0" y="33" font-size="9" font-weight="bold" fill="#ffffff" text-anchor="middle">${nr.role.split(' ')[0]}</text>
          </g>
        `;
      });

      cldViz.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
          <div>
            <strong style="font-size:13px;color:#1e293b">因果反馈网络拓扑图 (Causal Loop Diagram · CLD)</strong>
            <span class="small muted" style="margin-left:8px">动态方向: ${safe(badgeDesc)}</span>
          </div>
          <span class="chip ${isReinforcing ? 'good' : 'warn'}" style="font-size:11px">${isReinforcing ? '增强闭环 (R)' : '平衡闭环 (B)'}</span>
        </div>
        <div style="width:100%;overflow-x:auto;background:radial-gradient(circle at center, #f8fafc 0%, #edf2f7 100%);border-radius:8px;border:1px solid var(--line);margin-bottom:12px">
          <svg viewBox="0 0 490 250" style="width:100%;min-width:440px;height:auto;display:block">
            <defs>
              <marker id="cld-arrow-pos" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1.5 L 8 5 L 0 8.5 z" fill="#0284c7"/>
              </marker>
              <marker id="cld-arrow-neg" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1.5 L 8 5 L 0 8.5 z" fill="#ea580c"/>
              </marker>
              <marker id="cld-arrow-delay" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1.5 L 8 5 L 0 8.5 z" fill="#9333ea"/>
              </marker>
              <filter id="cld-glow" x="-30%" y="-30%" width="160%" height="160%">
                <feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#0f172a" flood-opacity="0.1"/>
              </filter>
            </defs>

            <!-- Center Dynamics Orbit Badge -->
            <g transform="translate(245, 125)">
              <circle r="34" fill="${badgeBg}" stroke="${badgeColor}" stroke-width="1.5" stroke-dasharray="4 2">
                <animateTransform attributeName="transform" type="rotate" from="0" to="${isReinforcing ? 360 : -360}" dur="24s" repeatCount="indefinite"/>
              </circle>
              <circle r="24" fill="#ffffff" stroke="${badgeColor}" stroke-width="2"/>
              <text y="7" font-size="19" font-weight="900" fill="${badgeColor}" text-anchor="middle">${badgeLetter}</text>
              <text y="46" font-size="9" font-weight="bold" fill="${badgeColor}" text-anchor="middle">${isReinforcing ? 'REINFORCING' : 'BALANCING'}</text>
            </g>

            <!-- Links -->
            ${linksMarkup}

            <!-- Nodes -->
            ${nodesMarkup}
          </svg>
        </div>
      `;
    }

    const duplicates = loopModels.filter(loop => value(loop.declared_id) && value(loop.declared_id) === value(selected.declared_id));
    setPairs(byId('strategy-loop-detail'), [['视图键', selected.id], ['原声明 ID', selected.declared_id], ['R/B 标记', loopType(selected.type)], ['来源 section key', value(selected.source_key) + ' §' + value(selected.section)], ['来源行', selected.line], ['证明状态', selected.proof_state || 'UNPROVEN'], ['变量', loopValue(selected.variables) || '未提供'], ['重复声明', duplicates.length > 1 ? duplicates.map(loop => value(loop.id)).join('\n') : '未发现同 declared_id']]);
    const isProven = /proven|live|verified/i.test(selected.proof_state || '');
    setText('strategy-loop-proof', (selected.proof_state || 'UNPROVEN') + (isProven ? ' · 活体遥测已接通' : ' · 设计声明，不是实际遥测'));
    byId('strategy-loop-proof').className = 'chip ' + (isProven ? 'good' : 'warn');
    byId('strategy-loop-detail').insertAdjacentHTML('beforeend', '<p>' + objectLink('loop_contract:' + selected.id, '查看统一对象与来源', true) + '</p>');
  }
  bindFilter(byId('strategy-loop-select'), renderLoop); renderLoop();

  const contradictions = list(strategy.model?.contradictions);
  const modelSources = strategy.model?.source_documents || {};
  const conflictCard = document.createElement('article');
  conflictCard.id = 'strategy-conflicts'; conflictCard.className = 'card gap';
  const declaredModelState = strategy.model?.state || strategy.model_state || '未单独声明';
  conflictCard.innerHTML = '<div class="row"><div><h2>源合同冲突</h2><p class="small muted">逐字保留双方条款，等待正确权威审议。</p></div>' + chip(contradictions.length + ' 项', contradictions.length ? 'warn' : 'neutral') + '</div><p class="note">模型状态 ' + safe(declaredModelState) + '；下列冲突在裁决前保持 DRIFT / UNPROVABLE。本页不接受、修订、覆盖或写回任何权威文档。</p>' + (contradictions.map(conflict => '<details class="strategy-conflict"><summary>' + safe(conflict.title || conflict.id) + ' · ' + safe(conflict.severity || 'severity unknown') + '</summary><div class="mono small">' + safe(conflict.id) + '</div><p class="small"><b>下一合法动作：</b>' + safe(conflict.next_action || '请求正确文档权威审议') + '</p>' + list(conflict.source_refs).map(ref => {
    const sourceDoc = modelSources[ref.source_key] || {};
    const path = sourceDoc.path || 'source_documents 未解析 ' + value(ref.source_key);
    return '<article class="strategy-conflict-ref" data-conflict-ref="' + safe(conflict.id) + ':' + safe(ref.source_key) + ':' + safe(ref.line) + '"><div class="row"><strong>' + safe(ref.source_key || 'source') + ' · ' + safe(ref.section || 'section unknown') + '</strong><span class="mono">line ' + safe(ref.line ?? '?') + '</span></div><blockquote>' + safe(ref.statement || '原条款文本未提供') + '</blockquote><p class="small muted"><span class="mono">' + safe(sourceDoc.document_id || '未登记 document_id') + '</span><br>' + safe(path) + '<br>SHA-256 <span class="mono">' + safe(sourceDoc.sha256 || '未提供') + '</span><br>' + safe(hashScopeText(sourceDoc)) + '</p>' + (sourceDoc.path ? '<a data-conflict-document="' + safe(sourceDoc.document_id || ref.source_key) + '" href="' + safe(fileLink(sourceDoc.path)) + '">打开登记文档 →</a>' : '') + '</article>';
  }).join('') + '</details>').join('') || empty('本次模型没有列出 source contract conflicts；不代表已完成跨文档一致性验证。'));
  loops.appendChild(conflictCard);

  learning.innerHTML += '<div class="strategy-boundary">只展示白名单元数据。原始 prompt、memory body、env、命令正文与原生日志未接入；目录登记、投影存在和运行生效是不同事实。</div><div class="strategy-tabs gap" role="tablist" aria-label="学习与报告"><button type="button" role="tab" data-learning-tab="issues" aria-selected="false">问题</button><button type="button" role="tab" data-learning-tab="retros" aria-selected="true">复盘</button><button type="button" role="tab" data-learning-tab="knowledge" aria-selected="false">知识与记忆</button><button type="button" role="tab" data-learning-tab="reports" aria-selected="false">报告与改进</button></div><div class="card gap"><div id="strategy-record-toolbar" class="strategy-toolbar"><label class="grow" for="strategy-record-search">搜索元数据<input id="strategy-record-search" type="search" placeholder="ID、标题、BET、来源…"></label><label for="strategy-record-basis">关联依据<select id="strategy-record-basis"></select></label></div><div id="strategy-learning-content"></div></div>';
  const records = strategy.records || {};
  const knowledgeModel = strategy.knowledge;
  let learningTab = 'retros';
  const recordPageSize = 25;
  let learningRecordPage = 0;
  const allRecordItems = [...list(records.issues), ...list(records.retros), ...list(records.knowledge)];
  byId('strategy-record-basis').innerHTML = optionList(allRecordItems.map(item => item.relation_basis), '全部关联依据');
  function recordCard(item) {
    return '<article class="strategy-record"><div class="row"><div><h3>' + objectLink(item.id, item.title || item.id) + '</h3><div class="mono">' + safe(item.id) + '</div></div>' + chip(item.status || item.kind || 'UNKNOWN', 'neutral') + '</div><div class="strategy-record-meta">' + chip(item.relation_basis || 'relation unknown', item.relation_basis === 'filename_inferred' ? 'warn' : 'neutral') + chip(item.kind || 'record', 'neutral') + '</div><p class="small">BET refs: ' + (list(item.bet_refs).map(ref => { const matches = traceNodes.filter(node => node.kind === 'bet' && node.facts?.raw_id === ref); return matches.length === 1 ? objectLink(matches[0].id, ref) : safe(ref); }).join(' · ') || '未显式关联') + '</p><p class="small muted">' + safe(sourcePath(item.source) + sourceLine(item.source)) + ' · ' + safe(dt(item.observed_at || observed)) + '<br>SHA-256 ' + safe(item.source?.sha256 || '未提供') + '<br>' + safe(hashScopeText(item.source)) + '</p><details><summary>白名单 facts</summary><pre class="mono">' + safe(factText(item.facts)) + '</pre></details></article>';
  }
  function filteredRecords(items) {
    const query = lower(byId('strategy-record-search').value), basis = byId('strategy-record-basis').value;
    return items.filter(item => (!query || lower([item.id, item.title, item.bet_refs, sourcePath(item.source), item.facts].join(' ')).includes(query)) && (!basis || value(item.relation_basis) === basis));
  }
  function knowledgeContextMarkup() {
    const memoryTypes = list(knowledgeModel?.memory_types);
    const routes = list(knowledgeModel?.intent_routes);
    const comparison = knowledgeModel?.inventory_comparison && typeof knowledgeModel.inventory_comparison === 'object' ? knowledgeModel.inventory_comparison : {};
    const taxonomy = memoryTypes.length
      ? '<div class="note">记忆类型来自本次 strategy.knowledge.memory_types 登记；它描述类型合同，不读取私人记忆正文，也不证明运行投影生效。</div><div class="strategy-memory-lanes gap">' + memoryTypes.map(item => '<div class="strategy-memory-lane"><strong class="mono">' + safe(item.id || 'type without id') + '</strong><br>' + safe(item.description || '未提供描述') + '</div>').join('') + '</div>'
      : '<div class="note">记忆类型 taxonomy UNKNOWN：本次 strategy.knowledge 未提供 memory_types。不会生成默认六类通道。</div>';
    const inventoryEntries = Object.entries(comparison).filter(([, item]) => item && typeof item === 'object');
    const inventory = inventoryEntries.length
      ? '<h3 class="gap">目录实测与投影声明</h3><div class="strategy-memory-lanes">' + inventoryEntries.map(([name, item]) => '<div class="strategy-memory-lane"><strong>' + safe(name) + '</strong><br>actual observed <b>' + safe(item.observed ?? 'UNKNOWN') + '</b> · declared <b>' + safe(item.declared ?? 'UNKNOWN') + '</b><br>' + chip(item.status || 'UNKNOWN', item.status === 'DRIFT' ? 'warn' : 'neutral') + '<br>' + safe(item.observed_basis || '观测依据未提供') + ' ↔ ' + safe(item.declared_basis || '声明依据未提供') + '</div>').join('') + '</div><p class="small muted">这里的 actual / declared 是 skills 与 workflows 目录条目数，不是私人记忆数量，也不是运行能力数。</p>'
      : '<p class="small muted gap">inventory comparison UNKNOWN：未取得目录实测与投影声明对照；不是私人记忆数量。</p>';
    const routeMarkup = routes.length
      ? '<h3 class="gap">意图路由声明 · ' + routes.length + ' 条</h3><div class="strategy-memory-lanes">' + routes.map(route => '<div class="strategy-memory-lane"><strong class="mono">' + safe(route.intent || 'intent unknown') + '</strong><br>primary ' + safe(list(route.primary).join(' · ') || '未声明') + '<br>secondary ' + safe(list(route.secondary).join(' · ') || '未声明') + '<br>adapter ' + safe(route.requires_adapter || '不要求') + '</div>').join('') + '</div><p class="small muted">路由是登记元数据；本页没有执行查询来证明 adapter 或后端在线。</p>'
      : '<p class="small muted">intent routes UNKNOWN：本次来源未提供路由登记。</p>';
    return taxonomy + inventory + routeMarkup;
  }
  function reportList() {
    const current = strategy.reports?.current || {};
    const visited = new Set();
    const flatten = (input, depth = 0) => {
      if (!input || typeof input !== 'object' || depth > 5 || visited.has(input)) return [];
      visited.add(input);
      if (Array.isArray(input)) return input.flatMap(item => flatten(item, depth + 1));
      if (input.id) return [input];
      return Object.values(input).flatMap(item => flatten(item, depth + 1));
    };
    const currentReports = [...flatten(current.daily), ...flatten(current.weekly), ...flatten(current.phases)];
    const archivedReports = flatten(strategy.reports?.archive);
    const output = [], seenIdentity = new Set(), usedKeys = new Set();
    function add(report, scope) {
      const id = value(report.id) || [report.kind, report.period].filter(Boolean).join(':') || 'report';
      const period = value(report.period);
      const identity = id + '\u0000' + period;
      if (seenIdentity.has(identity)) return;
      seenIdentity.add(identity);
      let key = id;
      if (usedKeys.has(key)) key = id + '::' + (period || output.length);
      usedKeys.add(key);
      output.push({ key, scope, report });
    }
    currentReports.forEach(report => add(report, 'current'));
    archivedReports.forEach(report => add(report, 'historical'));
    return output;
  }
  function reportItems(input) {
    const items = Array.isArray(input) ? input : input === undefined || input === null || input === '' ? [] : [input];
    return items.map(item => {
      if (!item || typeof item !== 'object') return value(item);
      if (item.metric_id || item.before !== undefined || item.after !== undefined) return [item.metric_id || item.title, item.title, display(item.before) + ' → ' + display(item.after), item.delta !== undefined && item.delta !== null ? 'Δ ' + value(item.delta) : '', item.unit, item.category].filter(Boolean).join(' · ');
      return value(item);
    }).join('\n') || '未列出';
  }
  function reportsMarkup() {
    const reports = reportList(), proposals = list(strategy.proposals);
    return '<div class="strategy-report-layout"><div><label class="small muted" for="strategy-report-select">报告周期 / 阶段</label><select id="strategy-report-select" style="width:100%">' + reports.map(item => '<option value="' + safe(item.key) + '">' + safe((item.scope === 'current' ? '[当前预览] ' : '[历史样本] ') + value(item.report.kind) + ' · ' + value(item.report.period) + ' · ' + value(item.report.title)) + '</option>').join('') + '</select><div class="strategy-toolbar"><button class="btn" type="button" id="strategy-report-json">下载 JSON</button><button class="btn" type="button" id="strategy-report-md">下载 Markdown</button></div><p class="small muted">当前预览来自本次 publish；历史样本来自 archive。两者都只含真实采样点，不回填缺天，也不决定阶段退出。</p></div><div><div id="strategy-report-detail" class="strategy-detail"></div><pre id="strategy-report-preview" class="strategy-report-preview"></pre></div></div><div class="row gap"><div><h2>改进候选</h2><p class="small muted">候选是审议输入，不是正式 BET。</p></div><button class="btn" type="button" id="strategy-candidate-export">导出 review package</button></div><div id="strategy-candidates" class="strategy-records">' + proposals.map(proposal => '<article class="strategy-candidate"><div class="row"><strong>' + objectLink('review:' + proposal.candidate_key, proposal.title || proposal.candidate_key, true) + '</strong>' + chip(proposal.status || 'review_candidate', 'warn') + '</div><div class="mono">' + safe(proposal.candidate_key) + '</div><p class="small">' + safe(proposal.reason) + '<br><b>最小合法动作：</b>' + safe(proposal.next_action) + '</p><p class="small muted">formal_bet_id: ' + safe(proposal.formal_bet_id === null ? 'null' : proposal.formal_bet_id || '未提供') + '<br>forbidden: ' + safe(list(proposal.forbidden).join(' · ') || '未提供') + '<br>审议边界：不写 Ledger / Memory，不派工。</p></article>').join('') + '</div><p class="note gap">审议包只下载本地文件；不写 Ledger、不写 Memory、不派工、不建立第二控制面。</p>';
  }
  function renderSelectedReport() {
    const reports = reportList(), selected = reports.find(item => item.key === byId('strategy-report-select')?.value) || reports[0];
    if (!selected) { if (byId('strategy-report-detail')) setPairs(byId('strategy-report-detail'), [['报告', 'UNAVAILABLE']]); setText('strategy-report-preview', '没有 parent-published report。'); return; }
    const report = selected.report;
    setPairs(byId('strategy-report-detail'), [['样本范围', selected.scope === 'current' ? '当前预览 · current publish preview' : '历史样本 · archive historical sample'], ['报告', report.title], ['类型 / 周期', value(report.kind) + ' · ' + value(report.period)], ['观测时间', report.observed_at], ['覆盖', report.coverage], ['摘要', reportItems(report.summary)], ['变化', reportItems(report.changes)], ['阻塞', reportItems(report.blockers)], ['缺失证据', reportItems(report.missing_evidence)], ['下一合法动作', reportItems(report.next_actions)], ['来源', sourceRefsText(report.source_refs)], ['限制', reportItems(strategy.reports?.history?.coverage?.limitations)]]);
    setText('strategy-report-preview', report.markdown || '报告未提供 Markdown 内容。');
    const filename = (value(report.id) + '-' + value(report.period)).replace(/[^-_.a-z0-9]/gi, '_');
    byId('strategy-report-json').onclick = () => download(filename + '.json', JSON.stringify(report, null, 2), 'application/json;charset=utf-8');
    byId('strategy-report-md').onclick = () => download(filename + '.md', value(report.markdown || ''), 'text/markdown;charset=utf-8');
  }
  function renderLearning() {
    const content = byId('strategy-learning-content');
    byId('strategy-record-toolbar').hidden = learningTab === 'reports';
    if (learningTab === 'reports') {
      content.innerHTML = reportsMarkup();
      bindFilter(byId('strategy-report-select'), renderSelectedReport); renderSelectedReport();
      byId('strategy-candidate-export').onclick = () => download('zhixing-strategic-review-candidates.json', JSON.stringify({ schema: strategy.schema || 'unknown', observed_at: observed || null, authority: 'review_only', writes: false, proposals: list(strategy.proposals) }, null, 2), 'application/json;charset=utf-8');
      return;
    }
    const sourceItems = learningTab === 'issues' ? list(records.issues) : learningTab === 'retros' ? list(records.retros) : list(records.knowledge);
    const items = filteredRecords(sourceItems);
    const pages = Math.max(1, Math.ceil(items.length / recordPageSize));
    learningRecordPage = Math.min(learningRecordPage, pages - 1);
    const visible = items.slice(learningRecordPage * recordPageSize, (learningRecordPage + 1) * recordPageSize);
    const first = items.length ? learningRecordPage * recordPageSize + 1 : 0;
    const last = items.length ? first + visible.length - 1 : 0;
    let prefix = '';
    if (learningTab === 'knowledge') prefix = knowledgeContextMarkup();
    content.innerHTML = prefix + '<p id="strategy-record-count" class="small muted gap">显示 ' + first + '–' + last + ' / ' + items.length + ' 条匹配；该标签来源共 ' + sourceItems.length + ' 条。explicit_field 与 filename_inferred 不混用。</p><div class="strategy-records">' + visible.map(recordCard).join('') + (!items.length ? empty('当前来源或筛选没有记录；不生成模拟知识。') : '') + '</div><div id="strategy-record-pager" class="strategy-pager"><button type="button" class="btn" data-record-page="first"' + (learningRecordPage === 0 ? ' disabled' : '') + '>首页</button><button type="button" class="btn" data-record-page="previous"' + (learningRecordPage === 0 ? ' disabled' : '') + '>上一页</button><span class="small muted">' + (learningRecordPage + 1) + ' / ' + pages + '</span><button type="button" class="btn" data-record-page="next"' + (learningRecordPage >= pages - 1 ? ' disabled' : '') + '>下一页</button><button type="button" class="btn" data-record-page="last"' + (learningRecordPage >= pages - 1 ? ' disabled' : '') + '>末页</button></div>';
  }
  byId('strategy-learning-content').onclick = event => {
    const button = event.target.closest('[data-record-page]'); if (!button || button.disabled) return;
    const pages = Math.max(1, Math.ceil(filteredRecords(learningTab === 'issues' ? list(records.issues) : learningTab === 'retros' ? list(records.retros) : list(records.knowledge)).length / recordPageSize));
    if (button.dataset.recordPage === 'first') learningRecordPage = 0;
    else if (button.dataset.recordPage === 'last') learningRecordPage = pages - 1;
    else learningRecordPage += button.dataset.recordPage === 'next' ? 1 : -1;
    renderLearning();
  };
  byId('learning').querySelector('.strategy-tabs').onclick = event => {
    const button = event.target.closest('[data-learning-tab]'); if (!button) return;
    learningTab = button.dataset.learningTab;
    learningRecordPage = 0;
    byId('learning').querySelectorAll('[data-learning-tab]').forEach(item => item.setAttribute('aria-selected', String(item === button)));
    renderLearning();
  };
  [byId('strategy-record-search'), byId('strategy-record-basis')].forEach(node => bindFilter(node, () => { learningRecordPage = 0; renderLearning(); })); renderLearning();

  window.ZhixingPanels = window.ZhixingPanels || {};
  window.ZhixingPanels.strategy = {
    save: () => ({ rootsCollapsed, selectedTraceId, learningTab, learningRecordPage, sourcePage, reportChoice: byId('strategy-report-select')?.value }),
    restore: state => {
      if (!state || typeof state !== 'object') return;
      rootsCollapsed = state.rootsCollapsed === true;
      if (Number.isInteger(state.sourcePage) && state.sourcePage >= 0) sourcePage = state.sourcePage;
      renderTrace(); renderSourceStates(); renderMacro(); renderMetrics(); renderLoop();
      if (typeof state.selectedTraceId === 'string') showTrace(state.selectedTraceId);
      if (['issues', 'retros', 'knowledge', 'reports'].includes(state.learningTab)) learningTab = state.learningTab;
      if (Number.isInteger(state.learningRecordPage) && state.learningRecordPage >= 0) learningRecordPage = state.learningRecordPage;
      learning.querySelectorAll('[data-learning-tab]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.learningTab === learningTab)));
      renderLearning();
      if (typeof state.reportChoice === 'string' && byId('strategy-report-select')) {
        byId('strategy-report-select').value = state.reportChoice; renderSelectedReport();
      }
    }
  };
  if (typeof go === 'function') go(location.hash.slice(1));
}());
