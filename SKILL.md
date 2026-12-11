---
name: history-reader
description: 统一多 Agent 会话历史读取：OMP/Alma/Gemini CLI/Antigravity/agy/Claude/Codex/OpenCode/DSH。触发：查以前这些 Agent 的对话、跨机读取 transcript、按会话复盘，或用户要求读完隔壁或另一台设备的会话再继续原任务。归档瘦身不在本技能范围（见 README 边界）。
---

# History Reader（多 Agent 统一会话历史路由）

目标：作为唯一入口，按目标 Agent 路由到对应适配器，只读还原四个事实——**用户问了什么、调了哪些工具、工具输入/输出是什么、产出了什么（含未完成/阻塞项）**。

## §1 触发边界与路由决策表

- **触发**：读取、检索、对比或复盘任意已装 Agent 的历史对话/会话/transcript/子 agent 记录。
- **不触发**：会话归档压缩、普通代码搜索或摸清项目结构不在本技能范围；若目标是提炼跨会话用户规格，先用本技能提取原文，再交规格提炼流程。

按用户输入中的 Agent 名称、路径线索或存储形态，**只加载命中的适配器**（不要一次读全部适配器）：

| Agent | 识别线索（关键词 / 路径 / 文件特征） | 适配器（按需读取） | 权威数据源优先级 |
|---|---|---|---|
| **OMP**（Oh My Pi） | `omp`、`oh-my-pi`、`~/.omp/agent/sessions/`、`_HANDOFF.md`、`~/sessions/` | `references/adapters/omp.md` | 可用性排序 HANDOFF.md（仅索引/概览）> JSONL > tar.zst/gz > archive > backup；**事实冲突或取证时以 live JSONL / tar 全量流为权威** |
| **OpenCode** | `opencode`、`opencode.db`、`~/.local/share/opencode/`、`ses_*` | `references/adapters/opencode.md` | `opencode.db` 只读 SQL（v2 `session_v2`/`session_message` 优先，v1 兼容） |
| **Gemini CLI** | `gemini` 二进制、`~/.gemini/tmp/*/chats/`、`session-*.jsonl`、`projectHash` | `references/adapters/gemini-cli.md` | `tmp/*/chats/session-*.jsonl`（首行元数据 + 消息/patch 按 `id` 合并，`toolCalls[].id` 自带 result）→ 旧 `session-*.json` |
| **Antigravity**（GUI） | `antigravity`、`~/.gemini/antigravity/`、`conversation_summaries.db`、`transcript.jsonl` | `references/adapters/antigravity.md` | `conversation_summaries.db`（索引/FTS）→ `brain/<id>/.../transcript.jsonl` → `transcript_full.jsonl`（双根均查，GUI 根优先） |
| **agy**（Antigravity CLI） | `agy`、`~/.gemini/antigravity-cli/` | `references/adapters/antigravity.md` | 同上（双根均查，`antigravity-cli` 根优先；索引/FTS → `transcript.jsonl` → `transcript_full.jsonl`） |
| **裸称 `gemini`** | 只说 `gemini`，无二进制/`tmp/*/chats/`/`conversation_summaries.db` 等路径证据 | 先跑 §3 探测：`gemini-cli` 与 Antigravity 双路分别定位并标注来源，不默认归属、不合并两家记录 | 按命中证据分流；双路均无命中标 `unknown`，不凭 ~/.gemini 存在就断言是某一家 |
| **Alma** | `alma`、`chat_threads.db`、`~/.config/alma/`、`alma thread`、`tool-overflow` | `references/adapters/alma.md` | `alma` CLI > `chat_threads.db` 只读 SQL > `tool-overflow/` 与 `compaction-archive/` |
| **DSH**（DeepSeek Harness） | `dsh`、`DeepSeek Harness`、`~/.dsh/sessions/`、`session.v4.jsonl.zstd`（macOS v4 实测）/`session.jsonl`、`dsh-session-query` | `references/adapters/dsh.md` | `dsh-session-query` > `session.v4.jsonl.zstd`/`session.jsonl` > FTS DB > `session.export` |
| **Claude Code** | `claude`、`claude code`、`~/.claude/projects/`、`~/.claude/history.jsonl` | `references/adapters/claude.md` | `history.jsonl`（定位）→ `~/.claude/projects/<slug>/<uuid>.jsonl` + `subagents/` |
| **Codex** | `codex`、`~/.codex/sessions/`、`rollout-*.jsonl`、`~/.codex/history.jsonl` | `references/adapters/codex.md` | `history.jsonl` / `state_*.sqlite`（定位）→ `sessions/YYYY/MM/DD/rollout-*.jsonl` |
| **未指定 / 跨 Agent** | “查一下刚才的对话”“所有 Agent 里关于 X 的讨论” | 若装有全机检索通道（如 magpie-sessions MCP）可先用其定位候选（见下方融合通道），无则直接跑 §3 探测；再按命中 Agent 加载对应适配器 | 检索通道仅作候选定位；结论回各 Agent 权威存储复核后逐 Agent 标注来源 |

### 融合读取通道（唯一入口，勿另建历史技能）

本技能是全部历史**读取**的唯一入口，以下通道均已融合，禁止再建独立 `*-history` 技能：

| 通道 | 适用 | 权威性 |
|---|---|---|
| magpie-sessions MCP（`search_sessions` / `read_session`，可选） | 未指定 Agent 的全机关键词检索、拿候选会话 ID | **非权威**：命中只是 candidate，必须回下行适配器权威存储复核；无此通道时跳过此步 |
| OMP 内置 `session://` / `history://` | 已在 OMP 内查本项目/已登记会话 | OMP 会话以 `references/adapters/omp.md` 为准，内置视图作交叉核对 |
| 各 Agent 适配器（§1 路由表） | 已知目标 Agent 时的精确定位与取证 | **权威**：最终结论以此为准 |

