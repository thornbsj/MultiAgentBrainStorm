"""brainstorm.py 的辅助函数：结果构建与进度格式化"""
from mcp_server.session_manager import (
    get_background_task,
    get_captured_state,
)


def build_summary_result(final_state: dict, session_id: str) -> dict:
    """从 LangGraph 最终状态构建精简结论包"""
    graph_data = final_state.get("knowledge_graph", {})
    nodes = graph_data.get("nodes", [])
    sorted_topics = final_state.get("sorted_topics", [])

    topics_summary = []
    for t in sorted_topics:
        if isinstance(t, dict):
            topic_id = t.get("id", "")
            label = t.get("label", "")
        else:
            topic_id = str(t)
            label = str(t)

        child_nodes = [
            n for n in nodes
            if topic_id in n.get("parent_ids", [])
        ]
        conclusions = [
            {"label": n["label"], "description": n.get("description", "")}
            for n in child_nodes
            if n.get("type") == "conclusion" and not n.get("is_discarded", False)
        ]
        topics_summary.append({
            "id": topic_id,
            "label": label,
            "conclusion_count": len(conclusions),
            "conclusions": conclusions[:5],
        })

    merged_conclusions = []
    for n in nodes:
        if n.get("cluster_conclusion") and not n.get("is_discarded", False):
            merged_conclusions.append({
                "node_id": n["id"],
                "label": n["label"],
                "conclusion": n["cluster_conclusion"],
                "eval_scores": n.get("eval_scores", {}),
            })

    adopted_count = sum(
        1 for n in nodes
        if n.get("created_by") != "host" and not n.get("is_discarded", False)
    )

    return {
        "session_id": session_id,
        "status": "completed",
        "topics": topics_summary,
        "merged_conclusions": merged_conclusions,
        "graph_quality": {
            "total_nodes": len(nodes),
            "adopted_nodes": adopted_count,
            "total_topics": len(sorted_topics),
        },
        "message": (
            f"头脑风暴完成：{len(sorted_topics)} 个主题，{adopted_count} 个采纳论点，"
            f"{len(merged_conclusions)} 条合并结论。"
            f"可通过 get_brainstorm_details(session_id='{session_id}') 获取完整数据。"
        ),
    }


def build_error_result(session_id: str, error: str, partial_state: dict | None) -> dict:
    """构建错误结果包"""
    result = {
        "session_id": session_id,
        "status": "failed",
        "error": error,
        "message": f"头脑风暴中途失败。可通过 get_brainstorm_details(session_id='{session_id}') 检查已完成的部分结果。",
    }
    if partial_state:
        nodes = partial_state.get("knowledge_graph", {}).get("nodes", [])
        result["partial_progress"] = {
            "nodes_generated": len(nodes),
            "phase": partial_state.get("phase", "unknown"),
        }
    return result


def collect_progress_data(session_id: str) -> dict:
    """采集进度原始数据：task 状态、graph_state、错误信息。"""
    from routers.session.state import latest_graph_state

    task = get_background_task()
    graph_state = latest_graph_state.get(session_id)
    captured = get_captured_state()

    return {
        "task": task,
        "graph_state": graph_state,
        "captured": captured,
        "task_done": task.done() if task else True,
        "has_error": "_error" in captured,
    }


def format_running_progress(session_id: str, graph_state: dict) -> dict:
    """格式化运行中的进度信息（divergence / convergence 阶段）。"""
    phase = graph_state.get("phase", "divergence")
    div_round = graph_state.get("div_round", 0)
    max_div = graph_state.get("max_div_rounds", 0)
    max_ideas = graph_state.get("max_raw_ideas", 0)

    kg = graph_state.get("knowledge_graph", {})
    nodes = kg.get("nodes", [])
    total_nodes = len(nodes)

    result = {
        "session_id": session_id,
        "status": "running",
    }

    if phase == "divergence":
        round_info = f"第 {div_round}/{max_div} 轮" if max_div else f"第 {div_round} 轮"
        idea_info = f"已产生 {total_nodes}/{max_ideas} 个论点" if max_ideas else f"已产生 {total_nodes} 个论点"
        result["phase_label"] = "创意发散阶段"
        result["progress_message"] = f"发散轮{round_info}进行中，{idea_info}。"
    elif phase == "convergence":
        cluster_queue = graph_state.get("eval_cluster_queue", [])
        cluster_index = graph_state.get("eval_current_cluster_index", 0)

        result["phase_label"] = "深度评估阶段"

        if cluster_queue:
            total_clusters = len(cluster_queue)
            cluster_label = ""
            member_count = 0
            if cluster_index < len(cluster_queue):
                current = cluster_queue[cluster_index]
                cluster_label = current.get("abstract_label", "")
                member_count = len(current.get("member_node_ids", []))
            cluster_info = f"簇 {cluster_index + 1}/{total_clusters}"
            if cluster_label:
                cluster_info += f"「{cluster_label}」"
            member_info = f"（含 {member_count} 个论点）" if member_count else ""
            result["progress_message"] = (
                f"正在评估{cluster_info}{member_info}。图谱共 {total_nodes} 个节点。"
            )
        else:
            cluster_nodes = [
                n for n in nodes
                if isinstance(n, dict)
                and n.get("type") == "subtopic"
                and n.get("created_by") == "host"
            ]
            total_clusters = len(cluster_nodes)
            if total_clusters > 0:
                labels = [n.get("label", "") for n in cluster_nodes if n.get("label")]
                label_preview = "、".join(labels[:3])
                if len(labels) > 3:
                    label_preview += "等"
                result["progress_message"] = (
                    f"深度评估进行中，共 {total_clusters} 个主题簇"
                    f"（{label_preview}）。图谱共 {total_nodes} 个节点。"
                )
            else:
                result["progress_message"] = (
                    f"深度评估进行中。图谱共 {total_nodes} 个节点。"
                )

    return result
