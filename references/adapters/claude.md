# Claude Code 历史适配器

> 状态：按 Claude Code 标准 JSONL 存储协议编写，**本机未实测**（无 `~/.claude/projects` 数据）；在目标主机首次读取时先抽检首尾几行核对字段，发现新增/未知字段按原文报告、不补猜。

## 1. 存储结构

```text
~/.claude/
  history.jsonl                                         # 全局提示词快速索引（display, timestamp, project, sessionId）
  projects/
    <project-slug>/                                     # 工作目录路径 `/`、`.` 等转 `-`（如 -home-alice-src-project）
      <session-uuid>.jsonl                              # 单会话权威日志（append-only JSONL）
      <session-uuid>/
        subagents/agent-<agent-id>.jsonl                # 子 agent（Task/Agent 工具）独立对话流
      sessions-index.json                               # （部分版本存在）会话元数据索引，非权威
```

## 2. 数据源优先级与核心模型

优先级：**`~/.claude/history.jsonl`（定位） → `<project-slug>/<session-uuid>.jsonl`（权威正文） → `<session-uuid>/subagents/agent-*.jsonl`（子 agent）**

- **JSONL 顶层记录字段**：`type`、`uuid`、`parentUuid`、`sessionId`、`timestamp`（ISO-8601 UTC）、`cwd`、`gitBranch`、`isSidechain`、`message`。
- 常见 `type`：`user`、`assistant`、`system`、`summary`（压缩摘要）、`progress`、`file-history-snapshot`。
- **黄金 join key（工具调用 ↔ 结果）**：
  - 调用：`type == "assistant"` 的 `message.content[]` 中 `type == "tool_use"`（含 `id`, `name`, `input`）。
  - 结果：`type == "user"` 的 `message.content[]` 中 `type == "tool_result"`（含 `tool_use_id`, `content`, `is_error`）。
  - 严格用 `tool_use.id == tool_result.tool_use_id` 关联。
- **子 agent**：主会话内 `isSidechain: true` 或 `<session-uuid>/subagents/agent-*.jsonl`（格式同主 JSONL）。

## 3. 最小查询配方

```python
# 1) 快速列最近会话（合并 history.jsonl 与 projects/ 最新文件）
import json
from pathlib import Path

root = Path("~/.claude").expanduser()
hist = root / "history.jsonl"
if hist.exists():
    lines = hist.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
    for raw in lines:
        try: d = json.loads(raw)
        except json.JSONDecodeError: continue
        print(d.get("timestamp"), d.get("sessionId"), d.get("project"), (d.get("display") or "")[:100])

proj_root = root / "projects"
if proj_root.exists():
    files = sorted(proj_root.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
    for f in files:
        print(f.parent.name, f.name, f"{f.stat().st_size}B")
```

```python
# 2) 解析单个 Claude Code 会话 JSONL（用户指令 + tool_use/tool_result 链）
import json, sys
from pathlib import Path

p = Path(sys.argv[1]).expanduser()
calls = {}
with p.open(encoding="utf-8", errors="replace") as f:
    for lineno, raw in enumerate(f, 1):
        try: d = json.loads(raw)
        except json.JSONDecodeError: continue
        t = d.get("type")
        msg = d.get("message") or {}
        content = msg.get("content")
        if t == "user":
            if isinstance(content, str):
                print(f"L{lineno} {d.get('timestamp')} USER: {content[:240]}")
            elif isinstance(content, list):
                for blk in content:
                    if not isinstance(blk, dict): continue
                    if blk.get("type") == "text":
                        print(f"L{lineno} {d.get('timestamp')} USER: {(blk.get('text') or '')[:240]}")
                    elif blk.get("type") == "tool_result":
                        cid = blk.get("tool_use_id")
                        name = calls.get(cid, "?")
                        st = "ERR" if blk.get("is_error") else "OK"
                        print(f"L{lineno} RESULT {name} [{st}] ({cid})")
        elif t == "assistant" and isinstance(content, list):
            for blk in content:
                if not isinstance(blk, dict): continue
                if blk.get("type") == "tool_use":
                    calls[blk.get("id")] = blk.get("name")
                    print(f"L{lineno} TOOL {blk.get('name')} ({blk.get('id')}) IN={json.dumps(blk.get('input'), ensure_ascii=False)[:180]}")
                elif blk.get("type") == "text":
                    print(f"L{lineno} ASST: {(blk.get('text') or '')[:220]}")
```

## 4. Claude Code 专属红线

- 禁止写/删 `~/.claude/projects/`、`~/.claude/history.jsonl`；跳过 `~/.claude/credentials*`、`settings.json` 中的 env 密钥。
- 工具结果包裹在 `type == "user"` 的 `tool_result` 块里，提取“用户真实发言”时必须过滤掉纯 `tool_result` 记录，避免把工具输出误当用户指令。
- 若存在 `<session-uuid>/subagents/` 目录，按需展开子 agent 结论并标明 `[subagent]`。
