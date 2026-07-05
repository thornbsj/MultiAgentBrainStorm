"""知识图谱评分服务：发散轮语义指标 + 标准轮评估指标"""

import logging
from typing import Any, Dict, List, Optional

from services.conclusion_merger import ConclusionMerger, _cosine_similarity

logger = logging.getLogger(__name__)


class GraphScoringService:
    """计算知识图谱的质量评分指标

    发散轮指标：SD（语义离散度）、ACD（平均链深度）
    标准轮指标：DC（评分争议系数）
    """

    def __init__(self, embedding_model: str = "text-embedding-v2") -> None:
        self._merger = ConclusionMerger(embedding_model=embedding_model)

    # ── 嵌入向量工具 ─────────────────────────────────────────────────────────

    async def _encode_in_batches(self, texts: List[str]) -> Optional[List[List[float]]]:
        """委托给 _merger._get_embeddings_batch，自动分批+缓存+去重"""
        emb_map = await self._merger._get_embeddings_batch(texts)
        if not emb_map:
            return None
        # 按原始顺序返回嵌入向量列表
        result = [emb_map.get(t) for t in texts]
        if not all(result):
            return None
        return result

    def _build_distance_matrix(self, embeddings: List[List[float]]) -> List[List[float]]:
        """构建余弦距离矩阵（1 - cosine_similarity）"""
        n = len(embeddings)
        matrix = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dist = 1.0 - _cosine_similarity(embeddings[i], embeddings[j])
                matrix[i][j] = dist
                matrix[j][i] = dist
        return matrix

    def _char_overlap_distance(self, a: str, b: str) -> float:
        """字符重叠降级方案：返回距离（1 - 相似度）"""
        return 1.0 - self._merger._char_overlap_similarity(a, b)

    # ── 节点筛选 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _select_divergence_nodes(nodes: list) -> list:
        """发散轮有效节点：非 topic、非 host/system 提炼"""
        return [
            n for n in nodes
            if n.type != "topic"
            and getattr(n, "created_by", "") not in ("host", "system", "")
        ]

    @staticmethod
    def _select_convergence_nodes(nodes: list) -> list:
        """标准轮已评估节点"""
        return [
            n for n in nodes
            if getattr(n, "eval_scores", None)
            and getattr(n, "eval_status", None) == "completed"
        ]

    # ── ACD（平均链深度）─────────────────────────────────────────────────────

    @staticmethod
    def _compute_acd(nodes: list) -> float:
        """从节点列表计算平均链深度（BFS from topic_root）。"""
        node_map = {n.id: n for n in nodes}
        children_map: Dict[str, List[str]] = {}
        for n in nodes:
            for pid in (getattr(n, "parent_ids", None) or []):
                children_map.setdefault(pid, []).append(n.id)

        depths: List[int] = []
        queue: List[tuple] = []
        for child_id in children_map.get("topic_root", []):
            queue.append((child_id, 1))
        while queue:
            node_id, depth = queue.pop(0)
            if node_id not in node_map:
                continue
            depths.append(depth)
            for child_id in children_map.get(node_id, []):
                queue.append((child_id, depth + 1))

        if not depths:
            return 0.0
        return round(sum(depths) / len(depths), 2)

    # ── 发散轮评分 ────────────────────────────────────────────────────────────

    async def score_divergence(self, nodes: list) -> Dict[str, Any]:
        """计算发散轮指标：SD / ACD"""

        acd = self._compute_acd(nodes)

        div_nodes = self._select_divergence_nodes(nodes)
        n = len(div_nodes)

        if n < 2:
            return {
                "computable": False,
                "reason": f"有效观点数不足（仅 {n} 个，至少需要 2 个）",
                "SD": None,
                "ACD": acd,
            }

        texts = [n.label for n in div_nodes]
        embeddings = await self._encode_in_batches(texts)

        # 构建距离矩阵
        if embeddings and len(embeddings) == n:
            dist_matrix = self._build_distance_matrix(embeddings)
        else:
            logger.warning("[GraphScoring] 嵌入 API 失败，降级为字符重叠相似度")
            dist_matrix = [[0.0] * n for _ in range(n)]
            for i in range(n):
                for j in range(i + 1, n):
                    d = self._char_overlap_distance(div_nodes[i].label, div_nodes[j].label)
                    dist_matrix[i][j] = d
                    dist_matrix[j][i] = d

        # SD — 全局语义离散度
        total_pairs = n * (n - 1) // 2
        total_dist = sum(dist_matrix[i][j] for i in range(n) for j in range(i + 1, n))
        sd = total_dist / total_pairs if total_pairs > 0 else 0.0

        return {
            "computable": True,
            "node_count": n,
            "SD": round(sd, 4),
            "ACD": acd,
        }

    # ── 标准轮评分 ────────────────────────────────────────────────────────────

    @staticmethod
    def score_convergence(nodes: list, baseline_mode: bool = False) -> Dict[str, Any]:
        """计算标准轮指标：DC（评分争议系数）

        对每个评价维度，计算所有节点在该维度上 Agent 评分极差（max-min）的最大值。
        Baseline 模式下无法计算（单 Agent 无争议）。
        """

        if baseline_mode:
            return {
                "computable": False,
                "reason": "Baseline 模式下无法计算评分争议系数",
                "baseline_mode": True,
            }

        conv_nodes = GraphScoringService._select_convergence_nodes(nodes)
        n = len(conv_nodes)

        if n < 2:
            return {
                "computable": False,
                "reason": f"已评估节点数不足（仅 {n} 个，至少需要 2 个）",
                "DC": None,
            }

        # 收集所有出现过的维度 key
        all_dim_keys: List[str] = []
        seen_keys: set = set()
        for node in conv_nodes:
            dim_avgs = node.eval_scores.get("dimension_averages", {})
            for key in dim_avgs:
                if key not in seen_keys:
                    seen_keys.add(key)
                    all_dim_keys.append(key)

        # 对每个维度计算 DC（最大极差）
        dc: Dict[str, float] = {}
        for dim_key in all_dim_keys:
            ranges = []
            for node in conv_nodes:
                mm = node.eval_scores.get("dimension_min_max", {}).get(dim_key)
                if mm:
                    ranges.append(mm["max"] - mm["min"])
            if ranges:
                dc[dim_key] = round(max(ranges), 4)
            else:
                dc[dim_key] = 0.0

        # Overall DC = 所有维度 DC 的最大值
        if dc:
            dc["overall"] = round(max(dc.values()), 4)
        else:
            dc["overall"] = 0.0

        return {
            "computable": True,
            "node_count": n,
            "DC": dc,
        }

    # ── 主入口 ────────────────────────────────────────────────────────────────

    async def score(self, nodes: list, baseline_mode: bool = False) -> Dict[str, Any]:
        """计算完整图谱评分，返回发散轮 + 标准轮两套指标"""
        divergence = await self.score_divergence(nodes)
        convergence = self.score_convergence(nodes, baseline_mode=baseline_mode)
        return {
            "divergence": divergence,
            "convergence": convergence,
        }
