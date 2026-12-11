# OMP（Oh My Pi）历史适配器

## 1. 存储结构

```text
~/.omp/agent/sessions/<project-slug>/
  <session-id>.jsonl                   # 主对话（append-only JSONL，未归档）
  <session-id>_HANDOFF.md              # 归档摘要（YAML front-matter + 六节结构化内容）
  <session-id>.tar.gz / .tar.zst       # 归档压缩包（原 JSONL + 产物目录）
  <session-id>/                        # 产物目录（未归档时存在）
    __advisor.jsonl                    # advisor 子 session（格式同主 session）
    <n>.<tool>.log                     # 工具输出（处理后渲染）
    <n>.<tool>-original.log            # 工具原始输出（基本只有 bash 有 original 变体）
    <AgentName>.jsonl                  # subagent 完整对话记录
    <AgentName>.md                     # subagent 最终摘要（仅完成后存在）
    local/paste-*.md                   # local:// 计划产物
    url-search/                        # web_search 结果目录

~/.omp/agent/archive/sessions/<project-slug>/   # archive.py 产物（.jsonl.gz / .jsonl）
$HOME/sessions/<project-slug>/                  # 只读灾难恢复备份
```

- **Project slug**：绝对路径 `/` → `-`（如 `$HOME/src/project` → `-src-project` 或含用户前缀，先 `ls ~/.omp/agent/sessions/` 核对）。
- **软链真实根与多根核查**：`~/.omp` 可能是软链，先 `realpath` 解析真实根；若存在多个 checkout/宿主机+容器/备份根（如 `$HOME/sessions/`），按 session ID 逐根核对 `title`、`cwd` 与最后事件时间，副本不一致标 `unknown`，不得据单个空根判不存在或静默选旧副本。标题/ID 索引无命中时，直接在项目 slug（必要时全 slug）`grep` JSONL 的 `title`/`session` 元数据并核对 `cwd` 与完整尾部。
- **Session ID**：`<ISO-timestamp>_<ulid>`（时间戳中 `:`、`.` 换成 `-`）。
- **`<n>` 计数器**：全局工具执行序号（稀疏递增），**不是 JSONL 行号，也不是 `toolCallId`**。
- **工具输出**：默认内联在 JSONL 的 `toolResult` 中；`.log` 是大输出/原始字节落盘副本，先查 JSONL 再按需读 `.log`。

## 2. 数据源优先级与统一解析

优先级（可用性排序）：**`HANDOFF.md`（仅索引/概览）> live `JSONL` > `tar.zst`/`tar.gz` > `archive/sessions` > backup `$HOME/sessions`**。HANDOFF 是有损摘要：与 live JSONL/tar 并存时，**事实冲突或取证结论以 live JSONL / tar 全量流为权威**，HANDOFF 只作定位与概览，不得引用其摘要替代原文核实。

| 场景 | 优先数据源 | 原因 |
|---|---|---|
| 快速浏览「做了什么」/ 概览统计 | `HANDOFF.md`（含 front-matter） | 已压缩，秒读 |
| 查看用户纠正/决策 | `HANDOFF.md` → 回 JSONL 核实 | 已按信号提取 |
| 搜索特定工具调用 / 深层调试 | live `JSONL`（或 tar 解压流） | 完整 `toolCallId` 链与原始行号 |

```bash
resolve_session() {
  local slug="$1" ts_prefix="$2"
  local base="$HOME/.omp/agent/sessions/$slug"
  local f
  for f in "$base/${ts_prefix}"*_HANDOFF.md; do [ -f "$f" ] && { printf '%s\n' "$f"; return 0; }; done
  for f in "$base/${ts_prefix}"*.jsonl; do [ -f "$f" ] && { printf '%s\n' "$f"; return 0; }; done
  for f in "$base/${ts_prefix}"*.tar.zst "$base/${ts_prefix}"*.tar.gz \
           "$base"/_archive.tar.zst "$base"/_archive.tar.gz; do
    [ -f "$f" ] && { printf '%s\n' "$f"; return 0; }
  done
  local archive_base="$HOME/.omp/agent/archive/sessions/$slug"
  if [ -d "$archive_base" ]; then
    for f in "$archive_base/${ts_prefix}"*.jsonl.gz "$archive_base/${ts_prefix}"*.jsonl; do
      [ -f "$f" ] && { printf '%s\n' "$f"; return 0; }
    done
  fi
  for f in "$HOME/sessions/$slug/${ts_prefix}"*.jsonl; do
    [ -f "$f" ] && { printf '%s\n' "$f"; return 0; }
  done
  echo "NOT FOUND" >&2; return 1
}

# 归档流式只读读取（不落盘解压；读取完整流，不用 head 等提前关闭管道；按范围判断无匹配前须覆盖完整范围）
# tar.gz:  tar -xOf <session>.tar.gz -- '*.jsonl'
# tar.zst: zstd -dc <session>.tar.zst | tar -xO -- '*.jsonl'
```

