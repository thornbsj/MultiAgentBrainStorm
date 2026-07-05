# AIBrainStorm

<div align="center">

**基于多Agent协作的智能头脑风暴系统**

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Vue-3.5+-brightgreen.svg)](https://vuejs.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2+-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

---

## 项目简介

AIBrainStorm 是一个**多Agent协同头脑风暴系统**，通过AI驱动的智能讨论流程，帮助团队从创意发散到结构化评估，实现高效的知识沉淀与决策支持。

系统采用**两阶段流程**：

- **发散轮（Divergence Phase）**：多个专业Agent自由生成创意观点，AI主持人自动提取并构建知识图谱
- **收敛轮（Convergence Phase）**：按簇批量评估——多Agent讨论、多维度评分、阈值筛选、可复用性提炼与合并

最终产出一张可交互的知识图谱（@antv/g6 渲染），展示从头脑风暴到评估结论的完整演化路径。

### 技术栈

| 层级 | 技术 |
|------|------|
| **后端框架** | FastAPI + Uvicorn |
| **Agent编排** | LangGraph（状态机工作流引擎） |
| **LLM服务** | DashScope（通义千问系列模型） |
| **向量嵌入** | DashScope text-embedding-v2 |
| **前端框架** | Vue 3 + Composition API + Vite |
| **状态管理** | Pinia |
| **图谱可视化** | @antv/g6 |
| **外部集成** | MCP (Model Context Protocol) Server |
| **数据存储** | JSON / JSONL 文件持久化 |

---

## 量化评估：多Agent vs. Baseline

系统同时支持**多Agent模式**和**单Agent Baseline模式**，通过控制变量对比多Agent协作的实际效果。

### 评测指标定义

| 指标 | 全称 | 含义 |
|------|------|------|
| **SD** | Semantic Diversity（全局语义离散度） | 所有观点节点间的平均余弦距离，值越高表示观点覆盖面越广、多样性越强 |
| **ACD** | Average Chain Depth（平均链深度） | 知识图谱中节点的平均层级深度，值越高表示讨论链条越深入、推理层次越丰富 |
| **DC** | Dispute Coefficient（争议系数） | 各评分维度上Agent评分极差的最大值，衡量多Agent间的分歧程度（仅多Agent模式可用） |

### 实验结果

| 指标 | Baseline（单Agent） | 多Agent | 变化 |
|------|:---:|:---:|:---:|
| **SD（语义离散度）** | 0.5205 | 0.5688 | **+9.3%** |
| **ACD（平均链深度）** | 2.0 | 2.6 | **+30.0%** |
| **DC（争议系数）** | — | 可用 | Baseline无法计算 |

**结论**：多Agent模式在观点多样性（SD +9.3%）和讨论深度（ACD +30.0%）上均优于单Agent基线。争议系数（DC）作为多Agent独有指标，量化了不同角色间的评估分歧，为人工决策提供额外参考维度。

---

## 工程能力矩阵

下表诚实呈现本项目在生产级Agent工程各维度的实现状态。

> **状态说明**：`已实现` = 核心功能完整可用；`部分实现` = 有基础能力但缺少关键子特性；`未实现` = 项目当前不涉及

### 一、可靠性（Resilience）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 1 | **重试机制** | 部分实现 | `ToolCallRunner` 实现了**反思式重试**（Reflective Retry）：工具调用失败时将错误反馈给LLM，由LLM在下一轮修正参数重新调用，最多连续失败 `max_tool_retries=3` 次后降级。循环上限 `max_loops=5`。**未实现**：指数退避策略（当前为即时重试）、可恢复/永久性错误分类、全局重试预算控制 |
| 2 | **熔断器** | 未实现 | 无三态熔断器（Closed/Open/Half-Open）机制。LLM服务不可用时直接报错，无自动熔断与恢复探测 |
| 3 | **降级与回退** | 部分实现 | **已实现**：(1) Function Calling 连续失败后降级为无工具纯文本回复；(2) DashScope Embedding API 失败时自动降级为字符重叠相似度计算；(3) WebSocket 单连接发送超时（5s）自动移除。**未实现**：主模型→备用模型切换、跨提供商容灾（OpenAI→Anthropic） |
| 4 | **超时控制** | 部分实现 | **已实现**：LLM调用硬超时 `LLM_TIMEOUT=60s`（可配置）；WebSocket 发送超时 5s；前端 Axios 超时分级（默认10s / Agent生成60s / 技能生成300s）。**未实现**：按操作复杂度动态调整超时阈值 |
| 5 | **并发控制与隔离** | 部分实现 | **已实现**：发散轮所有Agent通过 `asyncio.gather()` 并行调用；文件写入通过 `asyncio.Lock()` 互斥；抽象Agent并行评估。**未实现**：全局并发上限、等待队列、舱壁隔离（不同业务/租户资源隔离） |

### 二、可观测性（Observability）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 6 | **全链路追踪** | 部分实现 | **已实现**：LLM调用日志记录输入/输出、耗时、Token消耗（`llm_calls.jsonl` + `llm_calls.log`）；工具调用日志记录入参/返回值/状态（`tool_calls.jsonl`）；Agent行动日志（`action_log.jsonl`）。**未实现**：Agent决策路径追踪（为什么选择某工具/某路径）、OpenTelemetry 标准集成 |
| 7 | **指标采集** | 部分实现 | **已实现**：每次LLM调用的Token消耗（input/output/cache）；图谱质量三指标（SD/ACD/DC）；前端Token统计面板。**未实现**：QPS、响应时间分位数（P50/P95/P99）、错误率、任务成功率、平均完成步数 |
| 8 | **结构化日志** | 部分实现 | **已实现**：四通道 JSONL 日志（action / rejected_ideas / llm_calls / tool_calls）；控制台带时间戳日志；`RotatingFileHandler`（10MB/文件，3份轮转）；会话级日志偏移量隔离。**未实现**：Trace ID 跨请求关联、API Key 等敏感信息自动脱敏 |

### 三、成本与预算控制（Cost Governance）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 9 | **Token预算管理** | 部分实现 | **已实现**：Token消耗逐次记录与累计统计；DashScope 显式缓存（`cache_control: ephemeral`）降低重复Prompt费用；Embedding 内存缓存避免冗余API调用。**未实现**：单次运行Token上限熔断、多级预算（用户/团队/服务）、预算80%预警 |
| 10 | **循环检测** | 已实现 | **发散轮三重终止条件**：(1) `div_round >= max_div_rounds`（默认3轮）；(2) `kg_node_count >= max_raw_ideas`（默认50个）；(3) `no_new_ideas_streak >= 2`（连续2轮无新观点）。**ToolCallRunner**：`max_loops=5` 防止Function Calling无限循环；`max_tool_retries=3` 后强制降级 |
| 11 | **上下文管理** | 部分实现 | **已实现**：`working_memory_window`（默认3轮，最大10轮）控制纳入Prompt的历史上下文量；ACD指标驱动策略自适应（动态切换"发散"/"深耕"模式）控制每轮观点产出量。**未实现**：上下文窗口接近上限的主动检测、智能上下文压缩/摘要 |

### 四、状态管理与持久化（State Management）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 12 | **断点续传** | 部分实现 | **已实现**：`SnapshotService` 保存完整会话快照（state.json / graph.json / llm_calls.jsonl / action_log.jsonl / meta.json）；支持从快照恢复执行（`BrainstormRunner.resume_and_run()`）；原子文件写入（temp file + `os.replace()`）防崩溃损坏；发散→收敛过渡前自动备份图谱。**未实现**：每步自动持久化（当前为关键节点手动触发）、幂等性保证 |
| 13 | **分层状态管理** | 部分实现 | **已实现**：LangGraph 状态机管理运行时状态（`BrainStormState` TypedDict）；JSON文件持久化知识图谱和会话元数据。**未实现**：短期状态TTL缓存、跨会话长期状态外部数据库存储 |

### 五、安全与权限（Security & Governance）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 14 | **权限管理** | 部分实现 | **已实现**：MCP Server 采用 Bearer Token API Key 认证（`AuthMiddleware`），Health 端点免认证；CORS 可配置来源白名单。**未实现**：工具级调用权限、临时授权与自动回收、操作审计日志 |
| 15 | **输入/输出验证** | 部分实现 | **已实现**：Pydantic 模型强类型校验所有API输入（`SessionConfig` / `AgentMeta`）；路径遍历防护（`..` 攻击和符号链接逃逸检测）；`<thinking>` / `<answer>` XML标签分离防止推理泄露；29处 `except Exception` 已收窄为具体异常类型。**未实现**：LLM输出 JSON Schema 校验与自动纠错、输出内容安全过滤 |

### 六、部署与运维（Deployment & Operations）

| # | 能力 | 状态 | 实现详情 |
|---|------|:---:|----------|
| 16 | **提示词版本管理** | 部分实现 | **已实现**：提示词集中在 `PromptConfig` 类中管理（`backend/prompts.py`），随代码一起Git版本控制。**未实现**：环境标签（dev/staging/prod）、灰度发布 |
| 17 | **混沌工程与故障测试** | 未实现 | 无故障注入框架、无全链路压测工具。当前测试覆盖率约 2.5%（2个测试文件） |
| 18 | **优雅降级与终止** | 部分实现 | **已实现**：CLI调试模式支持逐步暂停/恢复（`debug_step_pause` / `debug_step_resume`）；快照保存支持中断后恢复。**未实现**：一键 Kill Switch、运行时优雅终止并保存状态 |

---

## 核心特性

### 两阶段智能流程

```
发散轮（Divergence）                    收敛轮（Convergence）
┌──────────────────────┐              ┌──────────────────────┐
│  Round 1: 启航发言    │              │  按簇多Agent讨论      │
│  Round 2+: 深耕/拓展  │    ──→       │  多维度评分           │
│  主持人智能提取观点    │   图谱抽象    │  阈值筛选             │
│  语义去重构建知识图谱  │    聚类       │  可复用性提炼         │
│  三重终止条件判定      │              │  语义合并             │
└──────────────────────┘              └──────────────────────┘
```

**发散轮细节**：
- **策略自适应**：系统根据 ACD（平均链深度）动态切换"水平发散"与"垂直深耕"策略
- **深度挖掘**：Round 2+ Agent 可查看当前图谱并选择节点进行深入分析（Function Calling）
- **语义去重**：基于 text-embedding-v2 向量余弦相似度 + 字符重叠降级方案

**收敛轮细节**：
- **按簇评估**：LLM语义聚类后逐簇进行多Agent讨论
- **多维度评分**：Agent 从各自专业维度打分，计算维度均值与极差
- **阈值判定**：评分低于阈值的节点标记为 rejected
- **可复用性抽象**：通过节点提取可复用的通用结论
- **争议系数**：量化Agent间评分分歧，辅助人工决策

### 多Agent协作

- 支持多种专业角色Agent（专家、营销人员、游戏设计师、AI专家、新手用户等）
- 可插拔的技能系统（Markdown 技能文件 + 技能清单）
- AI主持人控制讨论节奏，智能提取观点并维护知识图谱
- 支持通过前端界面智能生成Agent角色与技能文件
- 收敛轮Agent包含专属评估指南（`personal_content.md`）

### 实时知识图谱

- @antv/g6 图视图 + 树状列表双视图可视化
- 节点状态颜色实时反映评估结果（通过/拒绝/待审）
- 图谱质量评分：SD（语义离散度）、ACD（平均链深度）、DC（争议系数）

### 实时通信

- WebSocket 实时推送发言、思考、评分等 20+ 种事件类型
- 心跳保活（30s 间隔）+ 断线自动清理 + 前端 3s 自动重连
- 前端以不同颜色气泡呈现各Agent的交互过程，支持 thinking 推理过程展示

### MCP Server

- 提供 Model Context Protocol 服务端，支持外部AI工具集成
- Bearer Token 认证，20+ 注册工具，3 个数据源
- Streamable HTTP 传输协议

### 开发者工具

- CLI调试工具支持步进式执行、自动模式、输入/输出观察
- 会话快照保存/恢复，支持断点续跑
- 完整的 JSONL 多通道日志系统

---

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+
- DashScope API Key（[阿里云灵积平台](https://dashscope.console.aliyun.com/)）

### 安装步骤

#### 1. 克隆项目

```bash
git clone <repository-url>
cd AIBrainStorm
```

#### 2. 配置后端

```bash
cd backend

python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts.activate   # Windows

pip install -r requirements.txt

cp .env.example .env
# 编辑 .env，填入 DASHSCOPE_API_KEY
```

`.env` 配置示例：
```env
DASHSCOPE_API_KEY=your-api-key-here
DASHSCOPE_MODEL=qwen-plus
DASHSCOPE_EMBEDDING_MODEL=text-embedding-v2
LLM_TIMEOUT=60
BACKEND_PORT=8001
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:3000
WS_HEARTBEAT_INTERVAL=30
ENABLE_EXPLICIT_CACHE=true
```

#### 3. 配置前端

```bash
cd ../frontend
npm install
```

### 启动

```bash
# 终端1：后端
cd backend
uvicorn main:app --reload --port 8001

# 终端2：前端
cd frontend
npm run dev
```

访问 http://localhost:3000 即可使用。

---

## 使用指南

### 基本工作流

1. **创建会话**：输入讨论主题（可自动生成描述与热启动锚点）
2. **配置Agent**：选择/生成参与讨论的Agent角色（发散轮与收敛轮可分别配置）
3. **开始讨论**：系统自动执行发散→收敛两阶段流程
4. **查看结果**：实时观察知识图谱演化，通过评分阈值调整判定标准

### CLI 调试工具

```bash
cd backend
python cli.py --topic "讨论主题"              # 交互式步进
python cli.py --topic "主题" --auto           # 全自动模式
python cli.py --attach                        # 附加到已有会话
python cli.py --watch                         # 观察模式
```

调试命令：`/next` 执行下一节点 | `/input` `/output` 查看LLM交互 | `/graph` 查看图谱 | `/status` 查看状态

---

## 项目结构

```
AIBrainStorm/
├── backend/                    # 后端服务
│   ├── engine/                 # LangGraph 状态机引擎
│   │   ├── graph.py            # 工作流图定义与路由
│   │   ├── state.py            # BrainStormState 状态定义
│   │   ├── context.py          # LLM 上下文构建与工具定义
│   │   ├── eval_context.py     # 评估上下文构建
│   │   └── nodes/              # 节点实现
│   │       ├── diverge.py      # 发散轮节点
│   │       ├── diverge_helpers.py  # 发散辅助函数
│   │       ├── eval.py         # 收敛轮评估节点
│   │       ├── eval_helpers.py # 评估辅助函数
│   │       ├── eval_discuss.py # 讨论与评分
│   │       ├── transition.py   # 阶段过渡节点
│   │       ├── review.py       # 论点审查
│   │       └── utils.py        # 工具函数
│   ├── models/                 # Pydantic 数据模型
│   ├── routers/                # REST API 路由
│   │   ├── session/            # 会话管理（生命周期/控制/快照）
│   │   ├── agents.py           # Agent 管理
│   │   └── config_router.py    # 配置与数据查询
│   ├── services/               # 业务服务层
│   │   ├── llm_service.py      # LLM 调用服务
│   │   ├── brainstorm_runner.py # 运行编排器
│   │   ├── knowledge_graph.py  # 知识图谱 CRUD
│   │   ├── persist_service.py  # 原子持久化服务
│   │   ├── snapshot_service.py # 快照保存/恢复
│   │   ├── conclusion_merger.py # 语义去重合并
│   │   ├── graph_scoring_service.py # 图谱质量评分
│   │   ├── tool_runner.py      # Function Calling 执行器
│   │   └── log_service.py      # 多通道日志服务
│   ├── ws/                     # WebSocket 管理
│   ├── cli/                    # CLI 调试模块
│   ├── loaders/                # 配置加载器
│   ├── config.py               # 应用配置中心
│   ├── prompts.py              # PromptConfig 提示词管理
│   ├── main.py                 # FastAPI 入口
│   └── cli.py                  # CLI 入口
├── frontend/                   # 前端应用（Vue 3）
│   └── src/
│       ├── components/         # Vue 组件（33个）
│       ├── composables/        # 组合式函数
│       ├── stores/             # Pinia 状态管理
│       ├── views/              # 页面视图
│       └── api/                # Axios API 客户端
├── mcp_server/                 # MCP 服务
│   ├── server.py               # 服务端入口
│   ├── auth.py                 # Bearer Token 认证
│   ├── tools/                  # MCP 工具定义
│   └── resources/              # MCP 数据源
├── config/                     # Agent 配置
│   ├── agents_div/             # 发散轮 Agent
│   ├── agents_conv/            # 收敛轮 Agent
│   └── agents_*_baseline/      # Baseline 模式配置
├── data/                       # 运行时数据
│   ├── knowledge_graph.json    # 知识图谱
│   ├── logs/                   # JSONL 日志
│   ├── session_snapshots/      # 会话快照
│   ├── graph_backups/          # 图谱备份
│   └── avatars/                # Agent 头像
└── tests/                      # 测试用例
```

---

## 开发指南

### 添加新 Agent

1. 在 `config/agents_div/` 或 `config/agents_conv/` 下创建 Agent 文件夹
2. 编写 `agent.json`（人格、LLM参数）
3. 在 `skills/` 下添加 Markdown 技能文件 + `skills_manifest.md`

```json
{
  "id": "YourAgent",
  "name": "Agent名称",
  "personality": "人格描述",
  "avatar_url": "/static/avatars/your_agent.png",
  "llm_params": { "temperature": 0.7, "top_p": 0.8 }
}
```

### 扩展功能

- **新增节点**：`backend/engine/nodes/` 实现新节点函数，在 `graph.py` 注册
- **自定义工具**：`backend/engine/context.py` 添加 Function Calling 工具定义
- **修改提示词**：`backend/prompts.py` 的 `PromptConfig` 类中更新模板

---

## 许可证

MIT License - 详见 [LICENSE](LICENSE)
