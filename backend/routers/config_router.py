"""应用数据查询路由（知识图谱、日志）"""
import json
import logging
import os

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel

from config import app_config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/config", tags=["config"])


def _backfill_dimension_min_max(graph_data: dict) -> int:
    """为缺少 dimension_min_max 的已评估节点补算极差（从 per_agent 数据计算）。
    返回补算的节点数量。
    """
    count = 0
    for node in graph_data.get("nodes", []):
        es = node.get("eval_scores")
        if not es:
            continue
        if "dimension_min_max" in es and es["dimension_min_max"]:
            continue
        per_agent = es.get("per_agent")
        if not per_agent:
            continue
        dim_scores: dict = {}
        for _aid, agent_data in per_agent.items():
            for dim_key, score_info in agent_data.items():
                score = score_info.get("score") if isinstance(score_info, dict) else None
                if score is not None:
                    dim_scores.setdefault(dim_key, []).append(score)
        if dim_scores:
            mm = {}
            for dim_key, scores in dim_scores.items():
                mm[dim_key] = {"min": min(scores), "max": max(scores)}
            es["dimension_min_max"] = mm
            count += 1
    return count


@router.get("/graph")
async def get_knowledge_graph():
    """获取当前知识图谱"""
    from services.persist_service import PersistService
    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    graph = await persist.load_graph()
    if graph is None:
        from models.graph_models import KnowledgeGraph
        return KnowledgeGraph().model_dump()
    data = graph.model_dump()
    backfilled = _backfill_dimension_min_max(data)
    if backfilled > 0:
        await persist._write_json(app_config.KNOWLEDGE_GRAPH_PATH, data)
        logger.info(f"[_backfill] 补算 dimension_min_max: {backfilled} 个节点")
    return data


@router.get("/graph/{session_id}")
async def get_session_graph(session_id: str):
    """获取指定会话的完整知识图谱（含 raw_quotes 引用信息）"""
    from routers.session import _session_state
    from services.persist_service import PersistService

    current_session_id = _session_state.get("session_id")
    if current_session_id is None or current_session_id != session_id:
        raise HTTPException(
            status_code=404,
            detail=f"Session '{session_id}' not found or not matching current session",
        )

    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    graph = await persist.load_graph()
    if graph is None:
        from models.graph_models import KnowledgeGraph
        return {
            "session_id": session_id,
            "graph": KnowledgeGraph().model_dump(),
        }
    return {
        "session_id": session_id,
        "graph": graph.model_dump(),
    }


@router.post("/graph/import")
async def import_knowledge_graph(file: UploadFile):
    """上传知识图谱 JSON 文件，替换当前图谱并终止会话"""
    from models.graph_models import KnowledgeGraph
    from services.persist_service import PersistService
    from routers.session import _session_state, cleanup_session_global_state, _pause_event

    if not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="请上传 .json 文件")

    try:
        content = await file.read()
        graph_data = json.loads(content)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="JSON 格式无效")

    if not isinstance(graph_data, dict):
        raise HTTPException(status_code=400, detail="知识图谱必须是一个 JSON 对象")
    if "nodes" not in graph_data or not isinstance(graph_data["nodes"], list):
        raise HTTPException(status_code=400, detail="知识图谱必须包含 'nodes' 数组")
    if "edges" in graph_data and not isinstance(graph_data["edges"], list):
        raise HTTPException(status_code=400, detail="'edges' 必须是数组")

    try:
        KnowledgeGraph(**graph_data)  # 验证结构合法性
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"知识图谱格式无效: {e}")

    # 持久化图谱
    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    _backfill_dimension_min_max(graph_data)
    await persist._write_json(app_config.KNOWLEDGE_GRAPH_PATH, graph_data)

    # 终止当前会话
    old_session_id = _session_state.get("session_id")
    if old_session_id:
        cleanup_session_global_state(old_session_id)
    _session_state["status"] = "idle"
    _session_state["session_id"] = None
    _session_state["config"] = None
    _session_state["current_round"] = 0
    _session_state["phase"] = "divergence"
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _session_state["sorted_topics"] = []
    _pause_event.set()

    node_count = len(graph_data.get("nodes", []))
    edge_count = len(graph_data.get("edges", []))
    return {
        "status": "ok",
        "message": f"已导入知识图谱：{node_count} 个节点，{edge_count} 条边",
        "node_count": node_count,
        "edge_count": edge_count,
    }


