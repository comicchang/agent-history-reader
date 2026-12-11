# Gemini CLI 历史适配器

> 状态：上游源码/官方文档核对（`ChatRecordingService`），本机未装 `gemini`、无 `~/.gemini/tmp/`，`unknown` 于本机实测；他机读到时以实物字段为准。
> 与 Antigravity 同根消歧：`~/.gemini/` 下并存三家。仅在见到 `gemini` 二进制、`~/.gemini/tmp/*/chats/` 或 `session-*.jsonl` 首行 `projectHash` 时走本适配器；只说裸称 `gemini` 且无证据时，先 §3 探测并双路标注，不默认归本适配器。

## 1. 存储结构

```text
$GEMINI_CLI_HOME (默认 ~/.gemini)
  ├── projects.json                       # 映射: <projectHash> -> 项目绝对路径
  └── tmp/
      └── <projectHash 或项目短名>/
          ├── .project_root               # （新版）指向项目根路径的文件
          └── chats/
              ├── session-<ts>-<id>.jsonl # 当前格式（逐行 JSON）
              ├── session-<ts>-<id>.json  # 旧格式（整文件 JSON，回退解析）
              └── <parentSessionId>/<subagent-session-id>.jsonl  # 子代理会话（上游 chatRecordingService 路径）
```

- 定位：`tmp/*/chats/session-*.jsonl` 按 mtime/关键词缩小；项目名先查 `projects.json` 或 `.project_root`，不要凭目录名猜 cwd。
- 保留期：聊天记录含自动清理（默认约 30 天量级，以版本为准）；**无记录 ≠ 从未发生**，输出标 `unknown` 并注明清理可能。
- 跳过凭据：同根 `oauth_creds.json`、`google_accounts.json`、`settings.json` 含密钥/账号，一律不读、不回显（见 SKILL §5）。

## 2. 记录格式与 join key

- 第 1 行 = 会话元数据：`sessionId`、`projectHash`、`startTime`、`lastUpdated`（旧版另有 `originalPath`/`lastPrompt` 兼容字段，缺失标 `unknown`）。
- 其余行 = 消息或 patch：`{"type":"message","id":<id>, ...}` 或 patch 记录（上游 `$patch`：`updates` 按 id 更新、`removeIds` 删除、`orderIds` 重排；`$rewindTo`：回滚到指定消息）。**必须按 accumulator 语义还原**（应用 update/remove/order/rewind），只用"同 id 后行覆盖"会把已删除/被回滚消息误当现行正文；不认识的 record 类型标 `unknown` 并跳过该行，不要按行号序直接引用。
- 消息关键字段：`type` ∈ `user|gemini|info|error|warning`、`content`（文本或结构化块）、`toolCalls[]`（同条消息内嵌）、`model`、`timestamp`。
- 工具链 join：`toolCalls[].id` ↔ 同元素 `result`（含 `output`/`error`）；结果不在独立行上，缺 `result` 标 `UNKNOWN`，不要用相邻消息凑数。注意被 `$patch.removeIds` 删除的消息及其工具结果不在现行时间线内。
- 子代理：`chats/<parentSessionId>/<subagent-session-id>.jsonl`，父子关系以目录层级为准，输出时标注 parent 关系，未知标 `unknown`。

## 3. 只读定位配方

```python
from pathlib import Path
import json
import os
roots = []
if os.environ.get("GEMINI_CLI_HOME"): roots.append(Path(os.environ["GEMINI_CLI_HOME"]) / "tmp")
roots.append(Path.home() / ".gemini" / "tmp")
roots.append(Path.home() / ".cache" / ".gemini" / "tmp")  # macOS sandbox-exec 运行根（上游 storage）
files = []
for root in roots:
    # main sessions, subagent sessions (chats/<parentSessionId>/<subagent-session-id>.jsonl, no session- prefix), legacy .json
    files += list(root.glob("*/chats/*.jsonl")) + list(root.glob("*/chats/*/*.jsonl")) + list(root.glob("*/chats/*.json"))
for f in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
    try:
        with f.open(encoding="utf-8", errors="replace") as fh:
            first = json.loads(fh.readline())
    except Exception as e:
        print(f"UNKNOWN {f} ({type(e).__name__})")  # corrupt/empty first line: report, don't silently drop
        continue
    print(f.parent.name, first.get("sessionId"), first.get("startTime"), f)
```

## 4. 红线

- 只读：禁止运行 `gemini` 的删除/恢复会话命令（如 `--delete-session`、交互式 `/chat` 管理）来“定位”记录；禁止写入 `chats/`。
- 旧 `.json` 整文件与新 `.jsonl` 混存时逐文件按扩展名解析，一行坏 JSON 跳过并计数。