## 3. JSONL Schema 与黄金 Join Key

顶层 `type` 字段（除 `title`/`session` 外均含 `id`、`parentId`、`timestamp`，文件顺序即时间序）：

| `type` | 说明 | 关键字段 |
|---|---|---|
| `title` / `title_change` | 会话标题/变更 | `title`, `source`, `updatedAt` |
| `session` | 元数据 | `id`, `timestamp`, `cwd`, `title`, `version` |
| `model_change` / `thinking_level_change` / `mode_change` | 模型/思考级别/模式切换 | `model`, `thinkingLevel`, `mode`, `data` |
| `message` | 对话消息 | `message.role`, `message.content`, `message.usage`, `message.steering` |
| `custom_message` | 系统/扩展注入 | `customType`（`advisor`/`skill-prompt`/`async-result`/`irc:incoming`/`omp-mailbox`…）, `content`, `details` |
| `custom` | 工具/生命周期事件 | `customType`（`tool_execution_start`/`session_exit`/`goal-completed`）, `data` |
| `compaction` / `branch_summary` | 压缩/分支摘要 | `summary`, `shortSummary`, `tokensBefore`, `firstKeptEntryId` |

- `message.role`：`user`、`assistant`、`toolResult`（**`toolCallId` 和 `toolName` 在 `message` 层**，不在 `content` 里）、`developer`、`pythonExecution`。
- `message.content[]`：`text`（`text`）、`thinking`（`thinking`）、`toolCall`（`id`, `name`, `arguments`, `intent`）、`image`。
- **黄金 join key**：`toolCall.content[].id` = `toolResult.message.toolCallId` = `custom(data.toolCallId)`（`id` 形状随提供方，如 Anthropic `toolu_…`、OpenAI `call_…`，不要按前缀猜归属）。`tool_execution_start.data.args` 可能为空，权威入参在 `toolCall.arguments`。

## 4. 最小查询配方

```python
# 1) Session 概览（逐行容错，跳过未完成尾行）
import collections, json, sys
meta, tools, roles = {}, collections.Counter(), collections.Counter()
with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
    for line in f:
        try: d = json.loads(line)
        except json.JSONDecodeError: continue
        if d.get("type") == "session": meta.update(d)
        elif d.get("type") == "title": meta["title"] = d.get("title")
        elif d.get("type") == "message":
            m = d.get("message") or {}
            roles[m.get("role")] += 1
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "toolCall":
                    tools[c.get("name")] += 1
print(meta.get("title"), meta.get("cwd"), dict(roles), dict(tools))
```

```python
# 2) 用户时间线与 toolCallId 关联
import json, sys
calls, results = {}, {}
with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
    for lineno, line in enumerate(f, 1):
        try: d = json.loads(line)
        except json.JSONDecodeError: continue
        if d.get("type") != "message": continue
        m = d.get("message") or {}
        role = m.get("role")
        if role == "user":
            txt = " ".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict) and c.get("type") == "text")
            flag = " [STEERING]" if m.get("steering") else ""
            print(f"L{lineno} {d.get('timestamp')} USER{flag}: {txt}")
        elif role == "assistant":
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "toolCall":
                    calls[c.get("id")] = (lineno, c.get("name"), c.get("arguments"))
        elif role == "toolResult":
            results[m.get("toolCallId")] = (lineno, m.get("toolName"), m.get("isError"))
```

## 5. OMP 专属红线

- 严禁修改、移动、清空、归档或删除 `~/.omp/agent/sessions/`、`$HOME/sessions/` 下任何文件（本适配器严格只读）。
- 禁止用 `<n>.log` 文件名或 JSONL 行号推断工具调用归属；缺失 `toolResult` 标 `unknown`。
- 含 subagent 时同步检查 `<session-id>/<AgentName>.md`（最终摘要）与 `<AgentName>.jsonl`（全量过程）。
