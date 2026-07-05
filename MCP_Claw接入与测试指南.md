# MCP 接入与测试指南（Claw / 小龙虾用户）

> 本文面向 **类 Claw（Qwen Claw 等具备 MCP 客户端能力的智能体）** 与其用户，指导如何把 **AIBrainStorm 的 MCP Server** 接入到自己的"小龙虾"里，让 AI 助手直接在本对话中调用头脑风暴能力。  
> 本文同时承担三重角色：  
> 1. **接入手册** —— 从零跑通一次交互式头脑风暴；  
> 2. **测试指南** —— 给出可逐条点检的冒烟 / 功能 / 边界用例；  
> 3. **功能清单** —— 供开发同事后续新增 Tool / Resource 时对照扩展。

---

## 1. 架构速览

```
┌─────────────────────────┐        Streamable HTTP       ┌─────────────────────────┐
│  Claw / 小龙虾 (客户端) │  ◄────── /mcp ────────────►  │  AIBrainStorm MCP Server│
│  - 维护对话上下文       │     Bearer MCP_API_KEY        │  - FastMCP + Starlette  │
│  - 选择并调用 Tool      │                               │  - 16 Tools + 3 Resources│
│  - 渲染结构化结果       │                               │  - 数据隔离在 data/mcp/ │
└─────────────────────────┘                               └────────────┬────────────┘
                                                                       │
                                                                       ▼
                                                          ┌─────────────────────────┐
                                                          │  LangGraph 引擎 (复用后端) │
                                                          │  DashScope LLM + KG      │
                                                          └─────────────────────────┘
```

关键设计点：

- **传输协议**：Streamable HTTP（不是 stdio，也不是 SSE-only），端点为 `/mcp`（同时兼容 `/mcp/`），健康检查为 `/health`。
- **认证**：环境变量 `MCP_API_KEY` 启用后，所有 `/mcp` 请求必须携带 `Authorization: Bearer <key>`；`/health` 免鉴权。
- **数据隔离**：MCP 侧自动把 `app_config` 的 `DATA_DIR` 重定向到 `<项目根>/data/mcp/`，和 Web 后端的图谱 / 日志 / 快照互不干扰。
- **会话互斥**：同一时刻仅允许一个头脑风暴在跑；并发请求会立即收到 `session_busy`。
- **非阻塞执行**：`start_brainstorm` 立即返回 `session_id`，头脑风暴在后台运行，LLM 通过 `get_session_progress` 轮询进度。
- **硬上限**：`max_div_rounds ≤ 5`、`max_raw_ideas ≤ 100`，防止单次对话烧穿预算。

---

## 2. 环境准备

### 2.1 前置条件

| 项 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.10+ | MCP Server 与后端共用 |
| Node.js | 18+ | 仅前端需要；纯 MCP 接入可跳过 |
| DashScope API Key | - | 必填，从阿里云百炼获取 |
| 已安装项目后端依赖 | - | `pip install -r backend/requirements.txt` |
| MCP 依赖 | `mcp[cli]≥1.0.0` | `pip install -r mcp_requirements.txt` |
| Claw / 小龙虾客户端 | 支持 MCP Streamable HTTP | Qwen Claw、Qoder、Cursor 等 |

### 2.2 配置 `.env`

在后端根目录新建 / 拷贝 `backend/.env`（如已存在可复用）：

```env
# 必填
DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxx

# 可选
DASHSCOPE_MODEL=qwen-plus
DASHSCOPE_EMBEDDING_MODEL=text-embedding-v2
LLM_TIMEOUT=60
BACKEND_PORT=8001

# MCP Server 专用（放在启动进程的环境里即可）
MCP_HOST=0.0.0.0
MCP_PORT=8081
MCP_API_KEY=your-random-secret-here   # 留空 = 开放鉴权，仅限本机调试
```

### 2.3 启动 MCP Server

```bash
cd /root/AIBrainStorm
python -m mcp_server.server
# 或
uvicorn mcp_server.server:create_app --factory --host 0.0.0.0 --port 8081
```

健康探针：

```bash
curl http://localhost:8081/health
# → {"status":"ok","service":"AIBrainStorm MCP Server"}
```

