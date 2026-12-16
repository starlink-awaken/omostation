---
type: ssot
owner: governance-team
last_updated: 2026-12-16
last-reviewed: 2026-12-16
---

# Release Process

## 版本

- 版本号在 `pyproject.toml`（Python）或 `package.json`（JS）中维护。
- 遵循语义化版本（SemVer）。

## 发布步骤

1. **准备**
   - `main` 全绿（本地测试 + CI）。
   - 更新 [CHANGELOG.md](CHANGELOG.md)（新增版本条目）。
2. **打 tag**
   - `git tag -a vX.Y.Z -m "release: vX.Y.Z"`
   - `git push origin vX.Y.Z`
3. **产出**
   - 构建分发物（如适用），附校验和。
   - 在 GitHub Releases 撰写说明，引用 CHANGELOG 条目。
4. **发布后**
   - 公告（如适用）；更新文档中的版本引用。

## 兼容性与弃用

- 弃用需提前一个 minor 版本给出警告与迁移路径。
- 破坏性变更进入 major 版本，并在 CHANGELOG 标注。
