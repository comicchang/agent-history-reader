# OpenCode 历史适配器（v2 主路径 + v1 兼容）

## 1. 存储结构

```text
~/.local/share/opencode/
  opencode.db              # 唯一权威 SQLite（WAL，同名 -wal/-shm 须同目录可读）
  session_diff/<id>.json   # （仅 v1 遗留库存在）单会话文件 diff 汇总
  auth.json                # 凭据文件，严禁读取
```

- 时间戳统一为 **epoch 毫秒整数**（`datetime(ts/1000, 'unixepoch')` 为 UTC；如需本地时间加 `'localtime'`，输出必须注明）。
- OpenCode v2 与 v1 表结构不同，**查询前必须先探 `sqlite_master` 判定版本**，不得假设表名。

## 2. 版本判定与 Schema 对照

```python
import sqlite3
from pathlib import Path

db = Path("~/.local/share/opencode/opencode.db").expanduser()
conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
schema_ver = "v2" if "session_v2" in tables else ("v1" if "session" in tables else "unknown")
print("OpenCode schema:", schema_ver)
```

### v2 Schema（当前 OpenCode 2.x 实测真源）

| 表 | 用途 | 关键列 |
|---|---|---|
| `session_v2` | 会话元数据 | `id`, `project_id`, `workspace_id`, `parent_id`, `fork_session_id`, `directory`, `title`, `agent`, `model`, `summary_files`, `summary_diffs`, `cost`, `tokens_*`, `time_created`, `time_updated` |
| `session_message` | 消息与切换流 | `id`, `session_id`, `type`, `seq`, `time_created`, `time_updated`, `data`（JSON） |
| `session_part` | 扩展分片（大输出/部分版本写入；可为 0 行） | `message_id`, `session_id`, `ordinal`, `type`, `call_id`, `time_created`, `data` |
| `event` | 低层版本化事件流（仅需底层排障时用） | `id`, `aggregate_id`, `seq`, `created`, `type`, `data` |
| `project` / `workspace` / `worktree` | 项目与工作树映射 | `id`, `worktree`, `directory`, `name`, `vcs` |

- **`session_message.type` 取值**：
  - `user`：`data` JSON 含 `{"text": "...", "files": [...], "time": {"created": ...}}`。
  - `assistant`：`data` JSON 含 `agent`, `model: {id, providerID, variant}`, `time`, `content: [...]`。
    - `content[]` 块类型：`text`（`text`）、`reasoning`（`text`, `time`）、`tool`（`id`, `name`, `executed`, `state: {status, input, content}` — 调用与结果内联在同一块，无需二次 join）。
  - `agent-switched` / `model-switched` / `idle`（`outcome`: `succeeded`/…）：切换与回合结束标记；`system` / `synthetic`：合成系统消息；`compaction`：上下文压缩边界（复盘时视为时间线分界）。未知 `type` 标 `unknown`。
- **子 agent 链**：沿 `session_v2.parent_id` 递归展开。

### v1 Legacy Schema（兼容旧库）

| 表 | 用途 | 关键列 |
|---|---|---|
| `session` | 元数据 | `id`, `project_id`, `parent_id`, `directory`, `title`, `model`, `time_created`, `time_updated` |
| `message` | 消息信封 | `id`, `session_id`, `data`（`$.role`, `$.finish`）, `time_created` |
| `part` | 文本/工具/思考/补丁 | `message_id`, `session_id`, `data`（`$.type`, `$.text`, `$.tool`, `$.state`） |
| `session_message` | agent/model 切换 | `session_id`, `type`, `data`, `seq` |
| `todo` | 任务清单 | `session_id`, `position`, `content`, `status`, `priority` |

## 3. 最小查询配方（v2 首选）

```python
import datetime, json, sqlite3
from pathlib import Path

db = Path("~/.local/share/opencode/opencode.db").expanduser()
conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

def fmt(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ") if ms else "unknown"

# 1) 定位最近会话（必填 directory 过滤，如 '%/src/foo%'；禁止用 "%" 全量列出他人会话）
DIR_LIKE = "%/src/foo%"
for r in conn.execute(
    "SELECT id, parent_id, directory, title, agent, time_updated "
    "FROM session_v2 WHERE directory LIKE ? ORDER BY time_updated DESC LIMIT 20",
    (DIR_LIKE,),
):
    print(f"{r['id']} | {fmt(r['time_updated'])} | parent={r['parent_id']} | {r['directory']} | {r['title']}")

# 2) 按 session_id 还原完整消息与工具链
SID = "ses_xxx"
for m in conn.execute(
    "SELECT id, type, seq, time_created, data FROM session_message "
    "WHERE session_id = ? ORDER BY seq, time_created",
    (SID,),
):
    try: d = json.loads(m["data"])
    except Exception: print(f"seq={m['seq']} UNKNOWN: malformed data JSON"); continue
    if m["type"] == "user":
        print(f"seq={m['seq']} {fmt(m['time_created'])} USER: {d.get('text', '')[:300]}")
    elif m["type"] == "assistant":
        for blk in d.get("content") or []:
            bt = blk.get("type")
            if bt == "text":
                print(f"seq={m['seq']} ASST: {blk.get('text', '')[:300]}")
            elif bt == "tool":
                st = blk.get("state") or {}
                print(f"seq={m['seq']} TOOL {blk.get('name')} ({blk.get('id')}) [{st.get('status')}] IN={json.dumps(st.get('input'), ensure_ascii=False)[:200]}")
    elif m["type"] in ("agent-switched", "model-switched"):
        print(f"seq={m['seq']} {m['type']}: {d}")
conn.close()
```

### v1 回退切片（仅当 `schema_ver == "v1"`）

```python
# v1: 先选 session，再查 part 与 session_diff/<id>.json
# 注：part 本身不带 role；区分 user/assistant 必须回 message 表按 message_id join 取 data.role，不要按 part.type 猜角色。
rows = conn.execute(
    "SELECT time_created, json_extract(data,'$.type') AS t, json_extract(data,'$.tool') AS tool, "
    "       json_extract(data,'$.text') AS text, json_extract(data,'$.state') AS state "
    "FROM part WHERE session_id = ? ORDER BY time_created",
    (SID,),
).fetchall()
```

## 4. OpenCode 专属红线

- 必须用 `file:<db>?mode=ro` + `uri=True` 只读打开；禁止写库、改 PRAGMA、拷贝单 `.db` 丢掉 `-wal`/`-shm`。
- 一律先按 `session_id` 或 `directory` 过滤；禁止无过滤全表扫描 `session_message`/`part`/`event`。
- 禁止读取 `auth.json` 及 DB 中的 `credential` / `account` 表。
- v2 若 `session_part` 非空，按 `session_id` + `message_id` + `ordinal` 补充读取；缺失产物或 `summary_diffs` 为空时标 `unknown`。
