# Antigravity（GUI + CLI `agy`）历史适配器

> 路由优先级：用户说 `antigravity` 先查 GUI 根（`~/.gemini/antigravity/`），说 `agy` 先查 CLI 根（`~/.gemini/antigravity-cli/`）；同构双根仍必须互查（索引与 `brain/` 可能分属异根，见 §1 跨根坑点）。

## 1. 双根存储结构（重要！）

Antigravity 桌面 GUI（`/Applications/Antigravity.app`）与 CLI（`agy`）使用**同构 schema，但分属两个数据根**，检索时必须同时覆盖：

```text
~/.gemini/antigravity/                        # GUI 数据根（app_data_dir = "antigravity"）
~/.gemini/antigravity-cli/                    # CLI 数据根（app_data_dir = "antigravity-cli"）
  ├── conversation_summaries.db               # 索引 + FTS5 全文检索库（SQLite WAL，含 -wal/-shm）
  ├── brain/<conversation-id>/
  │     ├── .system_generated/
  │     │     ├── logs/transcript.jsonl       # 权威紧凑转录（首选起点）
  │     │     ├── logs/transcript_full.jsonl  # 权威全量转录（仅按 truncated_fields 精确读行）
  │     │     └── steps/<step>/output.txt     # 单步超长工具输出落盘
  │     ├── *.md + *.md.metadata.json         # 会话产物 artifacts（计划、报告等）
  │     └── scratch/                          # 临时脚本与中间文件
  ├── history.jsonl                           # （仅 CLI 根）用户输入与 slash 命令历史索引
  └── conversations/<conversation-id>.db      # 内部运行态库（含 protobuf blob；不作为首选）
```

> **跨根坑点（实测已证）**：GUI 的 `conversation_summaries.db` 可能同步索引到 CLI 创建的会话（`source = 'CORTEX_TRAJECTORY_SOURCE_CLI'`），但其真实 `brain/<conversation-id>/` 目录往往位于 `~/.gemini/antigravity-cli/brain/`。定位 `transcript.jsonl` 时务必同时检查两个 `brain/` 根！

## 2. 数据源优先级

**`conversation_summaries.db`（定位/FTS） → `brain/<id>/.system_generated/logs/transcript.jsonl`（权威正文） → `transcript_full.jsonl`（仅被截断行） → `brain/<id>/*.md`（产物）**

### `conversation_summaries.db` 核心表

| 表 | 关键列 | 说明 |
|---|---|---|
| `conversation_summaries` | `conversation_id`, `title`, `preview`, `step_count`, `last_modified_time`, `workspace_uris`（JSON 数组 `["file:///..."]`）, `status`, `source`, `project_id`, `agent_name`, `parent_conversation_id`, `nesting_depth`, `killed`, `last_user_input_time`, `app_data_dir`, `group_id` | 最快定位入口；含父子会话/swarm 树结构 |
| `conversations_fts` | FTS5（15 列，0 起编号）：`conversation_id`(0), `chunk_index`(1), `chunk_first_step`(2), `chunk_last_step`(3), `last_modified_time`(4), `step_count`(5), `last_step_created_at`(6), `archived`(7), `user_step_byte_offsets`(8), `agent_step_byte_offsets`(9), `title`(10), `workspace`(11), `project`(12), `user_body`(13), `agent_body`(14) | 关键词发现索引（**非权威**，命中后回 `transcript.jsonl` 复核）；§3 配方 `snippet(…,13,…)` 取 `user_body`，列数随版本变化，先 `PRAGMA table_info` 核对 |
| `conversation_parents` | `(conversation_id, parent_id) WITHOUT ROWID` | 父子映射补充表（无 `rowid` 列，勿用 `ORDER BY rowid`） |

### `transcript.jsonl` 记录格式

每行一条 JSON step，关键字段：
- `step_index`（字符串整数）、`created_at`（ISO-8601 UTC）、`status`（`DONE`/`ERROR`/…）
- `(source, type)` 组合：
  - `("USER_EXPLICIT", "USER_INPUT")`：用户输入（`content` 含 `<USER_REQUEST>...</USER_REQUEST>`）
  - `("MODEL", "PLANNER_RESPONSE")`：模型思考、回复与工具调用（`thinking`, `content`, `tool_calls: [{name, args}]`, `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`）
  - `("MODEL", "GENERIC")`：工具执行返回结果（`content`）
  - `("SYSTEM", "SYSTEM_MESSAGE")` / `("SYSTEM", "CHECKPOINT")`：系统事件、后台任务通知与上下文检查点
- `media`：附件媒体 URI 列表（`mime_type`, `uri`）。
- `truncated_fields`：仅在 `transcript.jsonl` 出现（如 `["content"]`、`["thinking"]`、`["tool_calls"]`）；命中时到 `transcript_full.jsonl` 按相同 `step_index` 精读该行，绝不整文件倾倒 `transcript_full.jsonl`。