- **明确不融合**：`session-archive` 类写入型瘦身/归档工具（会截断 thinking/工具输出）与本技能只读契约冲突，保持独立；本技能只引用其存在，不执行其命令。磁盘空间问题走归档工具，读历史走本技能。

## §2 编号执行工作流

1. **判定路由**：按 §1 确认目标 Agent；未指明或跨 Agent 时先执行 §3 探测，确定本机有数据的候选 Agent。完成条件：目标 Agent 清单明确（1 个或多个）。
2. **加载适配器**：只读取命中 Agent 的 `references/adapters/<agent>.md`；若涉及“违规/忽略纠正/乱改方向/反模式复盘”，追加读取 `references/common-anti-patterns.md`。完成条件：已掌握该 Agent 的权威存储路径、schema 与只读查询配方。
3. **只读定位**：先列元数据/索引（session/thread/conversation 列表或 FTS），按项目目录、时间窗或关键词缩小到具体 ID；无命中或标题不符时，依适配器检查全部实际会话根，并用文件名、session ID、`title`、`cwd` 核实。**搜索服务无命中不等于记录不存在**；多根副本冲突时核对完整尾部并标 `unknown`。完成条件：拿到确切 ID、时间范围与规模。
4. **最小切片取证**：仅读取目标 ID 的消息流、工具调用链（按协议 join key 对齐，不猜行号）、子 agent 记录与截断/归档原文；引用会话原文前先遮盖凭据形态（key/token/cookie 字面量，见 regex 常见形态），无法可靠识别时不原样回显可疑值，只标类型与位置为已隐藏；对未知字段或缺失结果标 `unknown`。完成条件：关键用户指令、工具链与产物均有原始路径/ID 支撑。
5. **按契约交付**：使用 §4 固定结构输出；跨 Agent 查询按 Agent 分节或时间线合并，并逐条标注 `[agent:id]`。完成条件：输出六节齐全且所有推测/缺失项已显式标注。

### 跨机取证与续做

通过已授权的跨机通道到目标主机执行相同只读查询。记录主机、Agent、会话 ID 和时间窗。同一会话在多台设备或归档中有副本时，以原始消息流去重。无法访问的主机单列。

用户明确要求继续时，从最后一条有效用户指令提取原始范围和验收条件。用当前 Git、运行时与已有交付物核对前任自报的完成项，然后继续缺口。回执附原会话 ID、复用产物和本轮验证结果。

## §3 跨 Agent 快速探测（未指定 Agent 时）

```python
from pathlib import Path
ROOTS = {
    "omp":             "~/.omp/agent/sessions",
    "opencode":        "~/.local/share/opencode/opencode.db",
    "gemini-cli":      "~/.gemini/tmp",
    "antigravity-gui": "~/.gemini/antigravity/conversation_summaries.db",
    "agy-cli":         "~/.gemini/antigravity-cli/conversation_summaries.db",
    "alma":            "~/Library/Application Support/alma/chat_threads.db",
    "dsh":             "~/.dsh/sessions",
    "claude":          "~/.claude/projects",
    "codex":           "~/.codex/sessions",
}
for name, p in ROOTS.items():
    ep = Path(p).expanduser()
    print(f"{name:12s} {'OK' if ep.exists() else 'MISS':4s}  {ep}")
```

完成条件：列出本机真实存在的历史存储源；若目标路径因沙箱不可访问，明确上报阻塞并请求只读权限，不凭记忆编造历史。

## §4 统一输出契约

```text
## Session 身份
- Agent / ID / 标题 / 项目目录（workspace/cwd）/ 时间范围（注明 UTC 或本地）/ 模型 / 父会话（如有） / 数据源路径

## 时间线
- <时间或 seq> <事件摘要>

## 用户决策/硬约束
- <内容>（来源：<agent>:<session_id> <message_id/step/seq>）

## 工具调用链
- <tool>: <输入摘要> → [OK/ERR/UNKNOWN] <输出摘要>（<call_id/step/seq>）

## 已完成产物
- <文件路径 / diff / artifact / 快照 ID>

## 未完成/阻塞项
- <描述；缺失证据标 unknown；无法访问标 BLOCKED>
```

## §5 全局 DO/DON'T 与扩展规范

| DO | DON'T |
|---|---|
| 严格**只读**：SQLite 一律 `file:<path>?mode=ro` + `uri=True`，JSONL 逐行容错读取 | 写/删/重命名/移动/清理任何历史会话文件或 DB，修改 PRAGMA、执行 `VACUUM` 或把 WAL 库拷贝走单文件读取 |
| 先用索引/元数据缩小到单个 ID，再按需读切片与溢出原文（如 `transcript_full.jsonl`、`tool-overflow/`） | 无过滤全表扫描、整库/整文件倾倒，或把截断内联/FTS 索引当权威全文 |
| 缺失工具结果、损坏 JSONL 行、未知记录类型一律标 `unknown`，回原文复核再下结论 | 因单行解析失败中断、脑补缺失输出、或仅凭关键词命中下定论 |
| 跳过凭据/密钥/Cookie（如 `auth.json`、`secrets`、`Cookies`、`mcp_oauth_tokens`） | 读取或回显任何敏感凭据与 token |
| 接入新 Agent 时：新增 `references/adapters/<agent>.md`，并在本文件 §1 路由表和 §3 探测表中各加一行 | 为每个新 Agent 另建独立顶层 `*-history-reader` skill |