### 2.4 在 Claw 中注册 MCP Server

Claw 侧通用配置（JSON 片段）——具体入口因客户端而异，但字段语义一致：

```json
{
  "mcpServers": {
    "aibrainstorm": {
      "type": "streamable-http",
      "url": "http://<host>:8081/mcp",
      "headers": {
        "Authorization": "Bearer your-random-secret-here"
      },
      "timeout": 1800
    }
  }
}
```

> 提示：URL 标准写法为 `/mcp`（不带斜杠）。服务端同时兼容 `/mcp/`，两种写法均返回 200，不会再 307 重定向。

---

## 3. 能力一览（Tools + Resources）

### 3.1 Tools（16 个）

#### 执行阶段（4 个）

| Tool | 用途 | 关键参数 | 返回 |
| --- | --- | --- | --- |
| `start_brainstorm` | 启动头脑风暴（后台运行，立即返回） | `topic`, `description`, `max_div_rounds`, `max_raw_ideas`, `warm_start_anchors`, `eval_dimensions`, `agent_ids_div`, `agent_ids_conv` | `session_id` + 轮询指令 |
| `get_session_progress` | 查询当前进度（精简摘要） | `session_id` | 阶段/轮次/节点数/新增数/等待确认状态 |
| `confirm_topics` | 确认或拒绝发散轮生成的主题 | `session_id`, `confirmed` (bool) | 确认结果 |
| `stop_session` | 停止并清理所有资源 | `session_id` | 清理结果 |

#### 准备阶段（8 个）

| Tool | 用途 | 关键参数 | 返回 |
| --- | --- | --- | --- |
| `generate_topic_description` | AI 生成主题补充描述 | `topic` | 描述文本 |
| `get_eval_dimensions` | 获取当前评价标准列表 | 无 | 维度数组 |
| `save_eval_dimensions` | 保存评价标准到配置 | `dimensions_json` | 保存结果 |
| `generate_eval_dimensions` | AI 生成评估维度定义 | `topic`, `topic_description` | 维度数组（需 save） |
| `recommend_agents` | AI 推荐角色候选（不写磁盘） | `topic`, `description`, `phase`, `count_min`, `count_max`, `eval_dimensions` | 候选列表 |
| `validate_agents` | 验证标准轮 Agent 与维度匹配 | `agent_ids_conv`, `eval_dimensions` | 验证结果 + 错误详情 |
| `confirm_agents` | 确认 Agent 并生成 skills 写入磁盘 | `confirmed_agents`, `topic`, `description`, `phase`, `eval_dimensions` | 生成结果 |
| `generate_warm_start` | AI 生成热启动思维锚点 | `topic`, `description` | 锚点文本 |

#### 查询/分析（4 个）

| Tool | 用途 | 关键参数 | 返回 |
| --- | --- | --- | --- |
| `get_brainstorm_details` | 获取完整 KG、LLM 日志、行动日志 | `session_id` | 详细 JSON |
| `score_knowledge_graph` | 图谱质量评分 | `nodes_json` | SD/ACD/DC 指标 |
| `deduplicate_ideas` | 想法语义去重 | `ideas_json`, `threshold` | 去重结果 |
| `merge_conclusions` | 结论语义合并 | `conclusions_json`, `threshold` | 合并结果 |

### 3.2 Resources（3 个）

| URI | 用途 |
| --- | --- |
| `brainstorm://agents` | 当前可用 Agent 列表（发散 + 收敛） |
| `brainstorm://eval-dimensions` | 当前评估维度定义 |
| `brainstorm://graph/{session_id}` | 某 session 的 KG 快照 |

---

## 4. 典型调用流程（Claw 视角）

> 下面以 Claw 客户端为第一人称，展示一次交互式头脑风暴的完整对话链。

### Step 1 · 确认主题与描述

```
用户: 帮我头脑风暴一下 2026 年 AI 硬件创业方向

Claw 思考: 用户给了主题，先问问要不要补充描述
Claw → 用户: 是否需要补充描述？或者我帮你自动生成？
```

可选调用：

