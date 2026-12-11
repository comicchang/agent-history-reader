<p align="center"><img src="docs/assets/agent-history-reader-banner.svg" width="100%" alt="Agent History Reader" /></p>

# Agent History Reader

统一多 Agent 会话历史读取技能：一个入口，按目标 Agent 路由到对应适配器，**严格只读**地还原「用户问了什么、调了哪些工具、输入/输出是什么、产出了什么（含未完成/阻塞项）」。

支持：OMP · OpenCode · Antigravity (GUI) · agy (Antigravity CLI) · Alma · DSH（作者机器实测）；Gemini CLI · Claude Code · Codex（依公开存储协议编写，作者机器未实测，首次读取先抽检字段）

![Architecture overview](docs/assets/architecture-overview.svg)

![Engineering profile](docs/assets/engineering-profile.svg)

## 安装

把本目录（技能根）放入你的 Agent 技能目录，例如：

```bash
cp -R agent-history-reader ~/.agents/skills/history-reader
# 或 ~/.omp/skills/、~/.claude/skills/、~/.codex/skills/、~/.dsh/skills/
```

然后在对话中触发（如「查一下以前 OMP 的对话」「读完隔壁 agy 会话再继续」）。技能按 `SKILL.md` 路由表只加载命中的适配器。

## 快速开始（3 分钟）

1. 探测本机有哪些历史存储：运行 `SKILL.md` §3 的探针片段。
2. 按命中 Agent 读 `references/adapters/<agent>.md` 的只读配方（SQLite 一律 `?mode=ro`）。
3. 按 `SKILL.md` §4 固定结构输出，并标注 `[agent:id]` 来源。

验证仓库自检：

```bash
python3 scripts/check.py
```

## 结构

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 路由决策表、编号工作流、探测探针、输出契约 |
| `references/adapters/*.md` | 各 Agent 的权威存储路径、schema 与只读查询配方 |
| `references/common-anti-patterns.md` | 复盘时的错配/截断反模式清单与协议 join key |

## 边界

- 本技能**只读**：不写、不删、不归档任何会话文件。磁盘瘦身/归档属于另一类写入型工具，刻意不融合（会截断 thinking/工具输出，与只读契约冲突）。
- 索引/FTS 命中（包括 magpie-sessions 类检索通道）只作候选定位，结论必须回到 adapters 的权威存储复核。
- 裸称「gemini」须先探测消歧：`~/.gemini/` 下并存 Gemini CLI 与 Antigravity 两家，不默认归属。

## License

Apache License 2.0，见 [`LICENSE`](LICENSE) 与 [`NOTICE`](NOTICE)。

---

*No session was written in the making of this skill.*
