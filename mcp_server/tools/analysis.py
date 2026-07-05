"""辅助 Tools: 图谱评分、语义去重、结论合并"""
import json
import logging

from mcp_server.config import override_data_dir

logger = logging.getLogger(__name__)


async def score_knowledge_graph(nodes_json: str) -> str:
    """评估知识图谱质量，返回语义多样性、新颖性、角色分化等指标。

    Args:
        nodes_json: 知识图谱节点列表的 JSON 字符串，每个节点需包含 id, label, description, type, created_by 等字段
    """
    override_data_dir()

    from services.graph_scoring_service import GraphScoringService

    try:
        nodes = json.loads(nodes_json)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"nodes_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(nodes, list):
        return json.dumps({"error": "nodes_json 必须是 JSON 数组"}, ensure_ascii=False)

    try:
        scorer = GraphScoringService()
        result = await scorer.score(nodes)
        return json.dumps({
            "status": "ok",
            "node_count": len(nodes),
            "scores": result,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] score_knowledge_graph failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def deduplicate_ideas(ideas_json: str, threshold: float = 0.85) -> str:
    """对一组想法进行语义去重，返回去重后的列表。

    Args:
        ideas_json: 想法列表的 JSON 字符串，每项为字符串或含 text 字段的对象
        threshold: 相似度阈值 (0-1)，超过此值视为重复，默认 0.85
    """
    override_data_dir()

    from services.conclusion_merger import ConclusionMerger
    from models.session import ProposedConclusion

    try:
        items = json.loads(ideas_json)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"ideas_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(items, list):
        return json.dumps({"error": "ideas_json 必须是 JSON 数组"}, ensure_ascii=False)

    conclusions = []
    for i, item in enumerate(items):
        text = item if isinstance(item, str) else item.get("text", str(item))
        conclusions.append(ProposedConclusion(
            agent_id=f"agent_{i}",
            agent_name=f"Agent {i}",
            text=text,
            round=0,
        ))

    try:
        merger = ConclusionMerger()
        merged = await merger.merge_async(conclusions, threshold=threshold)
        return json.dumps({
            "status": "ok",
            "input_count": len(conclusions),
            "output_count": len(merged),
            "removed_duplicates": len(conclusions) - len(merged),
            "results": [
                {
                    "text": m.text,
                    "source_count": len(m.source_agent_ids),
                    "original_texts": m.original_texts,
                }
                for m in merged
            ],
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] deduplicate_ideas failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


async def merge_conclusions(conclusions_json: str, threshold: float = 0.85) -> str:
    """对一组结论进行语义合并，相似结论合并为一条。

    Args:
        conclusions_json: 结论列表的 JSON 字符串，每项为字符串或含 text 字段的对象
        threshold: 相似度阈值 (0-1)，超过此值触发合并，默认 0.85
    """
    override_data_dir()

    from services.conclusion_merger import ConclusionMerger
    from models.session import ProposedConclusion

    try:
        items = json.loads(conclusions_json)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"conclusions_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(items, list):
        return json.dumps({"error": "conclusions_json 必须是 JSON 数组"}, ensure_ascii=False)

    conclusions = []
    for i, item in enumerate(items):
        text = item if isinstance(item, str) else item.get("text", str(item))
        conclusions.append(ProposedConclusion(
            agent_id=f"agent_{i}",
            agent_name=f"Agent {i}",
            text=text,
            round=0,
        ))

    try:
        merger = ConclusionMerger()
        merged = await merger.merge_async(conclusions, threshold=threshold)
        return json.dumps({
            "status": "ok",
            "input_count": len(conclusions),
            "output_count": len(merged),
            "results": [
                {
                    "text": m.text,
                    "source_count": len(m.source_agent_ids),
                    "original_texts": m.original_texts,
                }
                for m in merged
            ],
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"[mcp] merge_conclusions failed: {e}", exc_info=True)
        return json.dumps({"error": str(e)}, ensure_ascii=False)
