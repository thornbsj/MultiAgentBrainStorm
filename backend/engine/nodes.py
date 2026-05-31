"""
LangGraph各阶段节点实现。
每个节点函数通过工厂函数注入依赖（llm_service, ws_hub, kg_service, log_service, persist_service, cfg），
返回可作为LangGraph节点的异步函数。

三阶段流程：
  - 发散轮（divergence）
  - 标准轮/收敛（convergence）
  - 完成（done）— 直接进入 session_done
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
import html

from config import prompt_config
from engine.context import (
    build_diverge_speak_context,
    build_diverge_system_prompt_for_tool_after,
    build_eval_dedup_host_context,
    build_eval_dedup_vote_context,
    build_eval_structured_discuss_context,
    build_eval_scoring_context,
    build_eval_abstract_context,
    build_eval_host_merge_context,
    build_host_summarize_context,
    build_tools,
    build_scoring_tools,
    build_dedup_vote_tools,
    build_verdict_vote_context,
    make_scoring_tool_executor,
    make_dedup_vote_tool_executor,
    make_skill_tool_executor,
)
from engine.state import BrainStormState
from models.agent import AgentState, LLMParams
from models.graph_models import KnowledgeGraph
from models.session import (
    FinalVerdict,
    ProposedConclusion,
    SessionConfig,
    Speech,
    VerdictVote,
)

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat()


def _parse_agents_div(state: BrainStormState) -> List[AgentState]:
    """解析发散轮 Agent"""
    return [AgentState(**a) for a in state["agents_div"]]


def _parse_agents_conv(state: BrainStormState) -> List[AgentState]:
    """解析标准轮 Agent（也用于裁决投票）"""
    return [AgentState(**a) for a in state["agents_conv"]]


def _parse_config(state: BrainStormState) -> SessionConfig:
    return SessionConfig(**state["config"])


def _parse_graph(state: BrainStormState) -> KnowledgeGraph:
    return KnowledgeGraph(**state["knowledge_graph"])


def _parse_speeches(state: BrainStormState) -> List[Speech]:
    return [Speech(**s) for s in state["current_speeches"]]


def _safe_parse_json(text: str) -> Optional[dict]:
    """安全解析JSON，支持被包裹在markdown代码块中的JSON"""
    text = text.strip()
    # 去除 markdown 代码块
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 尝试包裹为对象
    try:
        return json.loads("{" + text + "}")
    except json.JSONDecodeError:
        pass
    return None


def _build_host_quotes_text(node) -> str:
    """从 GraphNode.host_quotes 组装论点详情文本，空时回退到 node.description"""
    if node.host_quotes:
        quotes = []
        for hq in node.host_quotes:
            agent = hq.agent_id if hasattr(hq, 'agent_id') else hq.get('agent_id', '')
            text = hq.quote if hasattr(hq, 'quote') else hq.get('quote', '')
            if text:
                quotes.append(f"  - {agent}: \"{text}\"")
        if quotes:
            return "\n".join(quotes)
    return node.description or ""


async def _debug_step_gate(state: BrainStormState, ws_hub, get_step_event, label: str) -> None:
    """调试模式暂停闸：若 config.debug_mode 为 True，广播暂停并等待用户点击下一步。"""
    config_data = state.get("config", {})
    debug_mode = False
    if isinstance(config_data, dict):
        debug_mode = bool(config_data.get("debug_mode", False))
    if not debug_mode:
        return
    if get_step_event is None:
        return

    session_id = state.get("session_id", "")
    phase = state.get("phase", "")

    # 保存当前完整的 LangGraph 状态到全局缓存，供快照保存使用
    from routers.session import update_graph_state
    update_graph_state(session_id, dict(state))

    await ws_hub.broadcast({
        "type": "debug_step_pause",
        "data": {
            "session_id": session_id,
            "label": label,
            "phase": phase,
        },
    })

    try:
        event = get_step_event(session_id)
        event.clear()
        await event.wait()
        event.clear()
    except Exception as exc:
        logger.warning(f"_debug_step_gate wait failed for {session_id}: {exc}")

    await ws_hub.broadcast({
        "type": "debug_step_resume",
        "data": {"session_id": session_id, "label": label},
    })


# ════════════════════════════════════════════════════════════════════════════
# 1. phase_router 节点
# ════════════════════════════════════════════════════════════════════════════

def make_phase_router_node(ws_hub):
    """入口节点：初始化 phase（如未设置默认 divergence），广播 phase_change 事件"""

    async def phase_router(state: BrainStormState) -> Dict[str, Any]:
        phase = state.get("phase", "divergence")
        if not phase:
            phase = "divergence"
        await ws_hub.broadcast_phase_change(phase)
        return {"phase": phase}

    return phase_router


# ════════════════════════════════════════════════════════════════════════════
# 1.5 init_root_nodes 节点（根节点LLM自动生成）
# ════════════════════════════════════════════════════════════════════════════

def make_init_root_nodes_node(llm_service, kg_service, ws_hub, cfg):
    """会话初始化时，直接将用户主题作为种子节点（不再调用LLM拆解）"""

    async def init_root_nodes(state: BrainStormState) -> Dict[str, Any]:
        topic = state.get("topic", "")

        # 只在首次进入发散轮时执行（div_round == 0 且 sorted_topics 为空）
        if state.get("div_round", 0) > 0 or len(state.get("sorted_topics", [])) > 0:
            return {}

        root_id = "topic_root"

        # 广播根节点创建事件
        await ws_hub.broadcast_node_created(
            node_id=root_id,
            label=topic,
            parent_ids=[],
            created_by="system",
            description=f"头脑风暴主题：{topic}",
            node_type="topic"
        )

        # 直接将用户输入的主题作为种子节点
        new_topics = [{"id": root_id, "label": topic, "created_at": ""}]

        return {"sorted_topics": new_topics}

    return init_root_nodes


# ════════════════════════════════════════════════════════════════════════════
# 2. 发散轮节点
# ════════════════════════════════════════════════════════════════════════════

def make_diverge_round_start_node(ws_hub):
    """发散轮回合开始：递增 div_round，广播 round_start 事件。
    如果发散轮终止条件已满足（快照恢复场景），直接设置 phase=convergence 跳过。"""

    async def diverge_round_start(state: BrainStormState) -> Dict[str, Any]:
        config_data = state.get("config", {})
        max_div_rounds = config_data.get("max_div_rounds", 3)
        max_raw_ideas = config_data.get("max_raw_ideas", 20)

        div_round = state.get("div_round", 0)
        kg_node_count = state.get("kg_node_count", 0)
        no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

        should_stop = (
            div_round >= max_div_rounds
            or kg_node_count >= max_raw_ideas
            or no_new_ideas_streak >= 2
        )
        if should_stop:
            logger.info(
                f"[diverge_round_start] Termination condition already met "
                f"(div_round={div_round}, kg_nodes={kg_node_count}, streak={no_new_ideas_streak}), "
                f"skipping to convergence"
            )
            return {"phase": "convergence"}

        div_round = div_round + 1
        await ws_hub.broadcast({
            "type": "round_start",
            "data": {"mode": "divergence", "div_round": div_round, "round": div_round},
        })
        return {"div_round": div_round}

    return diverge_round_start


def make_diverge_agent_speak_node(llm_service, ws_hub, log_service, cfg, kg_service=None):
    """发散轮Agent发言节点：并行调用所有Agent的LLM，解析JSON，广播发言。
    发言内容仅暂存到 state["current_speeches"]，不写入知识图谱。"""

    async def diverge_speak(state: BrainStormState) -> Dict[str, Any]:
        agents = _parse_agents_div(state)
        config = _parse_config(state)
        div_round = state.get("div_round", 1)
        topic = state["topic"]

        # 所有发散轮 Agent 均参与
        participants = agents

        # 核心方向摘要（Host上一轮生成的高层次抽象）
        core_topics_summary = state.get("core_topics_summary", "")
        if not core_topics_summary:
            core_topics_summary = "（暂无）"

        # 构建最近N轮发言记录XML
        from config import AppConfig
        history_window = AppConfig.DIVERGE_SPEECH_HISTORY_WINDOW
        speech_history = state.get("diverge_speech_history", [])
        recent_rounds = speech_history[-history_window:] if speech_history else []

        recent_speeches_xml = ""
        if recent_rounds:
            xml_parts = []
            for round_idx, round_speeches in enumerate(recent_rounds):
                # 计算实际轮次编号
                actual_round = div_round - len(recent_rounds) + round_idx
                utterances = []
                for s in round_speeches:
                    agent_name = html.escape(s.get('agent_name', s.get('agent_id', '?')), quote=True)
                    content = html.escape(s.get('content', ''))
                    utterances.append(f'  <utterance agent="{agent_name}">{content}</utterance>')
                xml_parts.append(
                    f'<round id="diverge_round_{actual_round}">\n' + '\n'.join(utterances) + '\n</round>'
                )
            recent_speeches_xml = "\n".join(xml_parts)
        else:
            # 冷启动：如果有热启动思维锚点，作为基准样例提供给Agent
            warm_anchors = state.get("warm_start_anchors", "")
            if warm_anchors:
                recent_speeches_xml = f"\uff08暂无历史发言，以下为用户提供的思维锚点作为参考基准，但请不要直接复述这些内容，而是以此为起点进行独立思考）\n{warm_anchors}"
            else:
                recent_speeches_xml = "（暂无）"

        tools = build_tools()

        async def call_agent(agent: AgentState) -> Optional[Dict[str, Any]]:
            try:
                topic_description = state.get("topic_description", "")

                # 构建完整系统提示词（含 skills），仅用于首次调用
                system_lines = [
                    prompt_config.PERSONA_TEMPLATE.format(
                        name=agent.name, personality=agent.personality
                    ),
                ]
                if agent.skills_manifest:
                    system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent.skills_manifest))
                    system_lines.append(prompt_config.SKILLS_TOOL_INSTRUCTION)
                if topic_description:
                    system_lines.append(f"【主题描述】{topic_description}")
                system_lines.append(prompt_config.DIVERGE_RULES)

                # 初始消息：user 指令 + system（含 skills）
                user_instruction = prompt_config.diverge_speak_instruction.format(
                    topic=topic,
                    core_topics_summary=core_topics_summary,
                    recent_speeches_xml=recent_speeches_xml,
                )
                initial_messages = [
                    {"role": "user", "content": user_instruction},
                    {"role": "system", "content": "\n".join(system_lines)},
                ]

                # 工具调用后注入的系统提示词（不含 skills）
                system_prompt_after_tools = build_diverge_system_prompt_for_tool_after(
                    topic_description, agent
                )

                tool_executor = make_skill_tool_executor(agent.agent_dir)
                content = await llm_service.chat_with_tools(
                    initial_messages, agent.llm_params, tools, tool_executor,
                    caller=f"diverge_speak:{agent.id}",
                    system_prompt_after_tools=system_prompt_after_tools,
                )

                # 广播发言
                await ws_hub.broadcast({
                    "type": "agent_action",
                    "data": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "avatar": agent.avatar_url,
                        "action": "speak",
                        "content": content,
                        "round": div_round,
                        "timestamp": _now(),
                    },
                })
                await log_service.log_action(agent.id, "diverge_speak", content, div_round)

                return {"idea": content, "agent_id": agent.id}
            except Exception as e:
                logger.error(f"diverge_speak failed for {agent.id}: {e}")
                return None

        results = await asyncio.gather(*[call_agent(a) for a in participants])
        new_ideas = [r for r in results if r is not None]

        # 将新论点存入 current_speeches 用于后续去重
        new_speeches = []
        for r in new_ideas:
            sp = Speech(
                agent_id=r["agent_id"],
                agent_name=next((a.name for a in agents if a.id == r["agent_id"]), ""),
                content=r["idea"],
                round=div_round,
                timestamp=_now(),
            )
            new_speeches.append(sp.model_dump())

        # 将本轮发言追加到历史记录
        speech_history = list(state.get("diverge_speech_history", []))
        speech_history.append(new_speeches)

        return {
            "current_speeches": state.get("current_speeches", []) + new_speeches,
            "diverge_speech_history": speech_history,
        }

    return diverge_speak


def make_diverge_host_extract_node(llm_service, kg_service, ws_hub, log_service, merger, cfg):
    """主持人分析Agent发言，通过add_node工具提炼核心观点到知识图谱"""

    async def diverge_host_extract(state: BrainStormState) -> Dict[str, Any]:
        current_speeches = state.get("current_speeches", [])
        if not current_speeches:
            return {}

        div_round = state.get("div_round", 1)
        session_id = state.get("session_id", "")
        turn_id = f"diverge_round_{div_round}"

        # 广播主持人正在提炼的中间状态
        await ws_hub.broadcast_host_extracting(session_id)

        # 1. 格式化Agent发言为XML格式
        utterances = []
        for s in current_speeches:
            agent = html.escape(s.get('agent_name', s.get('agent_id', '?')), quote=True)
            content = html.escape(s.get('content', ''))
            utterances.append(f'  <utterance agent="{agent}">{content}</utterance>')

        formatted_speeches = '<round id="{}">\n'.format(turn_id) + '\n'.join(utterances) + '\n</round>'

        # 2. 获取当前知识图谱摘要（已有节点列表）
        kg_summary = kg_service.summarize()
        existing_nodes = [
            {"id": n.id, "label": n.label}
            for n in kg_service.get_graph().nodes
        ]
        nodes_list = "\n".join(
            f"  - {n['label']}" for n in existing_nodes
        ) if existing_nodes else "（暂无节点）"

        # 3. 构建主持人prompt（使用config中的host_extract_instruction）
        topic = state.get("topic", "")
        topic_description = state.get("topic_description", "")

        # 3.1 收集拥有赦免权（jump_thinking=True）的发散轮 Agent
        amnesty_agents_list: List[str] = []
        try:
            for a in state.get("agents_div", []):
                if a.get("jump_thinking") or a.get("JumpThinking"):
                    amnesty_agents_list.append(a.get("name") or a.get("id", ""))
        except Exception as e:
            logger.warning(f"collect amnesty agents failed: {e}")

        if amnesty_agents_list:
            jump_thinking_block = cfg.JUMP_THINKING_AMNESTY_BLOCK.format(
                amnesty_agents="、".join(a for a in amnesty_agents_list if a)
            )
        else:
            jump_thinking_block = ""

        host_system = cfg.host_extract_instruction.format(
            topic=topic,
            topic_description=topic_description,
            existing_nodes=nodes_list,
            jump_thinking_block=jump_thinking_block,
        )
        host_user = cfg.HOST_EXTRACT_USER_TEMPLATE.format(
            formatted_speeches=formatted_speeches,
        )

        # 4. 构建工具列表和执行器
        from engine.context import build_host_tools, make_add_node_executor
        tools = build_host_tools()
        add_node_executor = make_add_node_executor(
            kg_service, merger, ws_hub, turn_id=turn_id,
            current_speeches=current_speeches,
        )

        # 5. 使用 ToolCallRunner 执行工具调用循环
        from services.tool_runner import ToolCallRunner
        host_params = LLMParams(temperature=0.3, top_p=0.9)
        messages = [
            {"role": "user", "content": host_user},
            {"role": "system", "content": host_system},
        ]

        graph_changes = []

        # 包装 add_node_executor 为 ToolCallRunner 所需的 (tool_name, args) -> str 格式
        async def host_tool_executor(tool_name: str, args: dict) -> str:
            result = await add_node_executor(args)
            graph_changes.append({"tool_name": tool_name, "result": result})
            await log_service.append_tool_call_log(
                tool_name=tool_name,
                input_params=args,
                output_result=result,
                caller="host",
                session_id=state.get("session_id", ""),
            )
            return json.dumps(result, ensure_ascii=False) if isinstance(result, dict) else str(result)

        try:
            runner = ToolCallRunner(llm_service=llm_service, max_loops=3, max_tool_retries=3)
            content = await runner.run(
                messages=messages,
                params=host_params,
                tools=tools,
                tool_executor=host_tool_executor,
                caller="diverge_host_extract",
            )
        except Exception as e:
            logger.error(f"diverge_host_extract LLM call failed: {e}")

        # 6. 记录日志
        if graph_changes:
            await log_service.log_action(
                "host", "diverge_host_extract",
                f"提炼了{len(graph_changes)}个观点到知识图谱",
                div_round,
            )

        # 7. 广播主持人提炼完成
        await ws_hub.broadcast_host_extract_done(session_id, node_count=len(graph_changes))

        # 8. 广播主持人动作
        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "host_extract",
                "round": div_round,
                "nodes_added": len(graph_changes),
            },
        })

        # 9. 生成核心方向摘要（供下一轮Agent参考）
        core_summary = state.get("core_topics_summary", "")
        # 计算当前图谱非根节点数（用于 max_raw_ideas 终止条件）
        updated_nodes = kg_service.get_graph().nodes
        kg_node_count = len([n for n in updated_nodes if n.type != "topic"])
        try:
            nodes_text = "\n".join(
                f"- {n.label}" for n in updated_nodes if n.type != "topic"
            )
            if nodes_text:
                summary_messages = [
                    {"role": "user", "content": cfg.HOST_CORE_TOPICS_SUMMARY_INSTRUCTION.format(
                        existing_nodes=nodes_text
                    )},
                ]
                summary_params = LLMParams(temperature=0.3, top_p=0.9)
                core_summary = await llm_service.chat(
                    summary_messages, summary_params,
                    caller="host_core_topics_summary",
                )
        except Exception as e:
            logger.error(f"core topics summary generation failed: {e}")

        return {"core_topics_summary": core_summary, "kg_node_count": kg_node_count}

    return diverge_host_extract


def make_diverge_dedup_node(llm_service, cfg, merger):
    """发散轮去重节点：对本轮新论点进行语义去重"""

    async def diverge_dedup(state: BrainStormState) -> Dict[str, Any]:
        current_speeches = state.get("current_speeches", [])
        sorted_topics = list(state.get("sorted_topics", []))
        div_round = state.get("div_round", 1)
        config = _parse_config(state)
        threshold = config.conclusion_similarity_threshold

        # 获取本轮新发言内容
        new_ideas = [s.get("content", "") for s in current_speeches if s.get("content")]

        if not new_ideas:
            return {
                "no_new_ideas_streak": state.get("no_new_ideas_streak", 0) + 1,
                "current_speeches": [],
            }

        # 已有论点label集合（用于判断是否为新论点）
        existing_labels = set()
        for t in sorted_topics:
            if isinstance(t, dict):
                existing_labels.add(t.get("label", ""))
            else:
                existing_labels.add(str(t))

        # 构建ProposedConclusion用于合并
        proposed = []
        for i, idea in enumerate(new_ideas):
            proposed.append(ProposedConclusion(
                agent_id=current_speeches[i].get("agent_id", f"agent_{i}"),
                agent_name=current_speeches[i].get("agent_name", ""),
                text=idea,
                round=div_round,
            ))

        # 语义去重
        merged = await merger.merge_async(proposed, threshold=threshold)

        # 过滤掉与已有论点重复的
        added_count = 0
        for m in merged:
            if m.text not in existing_labels:
                topic_entry = {
                    "id": f"topic_{uuid.uuid4().hex[:8]}",
                    "label": m.text,
                    "source_agents": m.source_agent_ids,
                    "div_round": div_round,
                    "created_at": _now(),
                }
                sorted_topics.append(topic_entry)
                added_count += 1

        no_new_ideas_streak = 0 if added_count > 0 else state.get("no_new_ideas_streak", 0) + 1

        return {
            "sorted_topics": sorted_topics,
            "no_new_ideas_streak": no_new_ideas_streak,
            "current_speeches": [],  # 重置
        }

    return diverge_dedup


def make_diverge_round_end_node(ws_hub=None, get_step_event=None):
    """发散轮回合结束：更新 streak 计数，route_diverge_end 负责路由决策"""

    async def diverge_round_end(state: BrainStormState) -> Dict[str, Any]:
        config_data = state.get("config", {})
        max_div_rounds = config_data.get("max_div_rounds", 3)
        max_raw_ideas = config_data.get("max_raw_ideas", 20)

        div_round = state.get("div_round", 0)
        kg_node_count = state.get("kg_node_count", 0)
        no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

        should_stop = (
            div_round >= max_div_rounds
            or kg_node_count >= max_raw_ideas
            or no_new_ideas_streak >= 2
        )

        # 调试模式下每个发散轮结束后暂停
        if ws_hub is not None:
            await _debug_step_gate(
                state, ws_hub, get_step_event,
                label=f"diverge_round_{div_round}",
            )

        if should_stop:
            return {"phase": "convergence"}
        return {}

    return diverge_round_end


# ════════════════════════════════════════════════════════════════════════════
# 2.5 diverge_graph_abstract 节点（发散轮→标准轮图谱归纳合并）
# ════════════════════════════════════════════════════════════════════════════

def make_diverge_graph_abstract_node(llm_service, kg_service, persist_service, ws_hub, merger, cfg):
    """发散轮结束后，将图谱中的细粒度节点进行语义聚类合并，生成标准轮用的精简图谱。
    Host通过调用 merge_cluster 工具逐组归纳，同时备份原始发散轮图谱到本地文件。"""

    async def diverge_graph_abstract(state: BrainStormState) -> Dict[str, Any]:
        from config import AppConfig
        from models.graph_models import GraphEdge, GraphNode, RawQuote

        session_id = state.get("session_id", "")
        graph = kg_service.get_graph()

        # 1. 备份发散轮图谱
        import os
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"diverge_graph_{session_id}_{timestamp}.json"
        backup_path = os.path.join(AppConfig.GRAPH_BACKUPS_DIR, backup_filename)
        try:
            os.makedirs(AppConfig.GRAPH_BACKUPS_DIR, exist_ok=True)
            await persist_service._write_json(backup_path, graph.model_dump())
            logger.info(f"Diverge graph backed up to: {backup_path}")
        except Exception as e:
            logger.error(f"Failed to backup diverge graph: {e}")

        # 2. 收集非topic节点
        non_topic_nodes = [n for n in graph.nodes if n.type != "topic"]
        if not non_topic_nodes:
            return {}

        # 3. 定义 merge_cluster 工具
        merge_cluster_tool = [
            {
                "type": "function",
                "function": {
                    "name": "merge_cluster",
                    "description": "将一组语义相近的节点归纳为一个更抽象的主题节点",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "abstract_label": {
                                "type": "string",
                                "description": "归纳后的抽象主题标签，不超过20字"
                            },
                            "member_node_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "属于该组的成员节点ID列表"
                            }
                        },
                        "required": ["abstract_label", "member_node_ids"]
                    }
                }
            }
        ]

        # 4. 构建prompt并进行工具调用循环
        nodes_list = "\n".join(
            f"  - [{n.id}]{n.label}" for n in non_topic_nodes
        )
        topic = state.get("topic", "")
        topic_description = state.get("topic_description", "")
        messages = [
            {"role": "user", "content": cfg.HOST_GRAPH_ABSTRACT_INSTRUCTION.format(
                topic=topic,
                topic_description=topic_description,
                existing_nodes=nodes_list
            )},
        ]
        host_params = LLMParams(temperature=0.3, top_p=0.9)

        clusters = []  # 收集所有 merge_cluster 调用结果
        # 构建有效节点ID集合，用于校验LLM传入的ID
        valid_node_ids = {n.id for n in non_topic_nodes}

        # 定义 merge_cluster 工具执行器
        async def merge_cluster_executor(tool_name: str, args: dict) -> str:
            abstract_label = args.get("abstract_label", "")
            member_ids = args.get("member_node_ids", [])
            if not abstract_label or not member_ids:
                return json.dumps(
                    {"status": "error", "message": "缺少必要参数: abstract_label 或 member_node_ids"},
                    ensure_ascii=False,
                )

            # 校验所有 member_node_ids 是否真实存在于图谱中
            invalid_ids = [mid for mid in member_ids if mid not in valid_node_ids]
            if invalid_ids:
                available_list = ", ".join(sorted(valid_node_ids))
                return json.dumps(
                    {
                        "status": "error",
                        "message": (
                            f"以下节点ID不存在: {invalid_ids}。"
                            f"请仅使用以下有效节点ID: [{available_list}]"
                        ),
                    },
                    ensure_ascii=False,
                )

            clusters.append({
                "abstract_label": abstract_label,
                "member_node_ids": member_ids,
            })
            return json.dumps({"status": "ok", "message": f"已归纳: {abstract_label}"}, ensure_ascii=False)

        try:
            from services.tool_runner import ToolCallRunner
            runner = ToolCallRunner(llm_service=llm_service, max_loops=10, max_tool_retries=3)
            content = await runner.run(
                messages=messages,
                params=host_params,
                tools=merge_cluster_tool,
                tool_executor=merge_cluster_executor,
                caller="diverge_graph_abstract",
            )
        except Exception as e:
            logger.error(f"diverge_graph_abstract LLM call failed: {e}")

        # 5. 降级策略：如果没有收集到任何聚类，保留原有节点
        if not clusters:
            logger.warning("Graph abstraction: no clusters produced, keeping original nodes")
            new_sorted_topics = []
            for n in non_topic_nodes:
                new_sorted_topics.append({
                    "id": n.id,
                    "label": n.label,
                    "source_agents": [n.created_by],
                    "div_round": 0,
                    "created_at": n.created_at,
                })
            return {"sorted_topics": new_sorted_topics}

        # 6. 向上聚类：保留所有原始节点，创建抽象父节点，原节点挂为子元素
        node_map = {n.id: n for n in graph.nodes}

        # 复制所有现有节点和边作为基础
        new_nodes: List[GraphNode] = [n.model_copy() for n in graph.nodes]
        new_edges: List[GraphEdge] = [e.model_copy() for e in graph.edges]

        # 找到topic_root并清除其children_ids（将重建）
        topic_root_idx = None
        for i, n in enumerate(new_nodes):
            if n.type == "topic":
                topic_root_idx = i
                break

        # 记录被聚类的成员节点ID（用于从topic_root的children中移除）
        all_clustered_member_ids = set()
        for cluster in clusters:
            all_clustered_member_ids.update(cluster.get("member_node_ids", []))

        # 从topic_root的children_ids中移除被聚类的成员
        if topic_root_idx is not None:
            new_nodes[topic_root_idx].children_ids = [
                cid for cid in new_nodes[topic_root_idx].children_ids
                if cid not in all_clustered_member_ids
            ]

        # 移除 topic_root -> member 的旧边
        new_edges = [
            e for e in new_edges
            if not (e.source == "topic_root" and e.target in all_clustered_member_ids)
        ]

        # 过滤每个聚类中的后代节点：若成员A是成员B的祖先，则B不应作为聚类的直接子节点
        def _get_all_descendants(node_id, visited=None):
            if visited is None:
                visited = set()
            if node_id in visited:
                return set()
            visited.add(node_id)
            node = node_map.get(node_id)
            if not node:
                return set()
            descendants = set()
            for child_id in node.children_ids:
                descendants.add(child_id)
                descendants.update(_get_all_descendants(child_id, visited))
            return descendants

        for cluster in clusters:
            mids = cluster["member_node_ids"]
            member_set = set(mids)
            all_descendants = set()
            for mid in mids:
                all_descendants.update(_get_all_descendants(mid))
            cluster["member_node_ids"] = [mid for mid in mids if mid not in (all_descendants & member_set)]

        for cluster in clusters:
            abstract_label = cluster["abstract_label"]
            member_ids = cluster["member_node_ids"]

            # 创建抽象聚类父节点
            cluster_node_id = f"node_{uuid.uuid4().hex[:8]}"
            source_agents = set()
            for mid in member_ids:
                member = node_map.get(mid)
                if member:
                    source_agents.add(member.created_by)

            cluster_node = GraphNode(
                id=cluster_node_id,
                type="subtopic",
                label=abstract_label,
                description=f"归纳自{len(member_ids)}个发散轮观点",
                created_at=datetime.now().isoformat(),
                content_type="summary",
                parent_ids=["topic_root"],
                children_ids=list(member_ids),
                created_by="host",
                status="active",
            )
            new_nodes.append(cluster_node)

            # topic_root -> cluster_node 边
            new_edges.append(GraphEdge(
                source="topic_root",
                target=cluster_node_id,
                relation="has_subtopic",
            ))
            if topic_root_idx is not None:
                new_nodes[topic_root_idx].children_ids.append(cluster_node_id)

            # 将成员节点的parent_ids改为指向聚类节点
            for n in new_nodes:
                if n.id in member_ids:
                    n.parent_ids = [cluster_node_id]

            # 添加 cluster_node -> member 边
            for mid in member_ids:
                new_edges.append(GraphEdge(
                    source=cluster_node_id,
                    target=mid,
                    relation="has_subtopic",
                ))

        # 7. 替换图谱
        new_graph = KnowledgeGraph(nodes=new_nodes, edges=new_edges)
        kg_service.set_graph(new_graph)
        await persist_service.save_graph(new_graph)

        # 8. 广播图谱更新事件
        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "graph_abstracted",
                "clusters_count": len(clusters),
                "backup_path": backup_filename,
            },
        })

        # 9. 收集所有非 topic 节点作为标准轮遍历列表
        new_sorted_topics = []
        for n in new_nodes:
            if n.type == "topic":
                continue
            new_sorted_topics.append({
                "id": n.id,
                "label": n.label,
                "source_agents": [n.created_by],
                "div_round": 0,
                "created_at": n.created_at if isinstance(n.created_at, str) else n.created_at.isoformat() if n.created_at else "",
            })

        return {
            "knowledge_graph": new_graph.model_dump(),
            "sorted_topics": new_sorted_topics,
        }

    return diverge_graph_abstract


# ════════════════════════════════════════════════════════════════════════════
# 3. sort_topics 节点
# ════════════════════════════════════════════════════════════════════════════

def make_sort_topics_node():
    """对 sorted_topics 按图谱深度排序，初始化收敛阶段"""

    async def sort_topics(state: BrainStormState) -> Dict[str, Any]:
        topics = list(state.get("sorted_topics", []))
        config = state.get("config", {})
        traversal_order = config.get("eval_traversal_order", "bottom_up")
        graph_data = state.get("knowledge_graph", {})
        
        # 计算节点深度的辅助函数
        def calculate_node_depth(node_id: str, nodes_dict: dict, memo: dict = None) -> int:
            """计算节点在图谱中的深度（topic_root=0）"""
            if memo is None:
                memo = {}
            if node_id in memo:
                return memo[node_id]
            
            node = nodes_dict.get(node_id)
            if not node:
                return 0
            
            parent_ids = node.get("parent_ids", [])
            if not parent_ids:
                memo[node_id] = 0
                return 0
            
            max_parent_depth = max(
                calculate_node_depth(pid, nodes_dict, memo)
                for pid in parent_ids
            )
            depth = max_parent_depth + 1
            memo[node_id] = depth
            return depth
        
        # 构建节点映射
        nodes_dict = {n["id"]: n for n in graph_data.get("nodes", [])}
        depth_memo = {}
        
        # 计算每个论点的深度
        for topic in topics:
            if isinstance(topic, dict):
                topic["depth"] = calculate_node_depth(topic.get("id", ""), nodes_dict, depth_memo)
        
        # 根据遍历顺序排序
        # bottom_up(从下往上)=叶子节点先=深度降序，top_down(从上往下)=父节点先=深度升序
        reverse_order = traversal_order == "bottom_up"  # bottom_up=True → reverse=True(深度降序)
        topics.sort(key=lambda t: (t.get("depth", 0) if isinstance(t, dict) else 0, t.get("created_at", "") if isinstance(t, dict) else ""), reverse=reverse_order)
        
        logger.info(f"sort_topics: 遍历顺序={traversal_order} ({'从下往上(叶→父)' if reverse_order else '从上往下(父→叶)'})")
        
        return {
            "sorted_topics": topics,
            "current_macro_index": 0,
            "phase": "convergence",
        }

    return sort_topics


# ════════════════════════════════════════════════════════════════════════════
# 3.5 review_topics 节点（用户审查论点）
# ════════════════════════════════════════════════════════════════════════════

def make_review_topics_node(ws_hub, get_confirm_event, get_confirmed_topics):
    """创建用户审查论点节点 — 发散轮结束后暂停等待用户确认"""

    async def review_topics(state: BrainStormState) -> Dict[str, Any]:
        session_id = state.get("session_id", "")

        # 1. 从 state 获取已排序的论点列表
        sorted_topics = state.get("sorted_topics", [])

        # 2. 构建论点详情列表用于前端展示
        topics_for_review = []
        for t in sorted_topics:
            if isinstance(t, dict):
                topics_for_review.append({
                    "id": t.get("id", ""),
                    "label": t.get("label", ""),
                    "source_agents": t.get("source_agents", []),
                    "div_round": t.get("div_round", 0),
                })
            else:
                topics_for_review.append({
                    "id": str(t),
                    "label": str(t),
                    "source_agents": [],
                    "div_round": 0,
                })

        # 3. 广播 topics_review 事件
        await ws_hub.broadcast_topics_review(session_id, topics_for_review)

        # 4. 设置等待状态，保存完整状态到全局缓存
        from routers.session import update_graph_state
        state_with_waiting = dict(state)
        state_with_waiting["waiting_for_confirmation"] = True
        update_graph_state(session_id, state_with_waiting)

        # 5. 获取 asyncio.Event 并等待用户确认
        # 注意：快照恢复时，confirm_event 已在 resume_from_snapshot 中预创建
        event = get_confirm_event(session_id)
        event.clear()  # 重置事件（如果是新创建的事件，clear 无影响）
        await event.wait()  # 暂停直到用户确认

        # 6. 读取用户确认/编辑后的论点（从 confirmed_topics_store 获取，而非 state）
        confirmed_data = get_confirmed_topics(session_id)
        if isinstance(confirmed_data, dict):
            confirmed = confirmed_data.get("topics", [])
            conv_guidance = confirmed_data.get("conv_guidance", "")
        elif isinstance(confirmed_data, list):
            # 兼容旧版本（直接返回 list）
            confirmed = confirmed_data
            conv_guidance = ""
        else:
            confirmed = []
            conv_guidance = ""

        # 防护：如果 confirmed 为空但原始论点非空，回退使用原始论点
        # （可能因用户中断导致 confirmed_topics_store 为空）
        if not confirmed and sorted_topics:
            logger.warning(
                f"[review_topics] confirmed_topics_store 为空，回退使用原始 sorted_topics "
                f"({len(sorted_topics)} 个论点)"
            )
            confirmed = sorted_topics

        # 7. 构建状态更新
        updates = {
            "waiting_for_confirmation": False,
            "confirmed_topics": [],
        }

        if confirmed:
            # 用户编辑过论点列表，用确认后的列表替换
            updates["sorted_topics"] = confirmed

        if conv_guidance:
            # 将指导语写入 config，供后续标准轮节点使用
            config_data = dict(state.get("config", {}))
            config_data["conv_guidance"] = conv_guidance
            updates["config"] = config_data
            logger.info(f"[review_topics] conv_guidance 已写入 state: {conv_guidance[:50]}...")

        return updates

    return review_topics

# ════════════════════════════════════════════════════════════════════════════
# 4.5 节点评估阶段（替换旧收敛阶段）
# ════════════════════════════════════════════════════════════════════════════

def make_eval_init_node(kg_service, ws_hub):
    """评估初始化：从知识图谱构建待评估节点队列，按策略排序"""

    async def eval_init(state: BrainStormState) -> Dict[str, Any]:
        config = _parse_config(state)
        graph = _parse_graph(state)
        strategy = config.eval_traversal_order  # "top_down" | "bottom_up"

        # 如果队列已有值，说明已初始化过（快照恢复场景），保留进度
        existing_queue = state.get("eval_node_queue", [])
        existing_index = state.get("eval_current_node_index", 0)
        existing_discussed = state.get("eval_discussed_nodes", [])
        if existing_queue:
            logger.info(
                f"[eval_init] Queue already initialized ({len(existing_queue)} nodes, "
                f"index={existing_index}), skipping rebuild"
            )
            return {
                "eval_node_queue": existing_queue,
                "eval_current_node_index": existing_index,
                "eval_discussed_nodes": existing_discussed,
            }

        # 获取所有非topic节点；排除 host 在发散轮提炼的概括节点（host_quotes 非空）
        # 标准轮只评估 Agent 直接产生的论点
        non_topic_nodes = [
            n for n in graph.nodes
            if n.type != "topic" and not getattr(n, "host_quotes", None)
        ]
        if not non_topic_nodes:
            return {"eval_node_queue": [], "eval_current_node_index": 0, "eval_discussed_nodes": []}

        node_map = {n.id: n for n in graph.nodes}

        from collections import deque
        visited = set()
        bfs_order = []
        queue_bfs = deque(["topic_root"])
        visited.add("topic_root")

        while queue_bfs:
            nid = queue_bfs.popleft()
            node = node_map.get(nid)
            if not node:
                continue
            if getattr(node, "created_by", "None") != "host":
                bfs_order.append(node)
            for child_id in node.children_ids:
                if child_id not in visited:
                    visited.add(child_id)
                    queue_bfs.append(child_id)

        bfs_ids = {n.id for n in bfs_order}
        # for n in non_topic_nodes:
        #     if n.id not in bfs_ids:
        #         bfs_order.append(n)

        if strategy == "bottom_up":
            bfs_order.reverse()

        sorted_nodes = bfs_order

        queue = [n.id for n in sorted_nodes]

        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_init",
                "strategy": strategy,
                "node_count": len(queue),
            },
        })

        return {
            "eval_node_queue": queue,
            "eval_current_node_index": 0,
            "eval_discussed_nodes": [],  # 初始化已讨论节点池
        }

    return eval_init


def make_eval_node_start_node(ws_hub):
    """评估节点开始：重置当前节点的评估状态，广播节点信息"""

    async def eval_node_start(state: BrainStormState) -> Dict[str, Any]:
        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)

        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        graph = _parse_graph(state)
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        # 标记为处理中
        node.eval_status = "pending"

        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_node_start",
                "node_id": node_id,
                "node_label": node.label,
                "is_discarded": node.is_discarded,
                "node_index": idx + 1,
                "total_nodes": len(queue),
            },
        })

        return {
            "eval_current_round": 0,
            "eval_speeches": [],
            "eval_voted_agent_ids": [],
            "eval_dedup_host_result": {},
            "eval_dedup_votes": [],
            "eval_dedup_voted_agent_ids": [],
            "eval_scores": [],
            "eval_agent_abstractions": [],
            "eval_threshold_result": {},
            "_dedup_skip": False,
        }

    return eval_node_start


def make_eval_next_node_node(ws_hub, get_step_event=None):
    """评估下一个节点：递增索引，将当前节点加入已讨论池，决定继续或结束会话"""

    async def eval_next_node(state: BrainStormState) -> Dict[str, Any]:
        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)

        # 将当前节点加入已讨论节点池
        discussed_nodes = list(state.get("eval_discussed_nodes", []))
        if idx < len(queue):
            node_id = queue[idx]
            graph = _parse_graph(state)
            node = next((n for n in graph.nodes if n.id == node_id), None)
            if node:
                discussed_nodes.append({
                    "node_id": node.id,
                    "label": node.label,
                    "description": node.description,
                })

        next_idx = idx + 1
        updates: Dict[str, Any] = {
            "eval_current_node_index": next_idx,
            "eval_discussed_nodes": discussed_nodes,
        }

        if next_idx >= len(queue):
            # 全部评估完成，直接结束
            updates["phase"] = "done"
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_complete",
                    "total_evaluated": len(queue),
                },
            })
            # 调试模式下，所有节点评估完成后暂停
            if get_step_event is not None:
                await _debug_step_gate(
                    state, ws_hub, get_step_event,
                    label="eval_all_nodes_complete",
                )
        else:
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_progress",
                    "current": next_idx + 1,
                    "total": len(queue),
                },
            })
            # 调试模式下，每个节点评估完成后暂停
            if get_step_event is not None:
                await _debug_step_gate(
                    state, ws_hub, get_step_event,
                    label=f"eval_node_{idx + 1}/{len(queue)}",
                )

        return updates

    return eval_next_node


# ════════════════════════════════════════════════════════════════════════════
# 4.6 新标准轮评估流程节点
# ════════════════════════════════════════════════════════════════════════════

def make_eval_dedup_check_node(llm_service, ws_hub, cfg):
    """步骤1：去重检查 - 主持人判断当前节点是否与已讨论节点池重复"""

    async def eval_dedup_check(state: BrainStormState) -> Dict[str, Any]:
        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        graph = _parse_graph(state)
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        discussed_nodes = state.get("eval_discussed_nodes", [])

        # 如果已讨论节点池为空，直接进入结构化讨论
        if not discussed_nodes:
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_dedup_skip",
                    "node_id": node_id,
                    "reason": "已讨论节点池为空，跳过",
                },
            })
            return {"eval_dedup_host_result": {"is_duplicate": False}}

        # 主持人LLM判断
        host_quotes_text = _build_host_quotes_text(node)
        messages = build_eval_dedup_host_context(
            node_label=node.label,
            host_quotes_text=host_quotes_text,
            discussed_nodes=discussed_nodes,
            cfg=cfg,
        )
        host_params = LLMParams(temperature=0.2, top_p=0.9)

        try:
            content = await llm_service.chat(
                messages, host_params, caller=f"eval_dedup_check:{node_id}",
            )
            parsed = _safe_parse_json(content)
            if parsed:
                is_dup = parsed.get("is_duplicate", False)
                dup_node_id = parsed.get("duplicate_of_node_id")
                reason = parsed.get("reason", "")

                result = {
                    "is_duplicate": is_dup,
                    "duplicate_of_node_id": dup_node_id,
                    "reason": reason,
                }

                await ws_hub.broadcast({
                    "type": "system_message",
                    "data": {
                        "action": "eval_dedup_host_result",
                        "node_id": node_id,
                        "is_duplicate": is_dup,
                        "reason": reason[:100],
                    },
                })
                return {"eval_dedup_host_result": result}
        except Exception as e:
            logger.error(f"eval_dedup_check LLM failed for {node_id}: {e}", exc_info=True)

        return {"eval_dedup_host_result": {"is_duplicate": False}}

    return eval_dedup_check


def make_eval_dedup_vote_node(llm_service, ws_hub, log_service, cfg):
    """步骤1.2：去重投票 - 所有Agent投票复核主持人标记的重复节点"""

    async def eval_dedup_vote(state: BrainStormState) -> Dict[str, Any]:
        agents = _parse_agents_conv(state)
        graph = _parse_graph(state)

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        host_result = state.get("eval_dedup_host_result", {})
        if not host_result.get("is_duplicate", False):
            return {}

        dup_node_id = host_result.get("duplicate_of_node_id", "")
        dup_node = next((n for n in graph.nodes if n.id == dup_node_id), None)
        dup_label = dup_node.label if dup_node else dup_node_id

        vote_collector: List[dict] = []

        async def call_agent(agent: AgentState) -> Dict[str, Any]:
            try:
                host_quotes_text = _build_host_quotes_text(node)
                messages = build_eval_dedup_vote_context(
                    node_label=node.label,
                    host_quotes_text=host_quotes_text,
                    host_duplicate_node_label=dup_label,
                    host_reason=host_result.get("reason", ""),
                    agent_state=agent,
                    cfg=cfg,
                )
                dedup_tools = build_dedup_vote_tools()
                tool_executor = make_dedup_vote_tool_executor(
                    agent_dir=agent.agent_dir or "",
                    vote_collector=vote_collector,
                    node_id=node_id,
                    agent_id=agent.id,
                    agent_name=agent.name,
                    timestamp_fn=_now,
                )
                content = await llm_service.chat_with_tools(
                    messages, agent.llm_params, dedup_tools, tool_executor,
                    caller=f"eval_dedup_vote:{agent.id}:{node_id}",
                )

                # 广播投票动作
                agent_votes = [v for v in vote_collector if v["agent_id"] == agent.id]
                for vote_record in agent_votes:
                    await ws_hub.broadcast({
                        "type": "agent_action",
                        "data": {
                            "agent_id": agent.id,
                            "agent_name": agent.name,
                            "avatar": agent.avatar_url,
                            "action": "dedup_vote",
                            "content": f"去重投票：{vote_record['vote']} - {vote_record.get('reason', '')[:50]}",
                            "round": 0,
                            "timestamp": vote_record["timestamp"],
                        },
                    })

                return {"speech": content, "votes": agent_votes}
            except Exception as e:
                logger.error(f"eval_dedup_vote failed for {agent.id}: {e}")
                return {"speech": f"[去重投票失败: {e}]", "votes": []}

        results = await asyncio.gather(*[call_agent(a) for a in agents])

        all_votes = []
        speeches = []
        for r in results:
            speeches.append({
                "agent_id": "",
                "agent_name": "",
                "content": r["speech"],
                "round": 0,
                "timestamp": _now(),
            })
            all_votes.extend(r["votes"])

        # 计算重复票比例
        total_voters = len(agents)
        dup_votes = sum(1 for v in all_votes if v.get("vote") == "duplicate")
        dup_ratio = dup_votes / total_voters if total_voters > 0 else 0

        config = _parse_config(state)
        threshold = config.eval_dedup_vote_threshold

        voted_ids = [v["agent_id"] for v in all_votes]

        if dup_ratio >= threshold:
            # 确认重复，标记节点
            for n in graph.nodes:
                if n.id == node_id:
                    n.is_discarded = True
                    n.duplicate_of = dup_node_id
                    break

            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_dedup_confirmed",
                    "node_id": node_id,
                    "dup_ratio": round(dup_ratio, 2),
                    "threshold": threshold,
                    "duplicate_of": dup_node_id,
                },
            })
            return {
                "eval_dedup_votes": all_votes,
                "eval_dedup_voted_agent_ids": voted_ids,
                "eval_speeches": speeches,
                "knowledge_graph": graph.model_dump(),
                "_dedup_skip": True,  # 标记跳过后续步骤
            }
        else:
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_dedup_not_confirmed",
                    "node_id": node_id,
                    "dup_ratio": round(dup_ratio, 2),
                    "threshold": threshold,
                },
            })
            return {
                "eval_dedup_votes": all_votes,
                "eval_dedup_voted_agent_ids": voted_ids,
                "eval_speeches": speeches,
                "_dedup_skip": False,
            }

    return eval_dedup_vote


def make_eval_structured_discuss_node(llm_service, ws_hub, log_service, cfg):
    """步骤2：结构化讨论（ReAct模式，单轮并行）"""

    async def eval_structured_discuss(state: BrainStormState) -> Dict[str, Any]:
        from config import parse_thinking_answer
        
        agents = _parse_agents_conv(state)
        graph = _parse_graph(state)

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        # 快照恢复：如果已有讨论发言，跳过重复讨论
        existing_speeches = state.get("eval_speeches", [])
        if existing_speeches:
            logger.info(
                f"[eval_structured_discuss] Skipping — {len(existing_speeches)} speeches "
                f"already exist for node {node_id}"
            )
            return {}

        # 收集已有发言，使用XML格式（仿照发散轮）
        existing_speeches = state.get("eval_speeches", [])
        if existing_speeches:
            speech_xml_parts = []
            for s in existing_speeches:
                agent_name = s.get('agent_name', '?')
                content = s.get('content', '')
                # 只展示 answer 部分给其他 Agent
                _, answer = parse_thinking_answer(content)
                speech_xml_parts.append(f'<speech agent="{agent_name}">{answer}</speech>')
            other_speeches = "\n".join(speech_xml_parts)
        else:
            other_speeches = "（暂无发言，请从你自身视角开始分析）"

        async def call_agent(agent: AgentState) -> Dict[str, Any]:
            try:
                config = _parse_config(state)
                conv_guidance = getattr(config, 'conv_guidance', '')
                dimensions = getattr(config, 'eval_dimensions', [])
                
                host_quotes_text = _build_host_quotes_text(node)
                messages = build_eval_structured_discuss_context(
                    node_label=node.label,
                    host_quotes_text=host_quotes_text,
                    other_speeches=other_speeches,
                    agent_state=agent,
                    cfg=cfg,
                    dimensions=dimensions,
                    conv_guidance=conv_guidance,
                )
                tools = build_tools()  # 仅read_skill
                tool_executor = make_skill_tool_executor(agent.agent_dir or "")
                content = await llm_service.chat_with_tools(
                    messages, agent.llm_params, tools, tool_executor,
                    caller=f"eval_structured_discuss:{agent.id}:{node_id}",
                )

                # 解析 thinking 和 answer
                thinking, answer = parse_thinking_answer(content)
                
                # 调试日志：确认 thinking 被正确解析
                if thinking:
                    logger.info(f"[DEBUG] Agent {agent.id} thinking length: {len(thinking)}, preview: {thinking[:50]}...")
                else:
                    logger.warning(f"[DEBUG] Agent {agent.id} thinking is EMPTY! Full content: {content[:200]}")

                await ws_hub.broadcast({
                    "type": "agent_action",
                    "data": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "avatar": agent.avatar_url,
                        "action": "eval_structured_discuss",
                        "content": answer,  # 只广播 answer 部分
                        "thinking": thinking if thinking else "",  # 额外广播 thinking 供前端展示
                        "round": 0,
                        "timestamp": _now(),
                    },
                })
                await log_service.log_action(agent.id, "eval_structured_discuss", answer[:100], 0)

                return {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "content": content,  # 保存完整内容（含 thinking 和 answer）
                    "answer": answer,     # 单独保存 answer 部分
                    "thinking": thinking, # 单独保存 thinking 部分
                    "round": 0,
                    "timestamp": _now(),
                }
            except Exception as e:
                logger.error(f"eval_structured_discuss failed for {agent.id}: {e}")
                return {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "content": f"[讨论失败: {e}]",
                    "answer": f"[讨论失败: {e}]",
                    "thinking": "",
                    "round": 0,
                    "timestamp": _now(),
                }

        results = await asyncio.gather(*[call_agent(a) for a in agents])

        return {
            "eval_speeches": state.get("eval_speeches", []) + results,
        }

    return eval_structured_discuss


def make_eval_scoring_node(llm_service, ws_hub, log_service, cfg):
    """步骤3：独立评分（ReAct + Function Calling）"""

    async def eval_scoring(state: BrainStormState) -> Dict[str, Any]:
        from config import parse_thinking_answer
        
        agents = _parse_agents_conv(state)
        graph = _parse_graph(state)

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        # 快照恢复：如果已有当前节点的评分，跳过重复评分
        existing_scores = [s for s in state.get("eval_scores", []) if s.get("node_id") == node_id]
        if existing_scores:
            logger.info(
                f"[eval_scoring] Skipping — {len(existing_scores)} scores "
                f"already exist for node {node_id}"
            )
            return {}

        # 讨论记录作为评分上下文，使用XML格式（仿照发散轮）
        existing_speeches = state.get("eval_speeches", [])
        if existing_speeches:
            speech_xml_parts = []
            for s in existing_speeches:
                agent_name = s.get('agent_name', '?')
                content = s.get('content', '')
                # 只展示 answer 部分
                _, answer = parse_thinking_answer(content)
                speech_xml_parts.append(f'<speech agent="{agent_name}">{answer}</speech>')
            discussion_speeches = "\n".join(speech_xml_parts)
        else:
            discussion_speeches = "（无讨论记录）"

        score_collector: List[dict] = []

        async def call_agent(agent: AgentState) -> Dict[str, Any]:
            try:
                config = _parse_config(state)
                conv_guidance = getattr(config, 'conv_guidance', '')
                dimensions = getattr(config, 'eval_dimensions', [])
                
                host_quotes_text = _build_host_quotes_text(node)
                messages = build_eval_scoring_context(
                    node_label=node.label,
                    host_quotes_text=host_quotes_text,
                    discussion_speeches=discussion_speeches,
                    agent_state=agent,
                    cfg=cfg,
                    dimensions=dimensions,
                    conv_guidance=conv_guidance,
                )
                scoring_tools = build_scoring_tools(dimensions)
                tool_executor = make_scoring_tool_executor(
                    agent_dir=agent.agent_dir or "",
                    score_collector=score_collector,
                    node_id=node_id,
                    agent_id=agent.id,
                    agent_name=agent.name,
                    timestamp_fn=_now,
                    dimensions=dimensions,
                )
                content = await llm_service.chat_with_tools(
                    messages, agent.llm_params, scoring_tools, tool_executor,
                    caller=f"eval_scoring:{agent.id}:{node_id}",
                )

                agent_scores = [s for s in score_collector if s["agent_id"] == agent.id]
                await ws_hub.broadcast({
                    "type": "agent_action",
                    "data": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "avatar": agent.avatar_url,
                        "action": "eval_scoring",
                        "content": f"评分提交: {len(agent_scores)}个维度",
                        "round": 0,
                        "timestamp": _now(),
                    },
                })

                return {"speech": content, "scores": agent_scores}
            except Exception as e:
                logger.error(f"eval_scoring failed for {agent.id}: {e}")
                return {"speech": f"[评分失败: {e}]", "scores": []}

        results = await asyncio.gather(*[call_agent(a) for a in agents])

        all_scores = []
        speeches = []
        for r in results:
            speeches.append({
                "agent_id": "",
                "agent_name": "",
                "content": r["speech"],
                "round": 0,
                "timestamp": _now(),
            })
            all_scores.extend(r["scores"])

        return {
            "eval_scores": state.get("eval_scores", []) + all_scores,
            "eval_speeches": state.get("eval_speeches", []) + speeches,
        }

    return eval_scoring


def make_eval_apply_threshold_node(kg_service, ws_hub, persist_service, cfg):
    """步骤4：阈值判定与节点分流"""

    async def eval_apply_threshold(state: BrainStormState) -> Dict[str, Any]:
        config = _parse_config(state)
        graph = _parse_graph(state)

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            logger.warning(f"[eval_apply_threshold] idx={idx} >= queue_len={len(queue)}, no node to evaluate")
            return {"eval_threshold_result": {"pass": True, "reason": "无待评估节点"}}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            logger.warning(f"[eval_apply_threshold] node {node_id} not found in graph")
            return {"eval_threshold_result": {"pass": True, "reason": "节点不存在"}}

        # 快照恢复：如果已有阈值判定结果，跳过重复判定
        threshold_result = state.get("eval_threshold_result", {})
        if threshold_result:
            logger.info(
                f"[eval_apply_threshold] Skipping — threshold result already exists "
                f"for node {node_id}: {threshold_result}"
            )
            return {"eval_threshold_result": threshold_result}

        logger.info(f"[eval_apply_threshold] evaluating node {node_id} ({node.label})")

        scores = state.get("eval_scores", [])
        node_scores = [s for s in scores if s.get("node_id") == node_id]

        if not node_scores:
            # 无评分数据，保留节点
            result = "no_scores"
            threshold_result = {"pass": True, "reason": "无评分数据"}
        else:
            try:
                # 计算各维度平均分（使用配置的维度列表）
                dimensions = config.eval_dimensions
                dim_avgs = {}
                for d in dimensions:
                    dim_scores = [s.get("score", 0) for s in node_scores if s.get("dimension") == d.key]
                    dim_avgs[d.key] = sum(dim_scores) / len(dim_scores) if dim_scores else 0

                overall = sum(dim_avgs.values()) / len(dimensions) if dimensions else 0

                # 严格AND判定：所有维度均需达到阈值
                passed = all(
                    dim_avgs.get(d.key, 0) >= d.threshold for d in dimensions
                ) and overall >= config.eval_t_overall

                # 动态构建返回结果
                avg_result = {d.key: round(dim_avgs.get(d.key, 0), 2) for d in dimensions}
                threshold_detail = {d.key: d.threshold for d in dimensions}
                threshold_detail["overall"] = config.eval_t_overall

                threshold_result = {
                    "pass": passed,
                    **{f"avg_{d.key}": round(dim_avgs.get(d.key, 0), 2) for d in dimensions},
                    "overall": round(overall, 2),
                    "thresholds": threshold_detail,
                }
        
                if not passed:
                    for n in graph.nodes:
                        if n.id == node_id:
                            n.is_discarded = True
                            break
                    result = "discarded"
                else:
                    result = "passed"
        
                # 将评分数据存储到节点
                for n in graph.nodes:
                    if n.id == node_id:
                        n.eval_scores = {
                            "dimension_averages": {k: round(v, 2) for k, v in dim_avgs.items()},
                            "overall": round(overall, 2),
                            "per_agent": {},
                        }
                        # 技agent分组
                        agent_scores = {}
                        for s in node_scores:
                            aid = s.get("agent_id", "unknown")
                            if aid not in agent_scores:
                                agent_scores[aid] = {}
                            agent_scores[aid][s.get("dimension", "unknown")] = {
                                "score": s.get("score", 0),
                                "comment": s.get("comment", ""),
                            }
                        n.eval_scores["per_agent"] = agent_scores
                        break
            except Exception as e:
                logger.error(f"eval_apply_threshold failed for {node_id}: {e}", exc_info=True)
                result = "error"
                threshold_result = {"pass": True, "reason": f"评分处理异常: {str(e)}"}

        await persist_service.save_graph(graph)

        # 广播节点评估完成，让前端实时更新颜色和状态
        evaluated_node = next((n for n in graph.nodes if n.id == node_id), None)
        if evaluated_node:
            await ws_hub.broadcast_node_evaluated(
                node_id=node_id,
                eval_scores=evaluated_node.eval_scores,
                is_discarded=evaluated_node.is_discarded,
                eval_status=evaluated_node.eval_status or "completed",
                eval_completed_at=evaluated_node.eval_completed_at,
            )

        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_threshold_result",
                "node_id": node_id,
                "node_label": node.label,
                "result": result,
                "threshold_result": threshold_result,
            },
        })

        return {
            "knowledge_graph": graph.model_dump(),
            "eval_threshold_result": threshold_result,
        }

    return eval_apply_threshold


def make_eval_abstract_node(llm_service, ws_hub, log_service, cfg):
    """步骤5.1：Agent可复用性提炼"""

    async def eval_abstract(state: BrainStormState) -> Dict[str, Any]:
        from config import parse_thinking_answer
        
        agents = _parse_agents_conv(state)
        graph = _parse_graph(state)

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        logger.info(f"[eval_abstract] node_id={queue[idx] if idx < len(queue) else 'N/A'}, agents_count={len(agents)}")
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        # 快照恢复：如果已有抽象提炼结果，跳过重复提炼
        existing_abstractions = state.get("eval_agent_abstractions", [])
        if existing_abstractions:
            logger.info(
                f"[eval_abstract] Skipping — {len(existing_abstractions)} abstractions "
                f"already exist for node {node_id}"
            )
            return {"eval_agent_abstractions": existing_abstractions}

        # 讨论记录，使用XML格式（仿照发散轮）
        existing_speeches = state.get("eval_speeches", [])
        if existing_speeches:
            speech_xml_parts = []
            for s in existing_speeches:
                agent_name = s.get('agent_name', '?')
                content = s.get('content', '')
                # 只展示 answer 部分
                _, answer = parse_thinking_answer(content)
                speech_xml_parts.append(f'<speech agent="{agent_name}">{answer}</speech>')
            discussion_speeches = "\n".join(speech_xml_parts)
        else:
            discussion_speeches = "（无讨论记录）"

        async def call_agent(agent: AgentState) -> Dict[str, Any]:
            try:
                config = _parse_config(state)
                conv_guidance = getattr(config, 'conv_guidance', '')
                
                host_quotes_text = _build_host_quotes_text(node)
                messages = build_eval_abstract_context(
                    node_label=node.label,
                    host_quotes_text=host_quotes_text,
                    discussion_speeches=discussion_speeches,
                    agent_state=agent,
                    cfg=cfg,
                    conv_guidance=conv_guidance,
                )
                content = await llm_service.chat(
                    messages, agent.llm_params,
                    caller=f"eval_abstract:{agent.id}:{node_id}",
                )

                await ws_hub.broadcast({
                    "type": "agent_action",
                    "data": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "avatar": agent.avatar_url,
                        "action": "eval_abstract",
                        "content": content[:200],
                        "round": 0,
                        "timestamp": _now(),
                    },
                })

                return {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "node_id": node_id,
                    "abstraction": content,
                    "timestamp": _now(),
                }
            except Exception as e:
                logger.error(f"eval_abstract failed for {agent.id}: {e}")
                return {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "node_id": node_id,
                    "abstraction": f"[提炼失败: {e}]",
                    "timestamp": _now(),
                }

        results = await asyncio.gather(*[call_agent(a) for a in agents])

        return {
            "eval_agent_abstractions": results,
        }

    return eval_abstract


def make_eval_host_merge_node(llm_service, kg_service, ws_hub, persist_service, cfg):
    """步骤5.2：主持人收敛合并可复用性提炼"""

    async def eval_host_merge(state: BrainStormState) -> Dict[str, Any]:
        graph = _parse_graph(state)
        abstractions = state.get("eval_agent_abstractions", [])
        logger.info(f"[eval_host_merge] node_id={state.get('eval_node_queue', [])[state.get('eval_current_node_index', 0)] if state.get('eval_current_node_index', 0) < len(state.get('eval_node_queue', [])) else 'N/A'}, abstractions_count={len(abstractions)}")

        queue = state.get("eval_node_queue", [])
        idx = state.get("eval_current_node_index", 0)
        if idx >= len(queue):
            return {}

        node_id = queue[idx]
        node = next((n for n in graph.nodes if n.id == node_id), None)
        if not node:
            return {}

        # 快照恢复：如果节点已标记完成，跳过重复合并
        if node.eval_status == "completed":
            logger.info(
                f"[eval_host_merge] Skipping — node {node_id} already completed "
                f"at {node.eval_completed_at}"
            )
            return {}

        abstractions = state.get("eval_agent_abstractions", [])

        host_quotes_text = _build_host_quotes_text(node)
        messages = build_eval_host_merge_context(
            node_label=node.label,
            host_quotes_text=host_quotes_text,
            agent_abstractions=abstractions,
            cfg=cfg,
        )
        host_params = LLMParams(temperature=0.3, top_p=0.9)

        try:
            content = await llm_service.chat(
                messages, host_params, caller=f"eval_host_merge:{node_id}",
            )
            parsed = _safe_parse_json(content)
            if parsed:
                final_content = parsed.get("final_content", node.label)
                reason = parsed.get("reason", "")

                # 保存原始内容，替换为最终内容
                for n in graph.nodes:
                    if n.id == node_id:
                        n.original_content = n.label
                        n.label = final_content
                        n.agent_abstractions = abstractions
                        n.eval_scores["abstractions"] = [
                            {"agent_id": a["agent_id"], "agent_name": a["agent_name"],
                             "abstraction": a["abstraction"]}
                            for a in abstractions
                        ]
                        # 标记为已完成（用于崩溃恢复时跳过）
                        n.eval_status = "completed"
                        n.eval_completed_at = datetime.now().isoformat()
                        break

                await persist_service.save_graph(graph)

                await ws_hub.broadcast_node_merged(
                    node_id=node_id,
                    label=final_content,
                    original_content=node.original_content,
                    reason=reason[:100],
                    agent_abstractions=abstractions,
                )

                return {
                    "knowledge_graph": graph.model_dump(),
                }
        except Exception as e:
            logger.error(f"eval_host_merge LLM failed for {node_id}: {e}")

        # 失败时保留原始内容
        for n in graph.nodes:
            if n.id == node_id:
                if not n.original_content:
                    n.original_content = n.label
                n.agent_abstractions = abstractions
                break

        return {"knowledge_graph": graph.model_dump()}

    return eval_host_merge


# ════════════════════════════════════════════════════════════════════════════
# 5. 综合裁决节点
# ════════════════════════════════════════════════════════════════════════════

def make_host_summarize_node(llm_service, ws_hub, cfg):
    """主持人总结节点：为每个论点生成讨论总结"""

    async def host_summarize(state: BrainStormState) -> Dict[str, Any]:
        sorted_topics = state.get("sorted_topics", [])
        all_speeches = state.get("current_speeches", [])
        graph = _parse_graph(state)

        # 快照恢复：如果已有裁决结果，跳过重复总结
        final_verdicts = state.get("final_verdicts", [])
        if final_verdicts:
            logger.info(
                f"[host_summarize] Skipping — {len(final_verdicts)} verdicts already exist"
            )
            return {"host_decisions": state.get("host_decisions", [])}

        host_params = LLMParams(temperature=0.3, top_p=0.9)
        summaries = []

        for i, topic_entry in enumerate(sorted_topics):
            topic_id = topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}"
            topic_label = topic_entry.get("label", str(topic_entry)) if isinstance(topic_entry, dict) else str(topic_entry)

            # 跳过被评估标记为舍弃的节点
            node = next((n for n in graph.nodes if n.id == topic_id), None)
            if node and node.is_discarded:
                logger.info(f"host_summarize: skipping discarded node {topic_id} ({topic_label})")
                continue

            # 收集该论点的相关发言作为讨论摘要
            discussion_summary = cfg.HOST_DISCUSSION_SUMMARY_TEMPLATE.format(topic_label=topic_label)

            messages = build_host_summarize_context(
                topic_label=topic_label,
                discussion_summary=discussion_summary,
                cfg=cfg,
            )

            try:
                response = await llm_service.chat(messages, host_params, caller=f"host_summarize:{i}")
                parsed = _safe_parse_json(response)
                if parsed:
                    summary_data = {
                        "topic_id": topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}",
                        "topic_label": topic_label,
                        "key_points": parsed.get("key_points", []),
                        "controversies": parsed.get("controversies", []),
                        "initial_status": parsed.get("initial_status", "active"),
                    }
                else:
                    summary_data = {
                        "topic_id": topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}",
                        "topic_label": topic_label,
                        "key_points": [response[:200]],
                        "controversies": [],
                        "initial_status": "active",
                    }
            except Exception as e:
                logger.error(f"host_summarize failed for topic {i}: {e}")
                summary_data = {
                    "topic_id": topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}",
                    "topic_label": topic_label,
                    "key_points": [],
                    "controversies": [],
                    "initial_status": "active",
                }

            summaries.append(summary_data)

        # 广播总结
        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "host_summarize",
                "summaries": summaries,
            },
        })

        return {"host_decisions": summaries}

    return host_summarize


def make_verdict_vote_node(llm_service, ws_hub, log_service, cfg):
    """裁决投票节点：所有Agent对每个论点投票"""

    async def verdict_vote(state: BrainStormState) -> Dict[str, Any]:
        agents = _parse_agents_conv(state)
        sorted_topics = state.get("sorted_topics", [])
        summaries = state.get("host_decisions", [])
        graph = _parse_graph(state)

        # 快照恢复：如果已有投票结果，跳过重复投票
        existing_votes = state.get("verdict_votes", [])
        if existing_votes:
            logger.info(
                f"[verdict_vote] Skipping — {len(existing_votes)} votes already exist"
            )
            return {"verdict_votes": existing_votes}

        all_votes: List[Dict[str, Any]] = []

        for i, topic_entry in enumerate(sorted_topics):
            topic_label = topic_entry.get("label", str(topic_entry)) if isinstance(topic_entry, dict) else str(topic_entry)
            topic_id = topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}"

            # 跳过被评估标记为舍弃的节点
            node = next((n for n in graph.nodes if n.id == topic_id), None)
            if node and node.is_discarded:
                logger.info(f"verdict_vote: skipping discarded node {topic_id} ({topic_label})")
                continue

            # 获取该论点的主持人总结
            host_summary = ""
            if i < len(summaries) and isinstance(summaries[i], dict):
                kps = summaries[i].get("key_points", [])
                host_summary = "; ".join(kps) if kps else "无总结"

            async def vote_agent(agent: AgentState) -> VerdictVote:
                try:
                    messages = build_verdict_vote_context(
                        topic_label=topic_label,
                        host_summary=host_summary,
                        agent_state=agent,
                        cfg=cfg,
                    )
                    response = await llm_service.chat(
                        messages, agent.llm_params, caller=f"verdict_vote:{agent.id}:{topic_id}",
                    )
                    parsed = _safe_parse_json(response)
                    if parsed:
                        vote_val = parsed.get("vote", "pending")
                        reason = parsed.get("reason", "")
                    else:
                        vote_val = "pending"
                        reason = response[:100]
                except Exception as e:
                    logger.error(f"verdict_vote failed for {agent.id} on {topic_id}: {e}")
                    vote_val = "pending"
                    reason = f"投票失败: {e}"

                # 规范化投票值
                if vote_val not in ("adopt", "pending", "reject"):
                    vote_val = "pending"

                vv = VerdictVote(
                    agent_id=agent.id,
                    agent_name=agent.name,
                    topic_id=topic_id,
                    vote=vote_val,
                    reason=reason,
                    timestamp=_now(),
                )

                # 广播投票
                await ws_hub.broadcast({
                    "type": "agent_action",
                    "data": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "avatar": agent.avatar_url,
                        "action": "vote",
                        "content": f"投票：{vote_val} - {reason[:50]}",
                        "round": 0,
                        "timestamp": vv.timestamp,
                    },
                })
                await log_service.log_action(agent.id, "verdict_vote", f"{vote_val}: {reason}", 0)
                return vv

            topic_votes = await asyncio.gather(*[vote_agent(a) for a in agents])

            # 汇总投票结果
            votes_summary = {"adopt": 0, "pending": 0, "reject": 0}
            for v in topic_votes:
                votes_summary[v.vote] = votes_summary.get(v.vote, 0) + 1
                all_votes.append(v.model_dump())

            await ws_hub.broadcast_vote_result(topic_id, votes_summary)

        return {"verdict_votes": all_votes}

    return verdict_vote


def make_generate_verdict_node(ws_hub):
    """生成最终裁决：统计投票结果，计算每个论点的最终状态"""

    async def generate_verdict(state: BrainStormState) -> Dict[str, Any]:
        sorted_topics = state.get("sorted_topics", [])
        verdict_votes = state.get("verdict_votes", [])
        agents = _parse_agents_conv(state)
        agent_count = len(agents)
        half = agent_count / 2
        third = agent_count / 3
        graph = _parse_graph(state)

        final_verdicts: List[Dict[str, Any]] = []

        for i, topic_entry in enumerate(sorted_topics):
            topic_id = topic_entry.get("id", f"topic_{i}") if isinstance(topic_entry, dict) else f"topic_{i}"
            topic_label = topic_entry.get("label", str(topic_entry)) if isinstance(topic_entry, dict) else str(topic_entry)

            # 跳过被评估标记为舍弃的节点
            node = next((n for n in graph.nodes if n.id == topic_id), None)
            if node and node.is_discarded:
                logger.info(f"generate_verdict: skipping discarded node {topic_id} ({topic_label})")
                continue

            # 统计该论点的投票
            topic_vote_records = [v for v in verdict_votes if isinstance(v, dict) and v.get("topic_id") == topic_id]
            votes_detail = {"adopt": 0, "pending": 0, "reject": 0}
            for v in topic_vote_records:
                vote_val = v.get("vote", "pending")
                if vote_val in votes_detail:
                    votes_detail[vote_val] += 1

            adopt_count = votes_detail["adopt"]

            # 判定规则
            if adopt_count >= half:
                status = "adopted"
            elif adopt_count > third:
                status = "pending"
            else:
                status = "rejected"

            support_ratio = adopt_count / agent_count if agent_count > 0 else 0.0

            verdict = FinalVerdict(
                topic_id=topic_id,
                label=topic_label,
                status=status,
                support_ratio=round(support_ratio, 2),
                votes_detail=votes_detail,
            )
            final_verdicts.append(verdict.model_dump())

        return {"final_verdicts": final_verdicts}

    return generate_verdict


def make_session_done_node(ws_hub, persist_service):
    """会话完成节点：广播 session_complete，持久化最终状态"""

    async def session_done(state: BrainStormState) -> Dict[str, Any]:
        final_verdicts = [i for i in state.get("knowledge_graph", {}).get("nodes", []) if i.get("eval_status","") == "completed"]

        # 生成摘要
        adopted = [v for v in final_verdicts if isinstance(v, dict) and v.get("is_discarded",True) == False]
        summary = f"会话完成。共{len(final_verdicts)}个论点，{len(adopted)}个被采纳。"

        await ws_hub.broadcast_session_complete(final_verdicts, summary)

        # 持久化
        try:
            graph = _parse_graph(state)
            await persist_service.save_graph(graph)
        except Exception as e:
            logger.error(f"session_done persist failed: {e}")

        return {}

    return session_done