```json
{
  "tool": "generate_topic_description",
  "arguments": { "topic": "2026 年 AI 硬件创业方向" }
}
```

### Step 2 · 确认评价标准

```json
// 先读取当前标准
{ "tool": "get_eval_dimensions", "arguments": {} }

// 如果需要重新生成
{
  "tool": "generate_eval_dimensions",
  "arguments": { "topic": "2026 年 AI 硬件创业方向", "topic_description": "聚焦消费级/边缘侧/机器人" }
}

// 保存（如果重新生成了）
{
  "tool": "save_eval_dimensions",
  "arguments": { "dimensions_json": "[{\"key\":\"novelty\",\"label\":\"新颖性\",\"description\":\"...\",\"threshold\":3.0}, ...]" }
}
```

Claw 展示标准给用户确认（用户只能确认或自动生成，不能手动编辑）。

### Step 3 · 确认 Agent

```json
// 推荐发散轮 Agent
{
  "tool": "recommend_agents",
  "arguments": { "topic": "2026 年 AI 硬件创业方向", "phase": "div", "count_min": 4, "count_max": 6 }
}

// 推荐标准轮 Agent（传入维度让 LLM 分配）
{
  "tool": "recommend_agents",
  "arguments": {
    "topic": "2026 年 AI 硬件创业方向",
    "phase": "conv",
    "eval_dimensions": "[{\"key\":\"novelty\",...}, ...]"
  }
}

// 验证标准轮 Agent
{
  "tool": "validate_agents",
  "arguments": { "agent_ids_conv": "Expert,Marketer", "eval_dimensions": "..." }
}

// 如果验证失败，重新推荐；通过后写入磁盘
{
  "tool": "confirm_agents",
  "arguments": {
    "confirmed_agents": "[{\"name\":\"AIExpert\",\"summary\":\"...\"}, ...]",
    "topic": "2026 年 AI 硬件创业方向",
    "phase": "div"
  }
}
// 同样为 conv 阶段调用一次 confirm_agents
```

### Step 4 · 可选：热启动

```json
{
  "tool": "generate_warm_start",
  "arguments": { "topic": "2026 年 AI 硬件创业方向", "description": "聚焦消费级/边缘侧/机器人" }
}
```

### Step 5 · 启动头脑风暴

```json
{
  "tool": "start_brainstorm",
  "arguments": {
    "topic": "2026 年 AI 硬件创业方向",
    "description": "聚焦消费级 / 边缘侧 / 机器人三个细分",
    "max_div_rounds": 2,
    "max_raw_ideas": 20,
    "warm_start_anchors": "...",
    "eval_dimensions": "[...]",
    "agent_ids_div": "AIExpert,Marketer,Gamer,Expert",
    "agent_ids_conv": "Expert,Marketer"
  }
}
// → { "session_id": "abc123", "status": "started", "polling_hint": "..." }
```

### Step 6 · 轮询进度

Claw 每 10-15 秒调用一次：

```json
{
  "tool": "get_session_progress",
  "arguments": { "session_id": "abc123" }
}
// → { "status": "running", "phase": "divergence", "div_round": 1, "total_nodes": 5, "new_nodes_since_last_poll": 3 }
```

当发散完成：

```json
// → { "status": "awaiting_confirmation", "topics_for_confirmation": [...], "message": "..." }
```

### Step 7 · 确认主题

```json
{
  "tool": "confirm_topics",
  "arguments": { "session_id": "abc123", "confirmed": true }
}
```

流程进入标准轮，继续轮询直到 `status: "completed"`。

### Step 8 · 获取结果 & 清理

```json
// 获取完整结果
{
  "tool": "get_brainstorm_details",
  "arguments": { "session_id": "abc123" }
}

// 清理资源（必须！否则无法启动新 session）
{
  "tool": "stop_session",
  "arguments": { "session_id": "abc123" }
}
```

---

## 5. 测试指南

> 按"先冒烟，再功能，再边界"的顺序逐条点检。每一条都标出了 **期望结果**，方便写自动化或人工走查。

### 5.1 冒烟测试（5 分钟内跑通）