## 3. 最小查询配方

```python
# 1) 双根扫描最近会话（GUI + CLI 合并去重）
import sqlite3
from pathlib import Path

ROOTS = [
    ("gui", Path("~/.gemini/antigravity").expanduser()),
    ("cli", Path("~/.gemini/antigravity-cli").expanduser()),
]
seen = set()
for label, root in ROOTS:
    db = root / "conversation_summaries.db"
    if not db.exists(): continue
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    for r in c.execute(
        "SELECT conversation_id, title, preview, step_count, last_modified_time, "
        "workspace_uris, source, parent_conversation_id, nesting_depth, agent_name "
        "FROM conversation_summaries WHERE parent_conversation_id = '' "
        "ORDER BY last_modified_time DESC LIMIT 15"
    ):
        cid = r["conversation_id"]
        if cid in seen: continue
        seen.add(cid)
        print(f"[{label}] {cid} | {r['last_modified_time'][:19]} | steps={r['step_count']} | {r['title'] or r['preview'][:60]} | ws={r['workspace_uris']}")
    c.close()
```

```python
# 2) FTS5 关键词定位（拿 conversation_id + step 范围回 transcript.jsonl 复核）
import sqlite3
from pathlib import Path

for root in (Path("~/.gemini/antigravity").expanduser(), Path("~/.gemini/antigravity-cli").expanduser()):
    db = root / "conversation_summaries.db"
    if not db.exists(): continue
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for row in c.execute(
        "SELECT conversation_id, chunk_first_step, chunk_last_step, title, snippet(conversations_fts, 13, '[', ']', '...', 16) "
        "FROM conversations_fts WHERE conversations_fts MATCH ? ORDER BY rank LIMIT 10",
        ("关键词",),
    ):
        print(root.name, row)
    c.close()
```

```python
# 3) 按 conversation_id 解析 transcript.jsonl（自动查找 GUI/CLI 双根 + 子会话）
import json, re
from pathlib import Path

CID = "<conversation-id>"
cands = [p for root in ("~/.gemini/antigravity", "~/.gemini/antigravity-cli")
         for p in [Path(root).expanduser() / "brain" / CID / ".system_generated/logs/transcript.jsonl"] if p.exists()]
if not cands:
    raise SystemExit("NOT FOUND in GUI or CLI brain/")
if len(cands) > 1:
    print(f"WARN multi-root copies exist: {cands}; compare tails/step_counts before trusting either, mark unknown on conflict")
tlog = cands[0]
with tlog.open(encoding="utf-8", errors="replace") as f:
    for line in f:
        try: s = json.loads(line)
        except json.JSONDecodeError: continue
        t = s.get("type")
        if t == "USER_INPUT":
            m = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", s.get("content") or "", re.S)
            txt = (m.group(1) if m else s.get("content") or "").strip()
            print(f"step={s.get('step_index')} {s.get('created_at')} USER: {txt[:260]}")
        elif t == "PLANNER_RESPONSE":
            tools = [tc.get("name") for tc in s.get("tool_calls") or [] if isinstance(tc, dict)]
            trunc = s.get("truncated_fields") or []
            print(f"step={s.get('step_index')} {s.get('created_at')} MODEL({s.get('model')}) tools={tools} trunc={trunc}")
```

- **展开子 agent / Swarm**：在 `conversation_summaries` 按 `WHERE parent_conversation_id = ?` 查全部子会话（含 `agent_name`、`nesting_depth`），或在 `transcript.jsonl` 中检索 `invoke_subagent` / `swarm` 的 `tool_calls`。
- **CLI 快速输入历史**：`~/.gemini/antigravity-cli/history.jsonl` 每行含 `display`、`timestamp`（epoch ms）、`workspace`、`conversationId`、`type`。

## 4. Antigravity 专属红线

- 双根必须都查；绝不因 GUI `brain/` 下找不到就报不存在（检查 `~/.gemini/antigravity-cli/brain/`）。
- 先读 `transcript.jsonl`；只有存在 `truncated_fields` 时才按 `step_index` 精读 `transcript_full.jsonl` 对应行。
- 禁止修改/删除 `~/.gemini/antigravity/`、`~/.gemini/antigravity-cli/`、`~/.gemini/config/config.json` 或 `conversations/*.db`。
- 禁止使用 `ORDER BY rowid` 查询 `conversation_parents`（该表为 `WITHOUT ROWID`）。
- 禁止读取/回显同根凭据与运行态文件：`antigravity-oauth-token`、`settings.json`、`antigravity_state.pbtxt`、`jetbox_summaries_proto.pb` 及 `mcp/` 目录（含账号与 protobuf 运行态，可能含登录态）。
