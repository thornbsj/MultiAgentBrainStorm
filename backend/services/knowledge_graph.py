import uuid
from datetime import datetime
from typing import List, Optional

from config import prompt_config
from models.graph_models import GraphEdge, GraphNode, HostQuote, KnowledgeGraph, RawQuote
from services.persist_service import PersistService


class KnowledgeGraphService:
    """知识图谱CRUD服务"""

    def __init__(self, persist: PersistService) -> None:
        self._persist = persist
        self._graph = KnowledgeGraph()
        self._root_id: Optional[str] = None

    async def initialize(self, topic: str) -> KnowledgeGraph:
        """初始化图谱，创建根节点（Topic）"""
        root_id = "topic_root"
        root_node = GraphNode(
            id=root_id,
            type="topic",
            label=topic,
            description=prompt_config.GRAPH_NODE_TOPIC_DESCRIPTION.format(topic=topic),
            created_at=datetime.now().isoformat(),
            content_type="summary",
            created_by="host",
        )
        self._graph = KnowledgeGraph(nodes=[root_node], edges=[])
        self._root_id = root_id
        await self._persist.save_graph(self._graph)
        return self._graph

    async def initialize_from_data(self, graph_data: dict) -> KnowledgeGraph:
        """从已有的 dict 数据初始化图谱（用于直接从 knowledge_graph.json 加载）"""
        self._graph = KnowledgeGraph(**graph_data)
        if self._graph.nodes:
            self._root_id = self._graph.nodes[0].id
        await self._persist.save_graph(self._graph)
        return self._graph

    async def load_or_initialize(self, topic: str) -> KnowledgeGraph:
        """加载已有图谱，若不存在则初始化"""
        existing = await self._persist.load_graph()
        if existing is not None and existing.nodes:
            self._graph = existing
            self._root_id = existing.nodes[0].id
            return self._graph
        return await self.initialize(topic)

    async def add_conclusion(
        self,
        label: str,
        description: str,
        votes: int,
        parent_id: Optional[str] = None,
        content_type: str = "summary",
        parent_ids: Optional[List[str]] = None,
        created_by: str = "agent",
        raw_quotes: Optional[List[dict]] = None,
        semantic_hash: str = "",
        vote_score: int = 0,
    ) -> GraphNode:
        """添加结论节点，并连接到父节点"""
        node_id = f"conclusion_{uuid.uuid4().hex[:8]}"

        # 构建 parent_ids：优先使用显式传入值，否则回退到 parent_id / root
        resolved_parent_ids = parent_ids if parent_ids is not None else []
        if not resolved_parent_ids:
            target_parent = parent_id or self._root_id
            if target_parent:
                resolved_parent_ids = [target_parent]

        node = GraphNode(
            id=node_id,
            type="conclusion",
            label=label,
            description=description,
            created_at=datetime.now().isoformat(),
            votes=votes,
            content_type=content_type,
            parent_ids=resolved_parent_ids,
            created_by=created_by,
            raw_quotes=raw_quotes or [],
            semantic_hash=semantic_hash,
            vote_score=vote_score,
        )
        self._graph.nodes.append(node)

        # 自动更新父节点的 children_ids
        for pid in resolved_parent_ids:
            for parent_node in self._graph.nodes:
                if parent_node.id == pid:
                    if node_id not in parent_node.children_ids:
                        parent_node.children_ids.append(node_id)
                    break

        # 保持边的兼容性：为每个父节点创建边
        for pid in resolved_parent_ids:
            edge = GraphEdge(
                source=pid,
                target=node_id,
                relation="has_conclusion",
            )
            self._graph.edges.append(edge)

        await self._persist.save_graph(self._graph)
        return node

    def get_graph(self) -> KnowledgeGraph:
        return self._graph

    def summarize(self, graph: Optional[KnowledgeGraph] = None) -> str:
        """生成图谱的文本摘要，供LLM阅读"""
        g = graph or self._graph
        if not g.nodes:
            return prompt_config.GRAPH_EMPTY

        lines = []
        root_nodes = [n for n in g.nodes if n.type == "topic"]
        conclusion_nodes = [n for n in g.nodes if n.type == "conclusion"]

        if root_nodes:
            lines.append(prompt_config.GRAPH_SUMMARY_TOPIC_PREFIX.format(label=root_nodes[0].label))

        if conclusion_nodes:
            lines.append(prompt_config.GRAPH_SUMMARY_CONCLUSIONS_COUNT.format(count=len(conclusion_nodes)))
            for node in conclusion_nodes:
                votes_str = prompt_config.GRAPH_SUMMARY_VOTES_SUFFIX.format(votes=node.votes) if node.votes is not None else ""
                lines.append(f"  - {node.label}{votes_str}\n    详情: {node.description or node.label}")

        return "\n".join(lines)

    async def add_node_from_tool(
        self,
        label: str,
        description: str,
        parent_ids: List[str],
        source_agent: str = "agent",
        raw_quote: str = "",
        host_quote: str = "",
        semantic_hash: str = "",
        turn_id: str = "",
    ) -> str:
        """通过主持人add_node工具调用创建节点，返回新节点ID"""
        node_id = f"node_{uuid.uuid4().hex[:8]}"

        # 校验 parent_ids 是否真实存在于图谱中，过滤掉不存在的ID
        existing_ids = {n.id for n in self._graph.nodes}
        valid_parent_ids = [pid for pid in parent_ids if pid in existing_ids]
        if not valid_parent_ids:
            # 所有parent都无效，回退到 topic_root
            valid_parent_ids = ["topic_root"] if "topic_root" in existing_ids else []

        raw_quotes = [RawQuote(agent_id=source_agent, quote=raw_quote, turn_id=turn_id)] if raw_quote else []
        host_quotes = [HostQuote(agent_id=source_agent, quote=host_quote, turn_id=turn_id)] if host_quote else []

        node = GraphNode(
            id=node_id,
            type="subtopic",
            label=label,
            description=description or label,
            created_at=datetime.now().isoformat(),
            content_type="summary",
            parent_ids=valid_parent_ids,
            created_by=source_agent or "host",
            raw_quotes=raw_quotes,
            host_quotes=host_quotes,
            semantic_hash=semantic_hash,
        )

        self._graph.nodes.append(node)

        # 更新父节点的 children_ids
        for pid in valid_parent_ids:
            for n in self._graph.nodes:
                if n.id == pid:
                    if node_id not in n.children_ids:
                        n.children_ids.append(node_id)

        # 添加边
        for pid in valid_parent_ids:
            edge = GraphEdge(source=pid, target=node_id, relation="has_subtopic")
            self._graph.edges.append(edge)

        # 持久化
        await self._persist.save_graph(self._graph)

        return node_id

    def set_graph(self, graph: KnowledgeGraph) -> None:
        """直接设置图谱（用于从持久化恢复）"""
        self._graph = graph
        if graph.nodes:
            self._root_id = graph.nodes[0].id
