"""准备阶段 Tools: 主题描述、评价标准、Agent 管理、热启动"""
import json
import logging
import os

from mcp_server.config import override_data_dir
from mcp_server.tools.helpers import create_llm_service as _create_llm_service

logger = logging.getLogger(__name__)


async def generate_topic_description(topic: str) -> str:
    """根据主题自动生成头脑风暴补充描述。

    Args:
        topic: 头脑风暴主题
    """
    override_data_dir()

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        description = await generator.generate_topic_description(topic)
        return json.dumps({
            "status": "ok",
            "topic": topic,
            "description": description,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] generate_topic_description failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def get_eval_dimensions() -> str:
    """获取当前评价标准列表。"""
    override_data_dir()

    from services.dimension_service import load_default_dimensions

    try:
        dimensions = load_default_dimensions()
        dim_list = [
            d.model_dump() if hasattr(d, "model_dump") else d
            for d in dimensions
        ]
        return json.dumps({
            "status": "ok",
            "dimension_count": len(dim_list),
            "dimensions": dim_list,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] get_eval_dimensions failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def save_eval_dimensions(dimensions_json: str) -> str:
    """保存评价标准列表到配置。

    Args:
        dimensions_json: 评价维度 JSON 数组字符串，每项需包含 key, label, description, threshold (1.0-5.0)
    """
    override_data_dir()

    from services.dimension_service import save_default_dimensions

    try:
        dimensions = json.loads(dimensions_json)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"dimensions_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(dimensions, list):
        return json.dumps({"error": "dimensions_json 必须是 JSON 数组"}, ensure_ascii=False)

    try:
        from models.session import EvalDimension
        dim_models = [
            EvalDimension(**d) if isinstance(d, dict) else d
            for d in dimensions
        ]
        save_default_dimensions(dim_models)
        return json.dumps({
            "status": "ok",
            "message": f"已保存 {len(dimensions)} 个评价维度",
            "dimension_count": len(dimensions),
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] save_eval_dimensions failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def generate_eval_dimensions(
    topic: str,
    topic_description: str = "",
) -> str:
    """根据主题 AI 生成评估维度定义，用于收敛阶段评分。

    生成后需调用 save_eval_dimensions 保存，才能被后续流程使用。

    Args:
        topic: 头脑风暴主题
        topic_description: 主题补充描述
    """
    override_data_dir()

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        dimensions = await generator.generate_eval_dimensions(
            topic=topic,
            topic_description=topic_description,
        )
        dim_list = [
            d.model_dump() if hasattr(d, "model_dump") else d
            for d in dimensions
        ]
        return json.dumps({
            "status": "ok",
            "topic": topic,
            "dimension_count": len(dim_list),
            "dimensions": dim_list,
            "message": "评价维度已生成。请调用 save_eval_dimensions 保存后使用。",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] generate_eval_dimensions failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def recommend_agents(
    topic: str,
    description: str = "",
    phase: str = "div",
    count_min: int = 4,
    count_max: int = 6,
    eval_dimensions: str = "",
) -> str:
    """根据主题 AI 推荐角色候选人列表。

    返回候选列表但不会写入磁盘。确认后需调用 confirm_agents 生成 skills 文件。
    对于标准轮(phase="conv")，建议传入 eval_dimensions 以便 LLM 为每个角色分配评价维度。

    Args:
        topic: 头脑风暴主题
        description: 主题补充描述
        phase: Agent 阶段，"div"(发散) 或 "conv"(收敛/标准轮)
        count_min: 最少生成数量
        count_max: 最多生成数量
        eval_dimensions: 评价维度 JSON 数组字符串（标准轮建议提供，用于维度分配）
    """
    override_data_dir()

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)

        parsed_dims = None
        if eval_dimensions:
            parsed_dims = json.loads(eval_dimensions)

        candidates = await generator.recommend(
            topic=topic,
            description=description,
            phase=phase,
            count_min=count_min,
            count_max=count_max,
            eval_dimensions=parsed_dims,
        )
        return json.dumps({
            "status": "ok",
            "topic": topic,
            "phase": phase,
            "candidate_count": len(candidates),
            "candidates": candidates,
            "message": "候选 Agent 已生成。请确认后调用 confirm_agents 写入磁盘。",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] recommend_agents failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


def _parse_eval_dimension_keys(eval_dimensions_json: str) -> set[str]:
    """从评价维度 JSON 中提取维度 key 集合。"""
    if not eval_dimensions_json:
        return set()
    parsed = json.loads(eval_dimensions_json)
    if not parsed:
        return set()
    return {
        d.get("key", "") if isinstance(d, dict) else getattr(d, "key", "")
        for d in parsed
    }


def _check_agents_dimension_coverage(
    selected_agents: list,
    dim_keys: set[str],
) -> tuple[list[str], list[str]]:
    """检查 Agent 维度覆盖情况，返回 (errors, warnings)。"""
    errors = []
    warnings = []
    covered_dims = set()

    for agent in selected_agents:
        agent_keys = agent.eval_dimension_keys or []
        if dim_keys and agent_keys:
            invalid = [k for k in agent_keys if k not in dim_keys]
            valid = [k for k in agent_keys if k in dim_keys]
            if invalid:
                warnings.append(
                    f"Agent「{agent.name}」包含不在当前标准中的维度: {', '.join(invalid)}"
                )
            if not valid and invalid:
                errors.append(
                    f"Agent「{agent.name}」的所有维度均不在当前标准中"
                )
            covered_dims.update(valid)
        elif agent_keys:
            covered_dims.update(agent_keys)

    uncovered = dim_keys - covered_dims if dim_keys else set()
    if uncovered:
        errors.append(
            f"以下评价标准没有 Agent 覆盖: {', '.join(uncovered)}"
        )

    return errors, warnings


async def validate_agents(
    agent_ids_conv: str,
    eval_dimensions: str = "",
) -> str:
    """验证标准轮 Agent 是否与当前评价标准匹配。

    检查项：
    1. 每个 Agent 的 eval_dimension_keys 是否在当前评价标准中存在
    2. 每个评价标准是否至少有一个 Agent 覆盖

    如果验证失败，建议调用 recommend_agents 重新生成标准轮 Agent。

    Args:
        agent_ids_conv: 标准轮 Agent ID 列表，逗号分隔
        eval_dimensions: 评价维度 JSON 数组字符串
    """
    override_data_dir()

    from loaders.config_loader import load_all_agents
    from config import app_config

    try:
        conv_ids = [x.strip() for x in agent_ids_conv.split(",") if x.strip()]
        if not conv_ids:
            return json.dumps({
                "valid": False,
                "message": "未提供标准轮 Agent ID",
                "errors": ["agent_ids_conv 不能为空"],
            }, ensure_ascii=False, indent=2)

        all_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
        selected = [m for m in all_conv if m.id in conv_ids]

        if not selected:
            return json.dumps({
                "valid": False,
                "message": "未找到匹配的标准轮 Agent",
                "errors": [f"ID {aid} 在配置目录中不存在" for aid in conv_ids],
            }, ensure_ascii=False, indent=2)

        dim_keys = _parse_eval_dimension_keys(eval_dimensions)
        errors, warnings = _check_agents_dimension_coverage(selected, dim_keys)

        is_valid = len(errors) == 0
        result = {
            "valid": is_valid,
            "agent_count": len(selected),
            "errors": errors,
            "warnings": warnings,
        }

        if is_valid:
            result["message"] = f"验证通过：{len(selected)} 个标准轮 Agent 与评价标准匹配"
        else:
            result["message"] = (
                f"验证失败：{len(errors)} 个问题。"
                f"建议调用 recommend_agents(phase='conv', eval_dimensions=...) 重新生成。"
            )

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] validate_agents failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def confirm_agents(
    confirmed_agents: str,
    topic: str,
    description: str = "",
    phase: str = "div",
    eval_dimensions: str = "",
) -> str:
    """将确认的 Agent 写入磁盘，生成 skills 文件。

    这是 recommend_agents 之后的第二步。只有写入磁盘后，Agent 才会在头脑风暴中被使用。

    Args:
        confirmed_agents: 确认的 Agent 候选列表 JSON 字符串，每项需包含 name 和 summary
        topic: 头脑风暴主题
        description: 主题补充描述
        phase: Agent 阶段，"div"(发散) 或 "conv"(收敛/标准轮)
        eval_dimensions: 评价维度 JSON 数组字符串（标准轮建议提供）
    """
    override_data_dir()

    from services.agent_generator_service import AgentGeneratorService

    try:
        agents_list = json.loads(confirmed_agents)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"confirmed_agents 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(agents_list, list):
        return json.dumps({"error": "confirmed_agents 必须是 JSON 数组"}, ensure_ascii=False)

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)

        parsed_dims = None
        if eval_dimensions:
            parsed_dims = json.loads(eval_dimensions)

        result = await generator.generate_skills(
            confirmed_agents=agents_list,
            topic=topic,
            description=description,
            phase=phase,
            eval_dimensions=parsed_dims,
        )
        return json.dumps({
            "status": "ok",
            "phase": phase,
            "result": result,
            "message": f"已生成 {phase} 阶段 Agent skills 文件",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] confirm_agents failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def generate_warm_start(
    topic: str,
    description: str = "",
) -> str:
    """根据主题和描述自动生成热启动思维锚点。

    热启动锚点作为首轮 Agent 的参考基准，可选。
    生成后可作为 start_brainstorm 的 warm_start_anchors 参数传入。

    Args:
        topic: 头脑风暴主题
        description: 主题补充描述
    """
    override_data_dir()

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        anchors = await generator.generate_warm_start(topic, description)
        return json.dumps({
            "status": "ok",
            "topic": topic,
            "warm_start_anchors": anchors,
            "message": "热启动锚点已生成。可作为 start_brainstorm 的 warm_start_anchors 参数传入。",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] generate_warm_start failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)