| # | 用例 | 操作 | 期望 |
| --- | --- | --- | --- |
| S1 | MCP 进程可启动 | `python -m mcp_server.server` | 日志打印 `Starting ... on 0.0.0.0:8081` |
| S2 | 健康探针 | `GET /health` | `200 {"status":"ok"}` |
| S3 | 鉴权拒绝 | 配 `MCP_API_KEY`，`POST /mcp` 不带 Bearer | `401 Unauthorized` |
| S4 | 鉴权通过 | 带正确 Bearer，`POST /mcp` 发 `initialize` | 返回 `protocolVersion`、`serverInfo` |
| S5 | Tool 列表枚举 | `tools/list` | 返回 16 个 tool |
| S6 | Resource 列表枚举 | `resources/list` | 返回 3 个 URI 模板 |
| S7 | 数据隔离 | 跑一次 MCP 调用后 `ls data/mcp` | 目录存在且仅含 MCP 数据，不污染 `data/` |

### 5.2 功能测试（核心能力）

| # | Tool / Resource | 用例 | 期望 |
| --- | --- | --- | --- |
| F1 | `brainstorm://agents` | 读取 | 返回 `{divergence_agents, convergence_agents}`，字段含 id / name / personality |
| F2 | `brainstorm://eval-dimensions` | 读取 | 返回维度数组，含 key / label / description / threshold |
| F3 | `get_eval_dimensions` | 调用 | 返回当前维度列表，与 Resource 结果一致 |
| F4 | `generate_eval_dimensions` | `topic="AI硬件"` | 返回的维度数组 ≥ 3 项 |
| F5 | `save_eval_dimensions` | 传入 F4 结果 | 保存成功，再次 `get_eval_dimensions` 返回更新后的值 |
| F6 | `recommend_agents` (div) | `topic="AI硬件"`, `phase="div"` | 候选数量落在 `[count_min, count_max]`，每条含 name / summary |
| F7 | `recommend_agents` (conv) | 传入 `eval_dimensions` | 候选含 `eval_dimension_keys` 字段 |
| F8 | `validate_agents` | 传入合法 Agent ID | `valid=true` |
| F9 | `validate_agents` | 传入不覆盖全部维度的 Agent | `valid=false`，errors 列出未覆盖维度 |
| F10 | `confirm_agents` | 传入确认列表 | `status=ok`，config 目录写入 agent.json + skills |
| F11 | `generate_topic_description` | `topic="AI硬件"` | 返回非空描述文本 |
| F12 | `generate_warm_start` | `topic="AI硬件"` | 返回非空热启动锚点文本 |
| F13 | `start_brainstorm` | 小规格 `max_div_rounds=1` | 立即返回 `session_id` + `status=started` |
| F14 | `get_session_progress` | F13 运行中轮询 | 返回 `status=running` 或 `initializing`，含 phase/round/nodes |
| F15 | `get_session_progress` | 发散完成后 | 返回 `status=awaiting_confirmation` + `topics_for_confirmation` |
| F16 | `confirm_topics` (confirmed=true) | 确认主题 | `status=confirmed`，流程继续进入标准轮 |
| F17 | `confirm_topics` (confirmed=false) | 拒绝主题 | `status=rejected`，后台任务终止 |
| F18 | `get_session_progress` | 全部完成 | `status=completed` |
| F19 | `get_brainstorm_details` | 传入 session_id | `knowledge_graph`、`action_log`、`llm_calls` 三项均非 `null` |
| F20 | `stop_session` | 清理 | `status=stopped`，后续可启动新 session |
| F21 | `score_knowledge_graph` | 传 F19 中的 KG 节点 | 返回 `{status:"ok", scores:{...}}` |
| F22 | `deduplicate_ideas` | 输入含重复的数组 | `removed_duplicates ≥ 1` |
| F23 | `merge_conclusions` | 输入语义相近结论 | `output_count < input_count` |
| F24 | 会话互斥 | F13 运行中再发 `start_brainstorm` | 第二次返回 `error=session_busy` |

### 5.3 边界 / 健壮性测试

