# DSH（DeepSeek Harness）历史适配器

## 1. 存储结构

```text
~/.dsh/sessions/<cwd-slug>/session-<uuid>/
  session.v4.jsonl.zstd    # macOS DSH v4 实测落盘形态（zstd 压缩 JSONL：首行 header + 事件流）
  session.jsonl            # 未压缩旧版/导出形态（v0..v3 或展开副本）
~/.dsh/storages/session_projcache/sessions/   # 运行期投影缓存目录
<session-db>                                  # dsh-session-query-sqlite（SQLite + FTS5 检索库）
```

- `<cwd-slug>` 示例：`--home-alice-src-project--`（路径 `/` → `-` 并以 `--` 包裹；其他环境以运行时解析的 `<session-root>` 为准）。真实 slug 形如 `-Users-<name>-…`，阅读时不要回显其还原出的真实路径。
- 配套能力与组件：
  - `dsh-session-query` / `dsh-tool-session-query`：`sessions.list`、`sessions.get`、`session.header`、`session.snapshotEvents`、`session.inheritedEventCount`。
  - `dsh-session-query-sqlite`：`persisted_sessions`（元数据）、`persisted_docs`（FTS5 正文索引，**非权威**）、`search_state`。
  - `dsh-session-log-export`：`/api/session.export` 导出为 `markdown` / `jsonl` / `zip`。
  - `dsh-session-format`（v0..v4）：版本演进链 `dsh-session-format-v{N}-to-v{N+1}`。

## 2. 数据源优先级与核心模型

优先级：**官方 `dsh-session-query` 工具 > 规范 `session.jsonl` > FTS SQLite > `/api/session.export`**

- **文件形态与 seq**：第 1 行为 JSON header，第 2 行起为 `seq = 0, 1, ...` 事件流；**`seq` 是事件序号，不是文件行号**（对应 `lines[1:][seq]`）。
- **Header 关键字段（v4 depth=0 样本实测 keys 并集）**：`id`、`version`、`createdAt`、`isSeeded`、`delegationDepth`（0=根会话，>0=子 agent）、`cwd`、`type`；`agentPreset` 仅部分样本含，可缺失。`parent_session`、`inheritedEventCount` 为上游协议字段，本机 depth=0 样本未见，depth>0 未实测，缺失时标 `unknown`，不得按 NULL 推导父链。
- **会话树与继承偏移（未实测协议，谨慎）**：
  - 子 agent 挂载的父指针字段名以目标机实物 header/tool 返回为准（本机未实测）。
  - `snapshotEvents` 只含本会话新增事件（工具语义）；全量时间线须按实测到的父链/继承计数重建，字段缺失时标 `unknown`，不得默认 offset=0 即全量。
- **事件字段**：`seq`、`type`（v4 实测含 `user/message`、`assistant/attempt`、`system/message`、`turn/start`、`turn/end`、`step/start`、`step/end`、`session/title`、`session/end-seed`、`permission/preset`、`sandbox/mode`、`approval/policy`；旧版/API 另含 `session/created`、`session/prompt`、`session/event`、`session/fork`、`session/cancel`、`session/disposed`；未知 `type` 标 `unknown`）、`text` / `content`、`createdAt`。
- **cwd 授权边界**：经官方 query 工具跨会话读取要求同 `cwd`，越界返回 `session/not-found` / unauthorized。

## 3. 最小查询配方

```text
# 1) 官方 query 工具（路径无关，首选）
sessions.list                                  # 列会话（按 cwd / 时间过滤）
sessions.get(session_id)                       # 取 header + snapshotEvents
session.inheritedEventCount(session_id)        # 检查父链继承偏移
```

```python
# 2) 直读 session.v4.jsonl.zstd（或未压缩 session.jsonl）
import json, subprocess, sys
from pathlib import Path

p = Path(sys.argv[1]).expanduser()
try:
    raw_text = (
        subprocess.run(["zstd", "-dc", str(p)], capture_output=True, text=True, check=True).stdout
        if p.suffix == ".zstd"
        else p.read_text(encoding="utf-8", errors="replace")
    )
    lines = raw_text.splitlines()
    header = json.loads(lines[0])
except Exception as e:
    print(f"UNKNOWN: cannot read/decompress session file ({type(e).__name__}: {e}); do not fall back to FTS as authoritative text"); raise SystemExit(1)
print("HEADER:", {k: header.get(k) for k in ("id", "version", "createdAt", "isSeeded", "delegationDepth", "cwd", "agentPreset")})
for idx, raw in enumerate(lines[1:]):
    if not raw.strip(): continue
    try: ev = json.loads(raw)
    except json.JSONDecodeError:
        print(f"seq={idx} UNKNOWN: malformed JSONL line"); continue
    body = ev.get("text") or ev.get("content") or ""
    if not isinstance(body, str): body = json.dumps(body, ensure_ascii=False)
    print(f"seq={ev.get('seq', idx)} {ev.get('type')}: {body[:200]}")
```

```sql
-- 3) SQLite FTS5 定位（只读 mode=ro；命中后拿 session_id+seq 回 session.jsonl 复核）
SELECT session_id, seq, type, time, surface, text
FROM persisted_docs
WHERE persisted_docs MATCH :fts5_query
ORDER BY rank LIMIT 20;

-- 查某根会话的全部子 agent
SELECT id, parent_session, delegation_depth, agent_preset
FROM persisted_sessions WHERE parent_session = :root_id ORDER BY delegation_depth, created_at;
```

## 4. DSH 专属红线

- 严禁把 FTS `persisted_docs` 当权威正文；命中后必须回 `session.jsonl` 对应 `seq` 复核。
- 严禁把 `seq` 当文件行号、把 `snapshotEvents` 当全量历史（忽略 `inheritedEventCount` 父链）、或按 v4 硬解 v0..v3 旧会话。
- 严禁读取 `~/.dsh/.credentials.yaml` 或 `~/.dsh/.env`；跨 `cwd` 受限时如实标注 `unauthorized`，不绕过边界。
