# AIBrainStorm

<div align="center">

**基于多Agent协作的智能头脑风暴系统**

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.95+-green.svg)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Vue-3.3+-brightgreen.svg)](https://vuejs.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.1+-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

## 📖 项目简介

AIBrainStorm 是一个创新的**多Agent协同头脑风暴系统**，通过AI驱动的智能讨论流程，帮助团队从创意发散到结构化评估，实现高效的知识沉淀与决策支持。

### ✨ 核心特性

- **🎯 两阶段智能流程**
  - **发散轮（Divergence Phase）**：多Agent自由生成创意观点，自动构建知识图谱
  - **收敛轮（Convergence Phase）**：围绕每个论点进行深度讨论、评分与抽象化
  
- **🤖 多Agent协作系统**
  - 支持多种专业角色Agent（专家、营销人员、游戏设计师等）
  - 可插拔的技能系统，Agent可根据需要调用专业技能框架
  - AI主持人控制讨论节奏，确保流程有序推进

- **🕸️ 实时知识图谱**
  - 使用 @antv/g6 可视化展示讨论中的概念关系
  - 自动语义去重，避免信息冗余
  - 新增节点高亮闪烁，实时更新讨论脉络

- **⚡ 实时通信**
  - WebSocket 实时推送发言、思考、投票等状态变化
  - 前端以不同颜色气泡呈现各Agent的交互过程

- **🔧 开发者友好**
  - CLI调试工具支持步进式执行
  - 完整的日志记录与事件回放
  - 模块化设计，易于扩展新的Agent角色

## 🏗️ 技术架构

```mermaid
graph TB
    subgraph "前端层"
        Vue["Vue 3 + Vite"]
        G6["@antv/g6 图谱可视化"]
        Pinia["Pinia 状态管理"]
    end
    
    subgraph "后端层"
        FastAPI["FastAPI REST/WebSocket"]
        LangGraph["LangGraph 状态机引擎"]
        LLM["DashScope LLM服务"]
    end
    
    subgraph "数据层"
        KG["知识图谱持久化"]
        Logs["JSONL日志系统"]
        Config["Agent配置文件"]
    end
    
    Vue --> FastAPI
    G6 --> Vue
    Pinia --> Vue
    FastAPI --> LangGraph
    LangGraph --> LLM
    LangGraph --> KG
    LangGraph --> Logs
```

### 技术栈

**后端**
- **Web框架**: FastAPI + Uvicorn
- **Agent编排**: LangGraph（基于状态机的工作流引擎）
- **LLM服务**: DashScope（通义千问系列模型）
- **向量嵌入**: DashScope text-embedding-v2
- **实时通信**: WebSocket
- **日志系统**: JSONL格式事件日志

**前端**
- **框架**: Vue 3 + Composition API
- **构建工具**: Vite
- **状态管理**: Pinia
- **路由**: Vue Router
- **HTTP客户端**: Axios
- **图谱可视化**: @antv/g6
- **Markdown渲染**: markdown-it

## 🚀 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+
- DashScope API Key（阿里云灵积平台）

### 安装步骤

#### 1. 克隆项目

```bash
git clone https://github.com/your-username/AIBrainStorm.git
cd AIBrainStorm
```

#### 2. 配置后端

```bash
# 进入后端目录
cd backend

# 创建虚拟环境（推荐）
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或
venv\Scripts\activate     # Windows

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env 文件，填入你的 DASHSCOPE_API_KEY
```

`.env` 文件示例：
```env
DASHSCOPE_API_KEY=your-api-key-here
DASHSCOPE_MODEL=qwen-plus
DASHSCOPE_EMBEDDING_MODEL=text-embedding-v2
LLM_TIMEOUT=60
```

#### 3. 配置前端

```bash
# 进入前端目录
cd ../frontend

# 安装依赖
npm install
```

### 运行应用

#### 启动后端服务

```bash
cd backend
uvicorn main:app --reload --port 8000
```

#### 启动前端开发服务器

```bash
cd frontend
npm run dev
```

访问 http://localhost:5173 即可使用应用。

## 💡 使用指南

### 基本工作流程

1. **创建会话**：在前端界面输入讨论主题
2. **选择Agent**：配置参与讨论的Agent角色（发散轮和收敛轮可分别配置）
3. **开始讨论**：系统自动进入两阶段流程
   - **发散轮**：Agent自由提出观点，构建初始知识图谱
   - **收敛轮**：对每个观点进行深度讨论、评分和抽象化
4. **查看结果**：实时观察知识图谱演化和讨论记录

### Agent配置

系统提供多种预设Agent角色：

- **Expert（专家）**：从专业领域视角评估可行性与风险
- **Marketer（营销人员）**：关注市场机会与商业模式
- **Gamer（游戏设计师）**：注重用户体验与情感曲线
- **AIExpert（AI专家）**：评估技术实现与集成成本
- **Noob（新手用户）**：代表普通用户的直观感受

每个Agent都配备专属技能文件（Markdown格式），作为其专业思考框架。

### CLI调试工具

后端提供强大的CLI调试工具，支持逐步执行和状态观察：

```bash
cd backend
python cli.py --topic "你的讨论主题"
```

支持的命令：
- `/next` - 执行下一个节点
- `/state` - 查看当前状态
- `/graph` - 查看知识图谱
- `/events` - 查看事件历史
- `/help` - 显示帮助信息

## 📁 项目结构

```
AIBrainStorm/
├── backend/                 # 后端服务
│   ├── engine/             # LangGraph状态机引擎
│   │   ├── graph.py        # 工作流图定义
│   │   ├── nodes.py        # 节点实现
│   │   └── state.py        # 状态定义
│   ├── models/             # 数据模型
│   ├── routers/            # REST API路由
│   ├── services/           # 业务服务层
│   │   ├── llm_service.py  # LLM调用服务
│   │   ├── knowledge_graph.py  # 知识图谱服务
│   │   └── ...
│   ├── ws/                 # WebSocket管理
│   ├── cli.py              # CLI调试工具
│   ├── config.py           # 配置中心
│   └── main.py             # 应用入口
├── frontend/               # 前端应用
│   ├── src/
│   │   ├── components/     # Vue组件
│   │   ├── composables/    # 组合式函数
│   │   ├── stores/         # Pinia状态管理
│   │   ├── views/          # 页面视图
│   │   └── api/            # API客户端
│   └── package.json
└── config/                 # Agent配置示例（仅供参考）
    ├── agents_div/         # 发散轮Agent示例
    └── agents_conv/        # 收敛轮Agent示例
```

> **注意**：`config/` 文件夹仅作为Agent配置的参考示例，实际使用时可根据需求自定义Agent角色和技能。

## 🔧 开发指南

### 添加新Agent

1. 在 `config/agents_div/` 或 `config/agents_conv/` 目录下创建Agent文件夹
2. 创建 `agent.json` 配置文件，定义Agent人格和LLM参数
3. 在 `skills/` 目录下添加技能文件（Markdown格式）
4. 创建 `skills_manifest.md` 技能清单

示例 `agent.json`：
```json
{
  "id": "YourAgent",
  "name": "你的Agent名称",
  "personality": "Agent的人格描述",
  "avatar_url": "/static/avatars/your_agent.png",
  "llm_params": {
    "temperature": 0.7,
    "top_p": 0.8
  }
}
```

### 扩展现有功能

- **新增节点类型**：在 `backend/engine/nodes.py` 中实现新节点
- **自定义工具**：在 `backend/engine/context.py` 中添加Function Calling工具
- **修改提示词**：在 `backend/config.py` 的 `PromptConfig` 中更新模板

## 📊 性能考虑

- **LLM调用优化**：通过超时配置和异步调用避免阻塞
- **图谱规模控制**：发散轮设置最大轮次和节点数阈值
- **WebSocket广播**：断线清理与超时保护，避免广播风暴
- **前端增量更新**：仅在收到事件时刷新UI，减少全量渲染

## 🐛 故障排查

### 常见问题

**Q: 后端启动报错 "DASHSCOPE_API_KEY未设置"**
```bash
# 检查 backend/.env 文件是否存在且包含有效的API Key
cat backend/.env
```

**Q: 前端无法连接后端**
```bash
# 确认后端在8000端口运行
curl http://localhost:8000/health

# 检查Vite代理配置（frontend/vite.config.js）
```

**Q: WebSocket连接失败**
- 检查浏览器控制台错误信息
- 确认后端WebSocket端点可达
- 验证CORS配置是否正确

**Q: 依赖安装失败**
```bash
# 使用国内镜像源
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
npm install --registry=https://registry.npmmirror.com
```

更多问题请参考 [部署与环境配置文档](docs/SOP-01-部署与环境配置.md)。

## 📄 许可证

本项目采用 MIT 许可证 - 详见 [LICENSE](LICENSE) 文件。

---

<div align="center">

如有问题或建议，欢迎提 [Issue](https://github.com/your-username/AIBrainStorm/issues)

</div>