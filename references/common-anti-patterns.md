# 跨 Agent 历史分析反模式（复盘专用）

> 按需加载：仅当用户要求复盘异常、核查违规行为、诊断 agent 失误或验证“是否遵守指令”时读取。
> 所有检索命中均只是**候选线索（candidate）**，必须回到用户原文、工具调用 ID 链与最终文件状态独立复核后才能定性。

## 1. 常见行为与读取反模式

| 反模式 | 典型表现 / 需核查的证据 | 正确处理 |
|---|---|---|
| **越权替代被等待角色** | 用户要求等待 Oracle / 子 agent / 外部输入，但 agent 在出错或超时后自行编辑/交付 | 核对用户最新指令与后续 assistant 工具调用时间序；应等待/重启或报 `BLOCKED`，不静默替代 |
| **忽略用户纠正、重复撤回方向** | 用户明确说出“不要/撤回/改成/停下”，但后续轮次仍输出或写入被拒方案 | 以时间序最新的用户消息为权威；交叉核对后续产物与 diff |
| **错配工具调用与结果** | 用日志文件名、文件行号或相邻位置猜测调用与结果归属 | 一律用各 Agent 协议 join key（OMP `toolCallId`、OpenCode `id`/`call_id`、Alma `toolCallId`、Claude `tool_use_id`、Codex `call_id`、Antigravity `step_index`、Gemini CLI `toolCalls[].id` 自带 `result` + 消息/patch 按 `id` 合并）关联 |
| **把不完整/截断日志当全量** | 正在写入的会话、最后一行半截 JSON、截断的 `transcript.jsonl`、`[alma compacted …]`、仅看 `dsh snapshotEvents` 漏掉 `inheritedEventCount` | 捕获单行解析错误并跳过；截断字段回 `transcript_full.jsonl` / `tool-overflow/` / `compaction-archive/` / 父链复核；缺失项标 `unknown` |
| **把索引或关键词命中当事实** | 只凭 FTS5（`conversations_fts` / `messages_fts` / `persisted_docs`）或 `grep` 命中就下结论 | 标注 `candidate`，拿 ID + step/seq/message_id 回权威正文复核 |
| **误把非权威表/缓存当对话正文** | 把 `memories`、`turn_contexts`、缓存或跨 Agent 目录混入权威来源 | 区分“对话正文”与“索引/记忆/注入上下文”，在输出中显式标明数据源 |

## 2. 候选筛查模式（仅用于缩小范围）

```bash
# 针对 JSONL 类日志（OMP / Antigravity / Claude / Codex）筛查用户纠正与越权信号
grep -nE '我直接|不再等了|我先自己|不等[[:space:]]*Oracle|不要自作主张|撤回|改成|不要|算了|改主意' <session-or-transcript>.jsonl
# DSH v4 为 zstd 压缩，禁止直接 grep 原文件（必然 0 命中假阴性），须先解压：
# zstd -dc <session.v4.jsonl.zstd | grep -nE '我直接|不再等了|撤回|改成|不要|算了|改主意'
```

复核清单：
1. 命中行是 `user` 消息还是 `assistant` 的 `thinking`/`text`？
2. 命中之后，agent 实际执行了哪些写/命令工具（看工具调用链与退出码）？
3. 最终磁盘/仓库状态或交付物是否反映了用户最新指令？
4. 单一历史案例不能当作跨会话频率统计；报告中保留确切数据源路径与行号/step/seq。