@router.get("/logs/actions")
async def get_action_logs(limit: int = 100):
    """获取行动日志（最近N条）"""
    return _read_jsonl(app_config.ACTION_LOG_PATH, limit)


@router.get("/logs/rejected")
async def get_rejected_logs(limit: int = 100):
    """获取否决日志（最近N条）"""
    return _read_jsonl(app_config.REJECTED_LOG_PATH, limit)


@router.get("/logs/llm")
async def get_llm_logs(limit: int = 50, caller: str = ""):
    """获取LLM调用日志（最近N条，可按caller过滤）"""
    records = _read_jsonl(app_config.LLM_LOG_PATH, limit if not caller else 0)
    if caller:
        records = [r for r in records if caller in r.get("caller", "")]
        records = records[-limit:]
    return records


# ──── 知识图谱评分 ────

@router.post("/graph/score")
async def score_knowledge_graph():
    """计算知识图谱质量评分（发散轮语义指标 + 标准轮评估指标）"""
    from services.persist_service import PersistService
    from services.graph_scoring_service import GraphScoringService
    from routers.session import _session_state

    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    graph = await persist.load_graph()

    session_config = _session_state.get("config", {}) or {}
    baseline_mode = session_config.get("baseline_mode", False)

    # 即使图谱为空也返回部分结果（发散轮指标可能可计算）
    scorer = GraphScoringService(embedding_model=app_config.DASHSCOPE_EMBEDDING_MODEL)
    if graph is None or not graph.nodes:
        result = await scorer.score([], baseline_mode=baseline_mode)
    else:
        result = await scorer.score(graph.nodes, baseline_mode=baseline_mode)

    # 附带会话阶段信息，供前端判断是否显示"未完成"警告
    result["session_phase"] = _session_state.get("phase", "idle")
    result["session_status"] = _session_state.get("status", "idle")
    return result


# ──── 评分维度配置管理 ────

@router.get("/eval-dimensions")
async def get_eval_dimensions():
    """获取默认评分维度配置"""
    from services.dimension_service import load_default_dimensions
    dimensions = load_default_dimensions()
    return {
        "dimensions": [d.model_dump() for d in dimensions],
    }


@router.put("/eval-dimensions")
async def save_eval_dimensions(payload: dict):
    """更新默认评分维度配置（持久化到文件）"""
    from services.dimension_service import save_default_dimensions
    from models.session import EvalDimension

    raw_dims = payload.get("dimensions", [])
    if not raw_dims:
        raise HTTPException(status_code=400, detail="dimensions 不能为空")

    try:
        dimensions = [EvalDimension(**d) if isinstance(d, dict) else d for d in raw_dims]
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"维度格式无效: {e}")

    save_default_dimensions(dimensions)
    return {
        "status": "ok",
        "message": f"已保存 {len(dimensions)} 个评分维度",
        "dimensions": [d.model_dump() for d in dimensions],
    }


@router.delete("/eval-dimensions")
async def reset_eval_dimensions():
    """重置评分维度为硬编码默认值"""
    from services.dimension_service import reset_default_dimensions
    dimensions = reset_default_dimensions()
    return {
        "status": "ok",
        "message": "已重置为默认评分维度",
        "dimensions": [d.model_dump() for d in dimensions],
    }


class GenerateDimensionsRequest(BaseModel):
    topic: str
    topic_description: str = ""


@router.post("/eval-dimensions/generate")
async def generate_eval_dimensions(req: GenerateDimensionsRequest):
    """基于主题和已有描述自动生成评分维度"""
    from config import app_config
    from services.llm_service import DashScopeLLMService
    from services.agent_generator_service import AgentGeneratorService

    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
    )
    service = AgentGeneratorService(llm)
    try:
        dimensions = await service.generate_eval_dimensions(
            req.topic, req.topic_description
        )
        return {
            "dimensions": [d.model_dump() for d in dimensions],
        }
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))


def _read_jsonl(path: str, limit: int) -> list:
    if not os.path.exists(path):
        return []
    lines = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    lines.append(json.loads(line))
    except (OSError, IOError, json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning(f"读取 JSONL 文件失败 {path}: {e}")
        return []
    return lines[-limit:]