| # | 场景 | 期望 |
| --- | --- | --- |
| E1 | `max_div_rounds=99` | 自动截为 `HARD_LIMIT_MAX_DIV_ROUNDS=5` |
| E2 | `max_raw_ideas=9999` | 自动截为 `HARD_LIMIT_MAX_RAW_IDEAS=100` |
| E3 | `eval_dimensions` 非法 JSON | `start_brainstorm` 返回 `error=invalid_eval_dimensions` |
| E4 | `dimensions_json` 不是数组 | `save_eval_dimensions` 返回错误 |
| E5 | `confirmed_agents` 非法 JSON | `confirm_agents` 返回解析错误 |
| E6 | DashScope Key 缺失 | `start_brainstorm` 返回 session_id，后续 `get_session_progress` 返回 `status=failed` |
| E7 | 中途 LLM 超时 | `get_session_progress` 返回 `status=failed` + error 信息 |
| E8 | 未调用 `stop_session` 就启动新 session | 返回 `session_busy` |
| E9 | `get_session_progress` 传入错误 session_id | 返回 `error=invalid_session` |
| E10 | `confirm_topics` 非等待状态调用 | 返回 `error=not_awaiting` |
| E11 | `phase="xxx"` 非法 | Tool 层返回明确错误而非崩溃 |
| E12 | 错误 Bearer | `401`，且不计入调用统计 |
| E13 | `/mcp` 之外路径（如 `/foo`） | `404`，不暴露栈信息 |

### 5.4 端到端演练（人工走查脚本）

建议把以下的顺序作为 **Release Gate**：

1. 启动 MCP → 通过 S1–S7；
2. 在 Claw 里注册 server，让 Claw 用自然语言"帮我头脑风暴一下 XX"；
3. Claw 自主按 §4 流程依次调用：`generate_topic_description` → `get_eval_dimensions` → `recommend_agents` → `validate_agents` → `confirm_agents` → `start_brainstorm`；
4. Claw 自主轮询 `get_session_progress`，在 `awaiting_confirmation` 时调用 `confirm_topics`；
5. 完成后调用 `get_brainstorm_details` 并在对话中渲染 3 条以上合并结论；
6. 调用 `stop_session` 清理资源；
7. 在 MCP 运行期间再发一次 `start_brainstorm`，验证 F24；
8. 结束后 `diff -r data/ data.baseline/` 确认 `data/` 未被 MCP 污染。

---

## 6. 功能点清单（供开发同事扩展）

> 新增能力时请同时更新 **本文 §3 表格** 与 **本清单**，并在 §5 补一条对应用例。

### 6.1 已实现

- [x] Streamable HTTP 传输 + `/mcp` 路由（兼容 `/mcp/`）
- [x] Bearer API Key 中间件，`/health` 免鉴权
- [x] 数据目录隔离（`data/mcp/`）
- [x] Session 互斥锁 + 后台任务跟踪
- [x] 非阻塞启动 + 进度轮询 + 主题确认 + 资源清理
- [x] 硬上限防滥用（`max_div_rounds=5`、`max_raw_ideas=100`）
- [x] 16 个 Tool：`start_brainstorm`, `get_session_progress`, `confirm_topics`, `stop_session`, `generate_topic_description`, `get_eval_dimensions`, `save_eval_dimensions`, `generate_eval_dimensions`, `recommend_agents`, `validate_agents`, `confirm_agents`, `generate_warm_start`, `get_brainstorm_details`, `score_knowledge_graph`, `deduplicate_ideas`, `merge_conclusions`
- [x] 3 个 Resource：`brainstorm://agents`, `brainstorm://eval-dimensions`, `brainstorm://graph/{session_id}`
- [x] Agent 维度交叉验证（确保每个标准有 Agent 覆盖）
- [x] 失败时 `get_session_progress` 返回 `status=failed` + error 信息

### 6.2 规划 / 可贡献

