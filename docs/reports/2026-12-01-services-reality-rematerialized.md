---
schema: md/v1
status: active
lifecycle: history
owner: governance-team
last-reviewed: "2026-12-01"
type: recon-report
bet_ref: BET-Y2Q4-T10-378
---

# services↔launchd 全景对账 —— 12-01 重物化清单 (债 SERVICES-REALITY-PANORAMIC-RECON-E2E4E5 第一步)

> 债条铁律践行: 「立案后 reality 已移动……必须先重新物化清单, 不得沿用
> 本条计数直改」。本报告即重物化产物, 修复本体留后续满上下文 BET。

## 口径方法论 (先对齐尺, 再报数)

- 在装面: `launchctl list` **全量 label** (658 loaded, 非苹果 125) ——
  不得用窄 grep 词表过滤 (实测踩坑: omo/zhixing/cockpit/agora 词表漏掉
  com.l4.*/aetherforge 系, 16 条假 E5)。
- 声明面: services.yaml (多文档, doc1 services 列表) scheduler=launchd
  的 **78 条**。
- 治理域判据: 声明面 label 前缀集反推 (com.l4/omostation/omlxc/omlx/
  agora/cockpit/aetherforge/ecos/kos/omo/lmstudio/user 12 前缀)。
- E5 判据: 声明 enabled=true 且 label ∉ launchctl list 全量。

## 12-01 现势 (vs 11-26 立案计数)

| 类 | 立案 | 现势 | 移动说明 |
|----|------|------|----------|
| E2 在装未声明 | 4 | **4** (成员不同) | com.omostation.agora-sse / com.omostation.cockpit-dashboard / com.omostation.scene-signal-poller / com.user.qwythos-1m-auxiliary |
| E4 未分区 | 31 | **78/78** | **schema 层缺口实锤**: 分区维度字段 (hosts/host) 在 services.yaml schema 中不存在 —— decision_needed 核实答案, 修复= schema 设计 + 全量归属, 必须裁定 |
| E5 enabled 错位 | 余 5 | **3** | 见下逐条定性样例 |

## E5 三条定性样例 (launchctl print 实测)

1. **com.omostation.resident-daemon**: plist 带 `.disabled-wave5` 后缀
   —— 与 fullrefresh (2026-11-26 复活修复) 同形态。裁定面: 复活
   (owner 拍板先例) 或声明改 disabled。
2. **com.lmstudio.server**: plist 在、未 loaded —— 外部服务按需不跑
   形态。候选: 声明 enabled 改 false (镜像修)。
3. **com.user.lms-pin-qwythos**: 待查 (同 lms 系, 参考 lmstudio 定性)。

## 修复分档建议 (后续 BET 输入)

- **mechanical 镜像修候选**: E5 的 lmstudio/lms-pin (声明侧改
  enabled=false); E2 四条中若实测为「在跑且该治理」→ services.yaml
  补登记。
- **需裁定**: E4 schema 分区维度设计 (hosts? domain? 多机 fleet 语义);
  resident-daemon 复活 vs 声明改禁用; E2 各条「该不该管」。
- **不在治理面 (报告留档即出清)**: application.*/sparkle/GUI 杂音、
  com.local.* 个人工具域、com.lifeos.pulse (LifeOS 独立治理域)。

## 复现命令

```bash
launchctl list | awk 'NR>1 {print $3}' | sort > /tmp/launchd-all.txt
python3 - <<'PY'
import yaml
docs = list(yaml.safe_load_all(open('.omo/_truth/registry/services.yaml')))
svcs = docs[1]['services']
ld = [s for s in svcs if s.get('scheduler') == 'launchd']
installed = {l.strip() for l in open('/tmp/launchd-all.txt') if l.strip()}
labels = {s['label'] for s in ld if s.get('label')}
# 前缀集 = 声明面反推; E2/E5 差集按上文口径
PY
```
