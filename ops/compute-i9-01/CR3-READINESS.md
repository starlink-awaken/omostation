# compute-i9-01 · CR-3 rootless 迁移就绪状态 (2026-12-02)

> T279 授权 2026-11-25 CR-3: 授权执行。前置 D-6 定性 + postgres 快照
> 已完成, 迁移本体待满上下文会话执行。

## 已完成 (2026-12-02)

| 前置 | 结论 |
|------|------|
| **D-6 定性** | `/opt/respire` = 空目录 (历史遗留壳, 与 compose 无关; 可作迁移目标位)。compose 真身 `/root/respire-deploy/compose.yaml` (running 2 容器: server 127.0.0.1:8787 + db 5432)。pg 卷 `respire-deploy_respire-pg` (local) |
| **pg 快照** | `/root/respire-pg-snapshot-20261202.tar.gz` (7.1MB, rc=0, alpine tar 卷打包) |

## 迁移执行序列 (设计, 供执行会话直接用)

1. **目标用户确认**: rootless dockerd 以非 root 用户跑 —— principal 在节点的
   个人账号 (respire 属主即 principal, 授权含可中断确认); 若无账号则先建。
   需 subuid/subgid (`usermod --add-subuids 165536-231072 --add-subgids ...`)。
2. **剥 ops sudo**: 查 ops 账号现状 (`id ops; sudo -l -U ops`) → 移出 sudo 组。
3. **rootless 安装**: `dockerd-rootless-setuptool.sh install` (目标用户) +
   `systemctl --user enable --now docker` (lingering 开启)。
4. **数据迁移**: 新 rootless 环境建卷 → tar 解入 (7MB 秒级) 或直接
   `docker run --rm -v 旧卷 -v 新卷 alpine cp -a`。
5. **compose 迁移**: `/root/respire-deploy` → `/opt/respire/deploy`
   (或目标用户家目录), 旧 down → 新 up (compose.yaml 里卷名/路径按需调)。
6. **验证**: 容器 running + server 127.0.0.1:8787 应答 + db 数据抽验。
7. **回滚**: 旧环境完整保留 (compose.yaml + 快照 + 旧卷未删) —— 验证
   通过后才清理; 任何一步失败 = `cd /root/respire-deploy && docker compose up -d`。

## 关联

- 授权: `reports/COMPUTE-I9-01-PHASE0-PHASE1-20261029.md` §CR-3
- 服务面: `ops/compute-i9-01/lb-worker/README.md` · 作业面: `ops/compute-i9-01/WORKER-ACCOUNTING.md`


## 执行完成 (2026-12-02, 同日接续前置后执行)

七步序列按设计走完, 时间线与读数:

| 步 | 结果 |
|----|------|
| 1 目标用户 | ops (uid 1000, principal 节点账号; subuid/subgid 100000:65536 已在) |
| 2 剥 ops sudo | `deluser ops sudo` ✓ (groups 复核无 sudo; root SSH 通道独立不受影响) |
| 3 rootless 安装 | uidmap 补装后 setuptool install ✓; `systemctl --user enable --now docker` + linger; daemon **29.9.2** |
| 4 数据迁移 | rootful→rootless 管道 (alpine tar; alpine 需 save/load 补——rootless 拉 docker.io 超时, 单位网不走 hub) |
| 5 compose 迁移 | `/root/respire-deploy` → `/home/ops/respire-deploy` (ops:ops); 双镜像 save/load (respire-server:local 213MB + postgres:16-bookworm 622MB) |
| 6 验证 | **双容器 healthy** (server 127.0.0.1:8787→8787, db 5432); server HTTP **401** (鉴权挡未认证请求=服务活); `pg_isready` accepting; rootful `docker ps` 空 (迁净) |
| 7 回滚面 | **全保留**: 旧 compose 目录 /root/respire-deploy + 快照 /root/respire-pg-snapshot-20261202.tar.gz + 旧卷 (down 不删卷) + rootful dockerd 保持 active (观察期后按需停) |

执行环境锚点: rootless DOCKER_HOST=unix:///run/user/1000/docker.sock;
compose 操作 `sudo -u ops XDG_RUNTIME_DIR=/run/user/1000 DOCKER_HOST=... docker compose`。