- [ ] **增量订阅**：以 Resource Subscribe 或 SSE 推送 KG 实时增量，让 Claw 边跑边渲染节点。
- [ ] **中断 / 恢复**：暴露 `pause_brainstorm` / `resume_brainstorm`，支持长会话切片。
- [ ] **历史会话列表**：新增 `brainstorm://sessions` Resource 与 `list_sessions` Tool。
- [ ] **多 LLM 后端**：在 Tool 参数里加 `llm_backend` 字段，复用 `llm_service` 的 provider 抽象。
- [ ] **多语言结果**：`start_brainstorm` 增加 `locale` 参数，返回对应语种结论。
- [ ] **成本预算**：增加 `max_tokens` / `max_cost_usd` 参数，超出自动停止。
- [ ] **用户级鉴权**：把 `MCP_API_KEY` 升级为按用户 / 按 scope 的 OAuth2 bearer。
- [ ] **观测性**：导出 OpenTelemetry trace，让 Claw 能显示 "已用 X 次 LLM / Y 秒 / Z 元"。
- [ ] **离线 / 只读模式**：新增 `replay_session` Tool，重放历史日志。
- [ ] **MCP Prompts**：把典型对话模板（如"发散 3 轮后做 SWOT"）作为 MCP Prompt 暴露。
- [ ] **安全加固**：请求体大小限制、速率限制、`agent_ids_*` 白名单校验。
- [ ] **客户端 SDK**：提供 Python / TS 封装，让非 Claw 类助手一行接入。

### 6.3 贡献流程（建议）

1. 在 §6.2 的对应项打勾或拆子项；
2. 实现完成后在 §3 加一行新 Tool / Resource 描述；
3. 在 §5 追加 **至少 1 条功能用例 + 1 条边界用例**；
4. 在 `CHANGELOG.md` 同步条目；
5. 跑通 §5.4 端到端演练，再合并。

---

## 7. FAQ

**Q1：Claw 为什么总在中途断开？**  
确保客户端的 MCP tool 超时调到 ≥ 30 分钟。交互式流程中每个 tool 调用是独立的快速请求，但 LLM 编排多步可能需要较长时间。

**Q2：我想用本机 Web 后端那套 Agent 配置，可以吗？**  
可以。MCP 仅重写 `DATA_DIR`，`config/agents_*` 仍然共享。若想完全隔离，把 `backend/config.py` 中 `AGENTS_DIV_DIR` / `AGENTS_CONV_DIR` 在 MCP 启动前指向自定义目录。

**Q3：`get_session_progress` 返回 `awaiting_confirmation` 后怎么办？**  
展示 `topics_for_confirmation` 列表给用户，确认后调用 `confirm_topics(session_id, confirmed=true)` 进入标准轮。如果拒绝，调用 `confirm_topics(session_id, confirmed=false)` 终止流程，然后调用 `stop_session` 清理。

**Q4：为什么必须调用 `stop_session`？**  
`stop_session` 释放 session 锁和清理全局状态。如果不调用，后续 `start_brainstorm` 会返回 `session_busy`。

**Q5：能同时跑多个不同主题吗？**  
不能，`session_manager` 是进程级单例。如需并发，请起多个 MCP 进程并分配不同 `MCP_PORT` / `data/mcp-<n>/`。

**Q6：如何在 Claw 里渲染图谱？**  
调用 `get_brainstorm_details` 拿到 `knowledge_graph.nodes / edges`，用 Claw 的 Markdown 或 Mermaid 渲染即可；建议优先渲染 `type=conclusion` 且 `is_discarded=false` 的节点。

**Q7：`validate_agents` 验证失败后怎么处理？**  
查看 `errors` 字段了解具体问题。常见情况：(1) Agent 的维度不在当前标准中 → 重新 `recommend_agents`；(2) 某些标准没有 Agent 覆盖 → 增加 Agent 数量或重新推荐。

---

## 8. 附录 · 速查卡片

```
启动:   python -m mcp_server.server
健康:   GET  http://<host>:8081/health
端点:   POST http://<host>:8081/mcp   (Streamable HTTP, Bearer; 兼容 /mcp/)
数据:   <repo>/data/mcp/
日志:   <repo>/data/mcp/logs/
图谱:   <repo>/data/mcp/knowledge_graph.json
上限:   max_div_rounds=5, max_raw_ideas=100
Tools:  16 个 (4 执行 + 8 准备 + 4 查询)
```

---

*最后更新：2026-07-03*
