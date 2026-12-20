---
schema: md/v1
status: active
lifecycle: history
owner: governance-team
last-reviewed: 2026-09-25
type: ephemeral
created: 2026-09-03
---


# 次世代主权智能体全域常态化运营、业务真值流演进与全生命周期自进化治理规划

> **规划版本**：v3.0.0 (Master Strategic Architecture Plan)  
> **战略锚点**：2026-08-30 ~ 2026-09-30 (Y1Q3/Q4 战略决战期)  
> **北极星愿景**：「织星是Principal一个人的业务操作系统，唯一职责是把外部信号变成他愿意署名发出去的东西，并记住每次改了什么。」

---

## 1. 战略全景与八大维度矩阵

1. **长期运维 (Long-term Ops / SRE)**：
   - macOS 原生 launchd 守护群治理（omlxc.dma_daemon、resident.daemon、agora.gateway）；
   - 雷雳 5 DMA 硬件 1s 探活与 10GbE 自动容灾降级；
   - 75%（96GB）统一显存准入红线与 Paged KV 跨物理机自动溢出。
2. **运营闭环与业务价值 (Operations & North Star Pacemaker)**：
   - 接入致远 OA 待办与企业邮件，提供政务公文智能拟办初稿与政策依据（document-review）；
   - 捕获Principal真实署名修改，沉淀结构化 Diff，按交互节省时长计入个人价值证明链（North Star Meter v3.0）。
3. **治理规范与约束门禁 (Governance & Constraints)**：
   - 道法术器（DFSQ）槽位纯正度，唯一调度器槽 COMP-WS-omo（S）；
   - 领域策略代码化（E-POL-WJ-*, E-POL-TF-*），MOF 动态约束引擎实现 <0.2ms 拦截。
4. **防腐设计与多平面物理隔离 (Anti-Corruption & Isolation)**：
   - Documents（事实/知识）与 Workspace（代码/门禁）遵循 Three-Primitive 协同契约（ADR-0441）；
   - 台账租约锁（ADR-0446）、ADR 编号隔离（ADR-0447）、热点文件写锁（ADR-0449）全矩阵并发防护。
5. **控制中枢与路由网关 (Control & Routing)**：
   - BOS URI 三段式统一命名空间（bos://<domain>/<package>/<action>）；
   - Agora FastMCP 智能体网关 list_bos_tools() 自发现；
   - AetherForge 算力按复杂度分级分拣（Fast 8B / Balanced 14B / Deep 32B/70B）。
6. **感知体系与全景可观测 (Perception & Observability)**：
   - Cockpit HUD 终端控制台，实时展示雷雳 5 速率、延迟、显存与水塘容量；
   - 8 大探测器（M3 仪式）心跳矩阵常态化巡检。
7. **测试验证与混沌演练 (Testing & Verification)**：
   - 全矩阵自动化测试全绿（omlxc 1119 项、agora 1685 项通过）；
   - 模拟雷雳 5 物理拔插与显存超载断网混沌演练（Chaos Drill）；
   - 持续集成 28 项 CI 检查严格守门。
8. **模型自进化与防遗忘学习 (Self-Evolution & Anti-Forgetting)**：
   - 水塘抽样（Reservoir Sampling）维持 30% 历史回放 / 70% 真实新鲜署名 Diff 混合 Batch，阻断灾难性遗忘；
   - Mac mini M4 闲时在线 LoRA 蒸馏微调，生成首个专属于Principal文风的 adapter-xiamingxing-v1。

---

## 2. 承接 BET 台账条目

- **BET-Y1Q3-T10-105**: 主干真值流业务实战与Principal个人文风 LoRA 首期结晶 (Spine Value Flow & Persona LoRA Distillation v1)
- **BET-Y1Q3-T10-106**: 双机异构主权算力常态化守护与雷雳5 DMA 容灾演练 (Sovereign Mesh Daemon SRE & Thunderbolt 5 Chaos Drill)
