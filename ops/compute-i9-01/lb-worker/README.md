# compute-i9-01 · lb-worker (CR-1a 入仓镜像)

> T279 授权记录 2026-11-25 CR-1(a): 取回 app.py 入仓登记为服务面,
> Phase 2 按 TaskEnvelope/Claim/Lease 契约改造。

## Phase 2 第一增量 (2026-12-04): TaskObject v1.0 admission

- `POST /tasks` 收中立信封 (校验口径对齐 `projects/runtime/src/runtime/taskobject_adapter.py`:
  id/intent 必填 + target.service/tool 必填 + intent ∈ {run,query,control,custom}),
  转换后落回 `/jobs` 同一守卫/白名单/幂等/并发链 —— **admission 不放宽任何闸**。
- 映射: 信封 id → 幂等锚 (`taskobject:<id>`); target.tool → cmd (走 ALLOWED_COMMANDS);
  params.args → args; ttl → timeout (≤3600); 元数据入 `_taskobject` 溯源字段。
- 签名对**原始信封字节**验 (转换在解析后、guard 前) —— 信封格式与鉴权解耦。
- `/health` 加 `taskobject_admission: true` (附加字段, 不改 lb-task/0.1 契约)。
- **节点实测 (2026-12-04)**: 坏 intent→400 / 无 token→401 / 带 token 无租约→409
  (三道闸全工作); 修复两处转换缺陷后全链打通: 信封顶层租约三字段
  (epoch/lease_id/lease_expires_at) **透传** + data_class 安全默认 `public`
  → 带租约信封 `python3` 真执行 **202 Accepted → succeeded → stdout 回读** ✓;
  同 idempotency 重投 → **200 原结果幂等回放** (不重放副作用) ✓;
  白名单外 tool → 400 cmd not allowed (闸不放宽) ✓。
- 回滚: 节点 `/opt/lb-worker/app.py.bak-20261204-preTaskObject`。

## 文件

| 文件 | 说明 |
|------|------|
| `app.py` | 2026-12-02 从 `/opt/lb-worker/app.py` 原样取回 (981 行, lb-task/0.1 协议) |
| `lb-worker.service` | systemd unit **含 CR-2 收紧后的形态**: `Environment=LB_WORKER_HOST=100.99.19.109` (tailscale0 专属) |

## 运行态 (2026-12-02 实测)

- 服务: `systemctl status lb-worker` active, root 运行 (rootless 迁移 = CR-3, 授权在手待执行)
- 监听: `100.99.19.109:8080` (CR-2 前为 `*:8080` 全接口; 备份 `/root/lb-worker.service.bak-20261202`)
- health: `curl http://100.99.19.109:8080/health` → ok=true, guards 全景 (auth/lease/concurrency=true)
- 资源守卫: cgroups 28 核/26G (unit 内置)

## 部署/回滚

```bash
# 部署 (节点上 unit 与本镜像同步时): scp 本目录 → /opt/lb-worker/, cp unit → /etc/systemd/system/
# CR-2 回滚: cp /root/lb-worker.service.bak-20261202 /etc/systemd/system/lb-worker.service && systemctl daemon-reload && systemctl restart lb-worker
```

## 登记面关联

- 节点: `.omo/_truth/registry/compute/nodes.yaml::compute-i9-01` (CR-4)
- worker: `.omo/_truth/registry/workers.yaml` (ln)
- 协议: lb-task/0.1 · Phase 2 契约改造指针: `docs/superpowers/specs/2026-10-29-compute-i9-01-integration.md` §Phase 2
