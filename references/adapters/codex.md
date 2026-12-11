# Codex（OpenAI Codex CLI）历史适配器

> 状态：按 Codex CLI 标准 rollout JSONL 存储协议编写，**本机未实测**（无 `~/.codex/sessions` 数据）；在目标主机首次读取时先抽检首尾几行核对字段，发现新增/未知字段按原文报告、不补猜。

## 1. 存储结构

```text
~/.codex/
  history.jsonl                                               # 全局提示词历史索引
  state_*.sqlite                                              # （较新版本存在）线程/状态元数据 SQLite（只读 mode=ro）
  sessions/YYYY/MM/DD/rollout-<ISO-timestamp>-<uuid>.jsonl    # 权威会话日志（按日期分目录）
  archived_sessions/                                          # 归档会话（如有）
  auth.json                                                   # 凭据文件，严禁读取
```

## 2. 数据源优先级与核心模型

优先级：**`history.jsonl` / `state_*.sqlite`（定位） → `sessions/YYYY/MM/DD/rollout-*.jsonl`（权威正文） → `archived_sessions/`**

- **JSONL 顶层记录**：`{"timestamp": "ISO-8601 UTC", "type": "...", "payload": {...}}`。
- 核心 `type` 与 `payload`：
  - `session_meta`：`payload.{id, timestamp, cwd, originator, cli_version, source}`（会话身份与项目目录）。
  - `turn_context`：`payload.{cwd, model, approval_policy, sandbox_policy}`（每轮上下文与模型）。
  - `response_item`：核心对话与工具流，按 `payload.type` 分派：
    - `message`：`payload.role`（`user`/`assistant`/`developer`）+ `payload.content[]`（`input_text`/`output_text`/`text`）。
    - `reasoning`：模型推理摘要（`summary`/`content`）。
    - `function_call` / `custom_tool_call`：工具调用（`call_id`, `name`, `arguments`/`input`）。
    - `function_call_output` / `custom_tool_call_output`：工具结果（`call_id`, `output`）。
  - `event_msg`：高层事件（`payload.type` ∈ `user_message` / `agent_message` / `token_count` / `turn_aborted`）。
- **黄金 join key**：`function_call.call_id == function_call_output.call_id`（以及 `custom_tool_call.call_id == custom_tool_call_output.call_id`）。

## 3. 最小查询配方

```python
# 1) 列出最近 rollout 会话及其 cwd / session id
import json
from pathlib import Path

sess_root = Path("~/.codex/sessions").expanduser()
files = sorted(sess_root.rglob("rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
for f in files:
    meta = {}
    with f.open(encoding="utf-8", errors="replace") as fp:
        for i, raw in enumerate(fp):
            if i > 10: break
            try: o = json.loads(raw)
            except json.JSONDecodeError: continue
            if o.get("type") == "session_meta":
                meta = o.get("payload") or {}
                break
    print(f"{meta.get('id', '?')} | {meta.get('cwd', '?')} | {f}")
```

```python
# 2) 解析单个 rollout JSONL（用户发言 + 工具调用/结果配对）
import json, sys
from pathlib import Path

p = Path(sys.argv[1]).expanduser()
calls = {}
with p.open(encoding="utf-8", errors="replace") as f:
    for lineno, raw in enumerate(f, 1):
        try: o = json.loads(raw)
        except json.JSONDecodeError: continue
        t, pl = o.get("type"), o.get("payload") or {}
        ts = o.get("timestamp", "")
        if t == "session_meta":
            print(f"META id={pl.get('id')} cwd={pl.get('cwd')} cli={pl.get('cli_version')}")
        elif t == "response_item":
            pt = pl.get("type")
            if pt == "message":
                role = pl.get("role")
                txts = [c.get("text", "") for c in pl.get("content") or [] if isinstance(c, dict) and c.get("text")]
                if txts and role in ("user", "assistant"):
                    print(f"L{lineno} {ts} {role.upper()}: {' '.join(txts)[:240]}")
            elif pt in ("function_call", "custom_tool_call"):
                cid = pl.get("call_id")
                calls[cid] = pl.get("name")
                arg = pl.get("arguments") or pl.get("input") or ""
                print(f"L{lineno} {ts} TOOL {pl.get('name')} ({cid}) IN={str(arg)[:180]}")
            elif pt in ("function_call_output", "custom_tool_call_output"):
                cid = pl.get("call_id")
                out = str(pl.get("output") or "")
                print(f"L{lineno} {ts} RESULT {calls.get(cid, '?')} ({cid}) OUT={out[:180]}")
```

## 4. Codex 专属红线

- 严禁写/删 `~/.codex/sessions/`、`~/.codex/archived_sessions/`、`~/.codex/history.jsonl`；读取 `state_*.sqlite` 必须用 `mode=ro`。
- 严禁读取 `~/.codex/auth.json` 或 `config.toml` 中的 API key。
- `response_item(type=message)` 与 `event_msg(type=user_message/agent_message)` 可能重复记录同一发言；还原时间线时以 `response_item` 为主、`event_msg` 仅补看 `turn_aborted`/`token_count`，避免重复计数。
