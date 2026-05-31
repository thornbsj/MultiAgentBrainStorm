"""应用数据查询路由（知识图谱、日志）"""
import json
import os

from fastapi import APIRouter, HTTPException, UploadFile

from config import app_config

router = APIRouter(prefix="/api/config", tags=["config"])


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
    return graph.model_dump()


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
        KnowledgeGraph(**graph_data)  # 验证结构合法性
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="JSON 格式无效")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"知识图谱格式无效: {e}")

    # 持久化图谱
    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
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
    _session_state["final_verdicts"] = []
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


@router.get("/verdicts")
async def get_verdicts():
    """获取最终决议结果"""
    from routers.session import _session_state
    final_verdicts = _session_state.get("final_verdicts", [])
    return {
        "session_id": _session_state.get("session_id"),
        "phase": _session_state.get("phase", "divergence"),
        "final_verdicts": final_verdicts,
    }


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
    except Exception as e:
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
    except Exception:
        return []
    return lines[-limit:]
