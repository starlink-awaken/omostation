# compute-i9-01 卷快照回执

## respire-pg (2026-12-04, CR-3 前置第二步)

- 源: `/var/lib/docker/volumes/respire-deploy_respire-pg/_data` (47M, 冷卷 —— 栈未运行)
- 快照: `respire-pg-snapshot-20261204.tar.gz` (7,082,141 B)
- sha256 前缀: `b30c680fcd6e8122` (双侧一致)
- 双留档: 节点 `/root/respire-pg-snapshot-20261204.tar.gz` + 本机
  `~/.local/state/omostation-backups/respire-pg-snapshot-20261204.tar.gz`
- 依据: T279 授权记录 2026-11-25 CR-3 前置链 (D-6 定性 → 卷快照 → 剥 ops sudo → rootless 迁移)

## D-6 定性结论 (2026-12-04 只读)

- `/opt/respire` 空目录 (Nov 5 建); compose 栈实位于 `/root/respire-build/…/compose.yaml`
  与 `/root/respire-deploy/compose.yaml`; **docker ps -a 零容器** (栈未运行)
- ops 账号 (uid 1000) 无 sudoers.d 条目 —— 「剥 ops sudo」待查主 sudoers 后定
- D-5 (39.105.203.11:8443 出站): 无活跃连接 / app.py 与 unit 无引用 / journal 无命中 —— 静默
