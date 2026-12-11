# Alma 历史适配器

## 1. 存储结构

```text
~/Library/Application Support/alma/chat_threads.db    # 唯一权威库（SQLite WAL；-wal/-shm 须同在）
  chat_threads     # id / title / model / metadata(JSON) / workspace_id / parent_thread_id / created_at / updated_at
  chat_messages    # id / thread_id / parent_id / depth / slot_id / message(JSON) / timestamp / metadata(JSON)
  workspaces       # id / path / name（项目工作目录）
  thread_briefs    # thread_id / brief(JSON{topic,goal,objects…}) / user_turns
  messages_fts     # FTS5(message_id, thread_id, content)：仅用户/助手文本，不含工具 I/O，非权威
  tool_group_summaries / reference_links / memories / turn_contexts
  agent_missions / agent_runs / agent_handoffs        # harness 任务链（非普通对话）
  activity_sessions / activity_events / activity_summaries   # 电脑使用记录（epoch ms，非对话）
  secrets / mcp_oauth_tokens / Cookies*               # 凭据区，严禁读取

~/.config/alma/
  tool-overflow/<Tool>-<kind>-<hash>.log              # 超长工具输出全文（DB 内联只留截断指针）
  compaction-archive/<thread_id>/<NNNN>-<ISO>.md      # 压缩前原文归档（逐条 ROLE · id）

<workspace.path>/.alma-snapshots/
  snapshots/<snapshotId>.json                         # 每轮文件快照（stats: added/modified/deleted）
  index.json / history.json / config.json
```

官方 CLI（`~/.local/bin/alma`，要求 `/Applications/Alma.app` 运行中，可用 `alma status` 验证）：

| 命令 | 用途 |
|---|---|
| `alma threads [limit\|--all] [--project <id>] [--json]` | 列出可见线程元数据 |
| `alma thread search <q> [--project <id>] [--hits 0-5] [--json]` | 源发现：元数据 + 短摘录（**非全文检索**） |
| `alma thread messages <id> [limit] [--full] [--offset n] [--json]` | 读消息页（默认 80 字符预览，`--full` 出完整 parts） |
| `alma project list` / `alma project show <id>` | 列出 workspace 与真实路径 |

## 2. 数据源优先级与核心模型

优先级：**`alma` CLI > 只读 SQL（`mode=ro`） > 落盘归档（`tool-overflow/`、`compaction-archive/`、`.alma-snapshots/`）**

- **消息是树**：`parent_id` + `slot_id` 因编辑/重生成产生旁支；`chat_threads.metadata.activePath` 才是当前可见分支。
- **子 agent 例外**：子会话行与父消息同 `thread_id`，但 **`parent_id = NULL`、`depth = 0`**，唯一父子链是 `metadata.subagentTaskId` + `metadata.subagentParentMessageId`（`tool-Task` 的 `output` 常只是 `{taskId,status}` 或 `null`，真正结论在 `subagent-*` 行末段 `text` 或 `tool-TaskOutput`）。
- **`message.parts[]` 结构**：
  - `text`（`text`）、`reasoning`（`text`/`reasoning`）、`step-start`（分段边界）
  - `tool-<Name>`（如 `tool-Bash`、`tool-Read`、`tool-Edit`、`tool-Task`）：含 `toolCallId`、`state`（`output-available` 表示完成）、`input`、`output`（`Bash` 含 `stdout`/`stderr`/`exitCode`/`timedOut`/`stdoutComplete`；其余多为字符串）。
- **时间口径**：`timestamp` 为 ISO-8601 UTC；真实对话范围取 `chat_threads.metadata.chronology`（`updated_at` 会被后台任务推后）；用户本地时区见 `chat_messages.metadata.sentAtTimeZone`。

## 3. 最小查询配方

```bash
DB="$HOME/Library/Application Support/alma/chat_threads.db"

# 1) 线程发现（CLI 优先；未运行 App 时走只读 SQL）
alma threads --json
sqlite3 "file:$DB?mode=ro" "
SELECT t.id, t.title, w.path,
       json_extract(t.metadata,'$.chronology.firstUserMessageAt') AS first,
       json_extract(t.metadata,'$.chronology.lastUserMessageAt')  AS last
FROM chat_threads t LEFT JOIN workspaces w ON w.id=t.workspace_id
ORDER BY first DESC LIMIT 20;"

# 2) FTS 定位（命中后必须回 chat_messages 取原文）
sqlite3 "file:$DB?mode=ro" "SELECT thread_id, message_id FROM messages_fts WHERE messages_fts MATCH '关键词' LIMIT 20;"
```

```python
# 3) 按 thread_id 还原 brief、parts 顺序、工具链与子 agent
import json, sqlite3
from pathlib import Path

db = Path("~/Library/Application Support/alma/chat_threads.db").expanduser()
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
c.row_factory = sqlite3.Row
T = "<thread_id>"

hdr = c.execute(
    "SELECT t.title, t.model, w.path, b.brief, t.metadata "
    "FROM chat_threads t LEFT JOIN workspaces w ON w.id=t.workspace_id "
    "LEFT JOIN thread_briefs b ON b.thread_id=t.id WHERE t.id=?",
    (T,),
).fetchone()
print(dict(hdr) if hdr else "NOT FOUND")

for row in c.execute(
    "SELECT id, timestamp, message, metadata FROM chat_messages "
    "WHERE thread_id=? ORDER BY timestamp, rowid",
    (T,),
):
    try:
        m = json.loads(row["message"]); meta = json.loads(row["metadata"] or "{}")
    except Exception:
        print(f"{row['timestamp']} UNKNOWN: malformed message/metadata JSON"); continue
    sub = f" [subagent->{meta.get('subagentParentMessageId')}]" if meta.get("subagentTaskId") else ""
    for p in m.get("parts") or []:
        pt = p.get("type", "")
        if pt == "text":
            print(f"{row['timestamp']} {m.get('role')}{sub}: {p.get('text','')[:260]}")
        elif pt.startswith("tool-"):
            out = p.get("output")
            ec = out.get("exitCode") if isinstance(out, dict) else None
            err = ec not in (None, 0) or (isinstance(out, dict) and out.get("timedOut"))
            status = "ERR" if err else ("OK" if ec == 0 and p.get("state") == "output-available" else "UNKNOWN")
            print(f"{row['timestamp']} TOOL {pt[5:]} [{status}] ({p.get('toolCallId')}) IN={json.dumps(p.get('input'), ensure_ascii=False)[:180]}")
c.close()
```

```bash
# 4) 补读截断与压缩原文
# 内联含 `[alma compacted ... Full output saved to $HOME/.config/alma/tool-overflow/...log]` 时：
sed -n '1,120p' "$HOME/.config/alma/tool-overflow/<Tool>-<kind>-<hash>.log"

# metadata.isCompacted 为真时回原文归档：
ls "$HOME/.config/alma/compaction-archive/<thread_id>/"
```

## 4. Alma 专属红线

- 严禁执行 `alma thread delete/rename/compact`、`alma project assign` 等写命令；SQL 一律 `mode=ro`，不要把 DB 单文件拷贝走再读（会丢 WAL 最新数据）。
- 严禁读取 `secrets`、`mcp_oauth_tokens`、`Cookies*`、`~/.config/alma/mcp.json`。
- 禁止用 `depth` 判断子 agent 层级；禁止把 `[alma compacted …]` 内联片段或压缩摘要当作全量原文；禁止无 `thread_id` 全表扫描 `chat_messages`。
