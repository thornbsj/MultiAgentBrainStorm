"""准备阶段编排 Tools: 主题、评价标准、Agent、热启动的四步确认流程"""
import json
import logging

from mcp_server.config import override_data_dir
from mcp_server.session_manager import (
    get_preparation_state,
    set_preparation_state,
)
from mcp_server.tools.helpers import create_llm_service as _create_llm_service

logger = logging.getLogger(__name__)


async def prepare_topic(topic: str) -> str:
    """准备头脑风暴主题：自动生成主题描述。

    调用后请将生成的描述展示给用户，让用户选择：
    - 确认：描述可用，进入下一步
    - 重新生成：再次调用此工具获取新版本
    - 留空：不需要描述，直接进入下一步

    Args:
        topic: 头脑风暴主题（必填）
    """
    override_data_dir()
    set_preparation_state("topic", topic)

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        description = await generator.generate_topic_description(topic)

        set_preparation_state("description", description)

        return json.dumps({
            "status": "ok",
            "topic": topic,
            "generated_description": description,
            "next_step": "请将描述展示给用户，让用户选择：确认 / 重新生成（再次调用 prepare_topic）/ 留空（跳过描述）",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] prepare_topic failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def prepare_eval_dimensions(topic: str) -> str:
    """准备评价标准：根据主题自动生成评价维度。

    调用后请将生成的评价标准展示给用户，让用户选择：
    - 确认：保存并使用，进入下一步
    - 重新生成：再次调用此工具获取新版本

    用户不允许手动修改评价标准。

    Args:
        topic: 头脑风暴主题
    """
    override_data_dir()

    prep = get_preparation_state()
    description = prep.get("description", "")

    from services.agent_generator_service import AgentGeneratorService
    from services.dimension_service import save_default_dimensions
    from models.session import EvalDimension

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        dimensions = await generator.generate_eval_dimensions(
            topic=topic,
            topic_description=description,
        )

        dim_list = [
            d.model_dump() if hasattr(d, "model_dump") else d
            for d in dimensions
        ]

        dim_models = [
            EvalDimension(**d) if isinstance(d, dict) else d
            for d in dim_list
        ]
        save_default_dimensions(dim_models)

        set_preparation_state("eval_dimensions", dim_list)

        return json.dumps({
            "status": "ok",
            "topic": topic,
            "dimension_count": len(dim_list),
            "dimensions": dim_list,
            "next_step": "请将评价标准展示给用户，让用户选择：确认 / 重新生成（再次调用 prepare_eval_dimensions）",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] prepare_eval_dimensions failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def _recommend_agents_action(
    generator, topic: str, description: str, eval_dims: list,
) -> str:
    """处理 action='recommend'：生成候选 Agent 列表。"""
    div_candidates = await generator.recommend(
        topic=topic,
        description=description,
        phase="div",
        count_min=4,
        count_max=6,
        eval_dimensions=None,
    )
    conv_candidates = await generator.recommend(
        topic=topic,
        description=description,
        phase="conv",
        count_min=4,
        count_max=6,
        eval_dimensions=eval_dims if eval_dims else None,
    )

    set_preparation_state("div_candidates", div_candidates)
    set_preparation_state("conv_candidates", conv_candidates)

    return json.dumps({
        "status": "ok",
        "topic": topic,
        "divergence_agents": {
            "count": len(div_candidates),
            "candidates": div_candidates,
        },
        "convergence_agents": {
            "count": len(conv_candidates),
            "candidates": conv_candidates,
        },
        "next_step": (
            "请将 Agent 列表展示给用户，让用户选择：确认 / 重新生成（再次调用 prepare_agents(action='recommend')）。"
            "确认后调用 prepare_agents(topic=..., action='confirm', confirmed_agents_div=..., confirmed_agents_conv=...) 写入磁盘。"
        ),
    }, ensure_ascii=False, indent=2)


async def _confirm_agents_action(
    generator,
    topic: str,
    description: str,
    eval_dims: list,
    confirmed_agents_div: str,
    confirmed_agents_conv: str,
) -> str:
    """处理 action='confirm'：将确认的 Agent 候选写入磁盘。"""
    if not confirmed_agents_div or not confirmed_agents_conv:
        return json.dumps({
            "error": "missing_agents",
            "message": "action='confirm' 时必须提供 confirmed_agents_div 和 confirmed_agents_conv",
        }, ensure_ascii=False)

    div_list = json.loads(confirmed_agents_div)
    conv_list = json.loads(confirmed_agents_conv)

    div_result = await generator.generate_skills(
        confirmed_agents=div_list,
        topic=topic,
        description=description,
        phase="div",
        eval_dimensions=None,
    )
    conv_result = await generator.generate_skills(
        confirmed_agents=conv_list,
        topic=topic,
        description=description,
        phase="conv",
        eval_dimensions=eval_dims if eval_dims else None,
    )

    set_preparation_state("agents_confirmed", True)

    return json.dumps({
        "status": "ok",
        "message": "Agent skills 已写入磁盘。可进入下一步（热启动或直接开始头脑风暴）。",
        "div_result": div_result,
        "conv_result": conv_result,
        "next_step": "Agent 已确认。接下来可调用 prepare_warm_start 准备热启动，或直接调用 start_brainstorm 开始头脑风暴。",
    }, ensure_ascii=False, indent=2)


async def prepare_agents(
    topic: str,
    action: str = "recommend",
    confirmed_agents_div: str = "",
    confirmed_agents_conv: str = "",
) -> str:
    """准备 Agent：生成发散轮和标准轮候选 Agent，或确认后写入磁盘。

    流程：
    1. 首次调用 action="recommend"（默认），生成候选 Agent 列表
    2. 展示给用户，让用户选择：确认 / 重新生成
    3. 用户确认后，调用 action="confirm" 写入磁盘

    Args:
        topic: 头脑风暴主题
        action: "recommend"=生成候选列表，"confirm"=将候选写入磁盘
        confirmed_agents_div: action="confirm" 时必填，发散轮 Agent 候选列表 JSON 字符串
        confirmed_agents_conv: action="confirm" 时必填，标准轮 Agent 候选列表 JSON 字符串
    """
    override_data_dir()

    prep = get_preparation_state()
    description = prep.get("description", "")
    eval_dims = prep.get("eval_dimensions", [])

    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)

        if action == "recommend":
            return await _recommend_agents_action(
                generator, topic, description, eval_dims,
            )
        elif action == "confirm":
            return await _confirm_agents_action(
                generator, topic, description, eval_dims,
                confirmed_agents_div, confirmed_agents_conv,
            )
        else:
            return json.dumps({
                "error": "invalid_action",
                "message": f"不支持的 action: {action}，可选值：recommend, confirm",
            }, ensure_ascii=False)

    except json.JSONDecodeError as e:
        return json.dumps({"error": f"JSON 解析失败: {e}"}, ensure_ascii=False)
    except Exception as e:
        logger.error(f"[mcp] prepare_agents failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def _auto_generate_warm_start(topic: str, description: str) -> str:
    """自动生成热启动锚点（LLM 调用）。"""
    from services.agent_generator_service import AgentGeneratorService

    try:
        llm = _create_llm_service()
        generator = AgentGeneratorService(llm)
        anchors = await generator.generate_warm_start(topic, description)

        set_preparation_state("warm_start_anchors", anchors)

        return json.dumps({
            "status": "ok",
            "message": "热启动锚点已自动生成。请将内容展示给用户确认后，调用 start_brainstorm 开始头脑风暴。",
            "warm_start_anchors": anchors,
            "next_step": "请将生成的热启动内容展示给用户确认。确认后调用 start_brainstorm 开始头脑风暴。",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] prepare_warm_start auto_generate failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def prepare_warm_start(
    topic: str,
    action: str = "ask",
    user_text: str = "",
) -> str:
    """准备热启动锚点：让用户选择输入方式。

    流程：
    1. action="ask"（默认）：返回提示信息，让 Agent 问用户选择
    2. 用户选择后：
       - 自己输入：action="user_input", user_text="用户的内容"
       - 自动生成：action="auto_generate"
       - 跳过：action="skip"

    Args:
        topic: 头脑风暴主题
        action: "ask"=返回提示 / "user_input"=使用用户文本 / "auto_generate"=AI 生成 / "skip"=跳过
        user_text: action="user_input" 时必填，用户提供的热启动文本
    """
    override_data_dir()

    prep = get_preparation_state()
    description = prep.get("description", "")

    if action == "ask":
        return json.dumps({
            "status": "ok",
            "topic": topic,
            "options": [
                {"action": "user_input", "description": "用户提供热启动文本"},
                {"action": "auto_generate", "description": "AI 自动生成热启动锚点"},
                {"action": "skip", "description": "不使用热启动"},
            ],
            "next_step": "请询问用户：要提供热启动内容吗？可选择：自己输入 / 自动生成 / 跳过。",
        }, ensure_ascii=False, indent=2)

    elif action == "user_input":
        if not user_text:
            return json.dumps({
                "error": "missing_text",
                "message": "action='user_input' 时必须提供 user_text",
            }, ensure_ascii=False)

        set_preparation_state("warm_start_anchors", user_text)

        return json.dumps({
            "status": "ok",
            "message": "热启动锚点已设置（用户输入）。可以调用 start_brainstorm 开始头脑风暴。",
            "warm_start_anchors": user_text,
        }, ensure_ascii=False, indent=2)

    elif action == "auto_generate":
        return await _auto_generate_warm_start(topic, description)

    elif action == "skip":
        set_preparation_state("warm_start_anchors", "")

        return json.dumps({
            "status": "ok",
            "message": "已跳过热启动。可以调用 start_brainstorm 开始头脑风暴。",
        }, ensure_ascii=False, indent=2)

    else:
        return json.dumps({
            "error": "invalid_action",
            "message": f"不支持的 action: {action}，可选值：ask, user_input, auto_generate, skip",
        }, ensure_ascii=False)
