import asyncio
import logging
import math
from typing import Dict, List, Optional, Tuple

from dashscope import TextEmbedding

from models.session import MergedConclusion, ProposedConclusion

logger = logging.getLogger(__name__)


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    """计算两个向量的余弦相似度"""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


_EMBEDDING_BATCH_SIZE = 10  # DashScope TextEmbedding API 单次最大批次


def _call_text_embedding(texts: List[str], model: str) -> Optional[List[List[float]]]:
    """同步调用DashScope文本嵌入API（单次调用，texts长度须<=10），失败时返回None"""
    try:
        response = TextEmbedding.call(
            model=model,
            input=texts,
        )
        if response.status_code != 200:
            logger.warning(
                f"DashScope TextEmbedding error {response.status_code}: {response.message}"
            )
            return None
        return [item["embedding"] for item in response.output["embeddings"]]
    except (RuntimeError, KeyError, ValueError, OSError, AttributeError) as e:
        logger.warning(f"DashScope TextEmbedding call failed: {e}")
        return None


class ConclusionMerger:
    """使用DashScope文本嵌入对语义相似结论进行聚类合并。
    若API调用失败，自动降级为基于字符重叠的简单相似度。
    """

    def __init__(self, embedding_model: str = "text-embedding-v2") -> None:
        self._embedding_model = embedding_model
        self._embedding_cache: Dict[str, list] = {}  # text -> embedding vector 缓存

    def _char_overlap_similarity(self, a: str, b: str) -> float:
        """基于字符集合重叠的简单相似度（降级方案）"""
        set_a = set(a.replace(" ", ""))
        set_b = set(b.replace(" ", ""))
        if not set_a or not set_b:
            return 0.0
        intersection = len(set_a & set_b)
        union = len(set_a | set_b)
        return intersection / union

    async def _encode_async(self, texts: List[str]) -> Optional[List[List[float]]]:
        """异步调用DashScope文本嵌入（在线程池中执行同步调用）"""
        return await asyncio.get_running_loop().run_in_executor(
            None, _call_text_embedding, texts, self._embedding_model
        )

    async def _get_embeddings_batch(self, texts: List[str]) -> Dict[str, list]:
        """批量获取文本嵌入向量，自动按_EMBEDDING_BATCH_SIZE分批，仅对未缓存文本发起API调用

        Returns:
            dict: text -> embedding vector（仅包含成功获取到的结果）
        """
        # 去重并筛选未缓存文本（保持顺序）
        seen: set = set()
        uncached: List[str] = []
        for t in texts:
            if t not in self._embedding_cache and t not in seen:
                uncached.append(t)
                seen.add(t)

        # 按批次分段调用API
        for start in range(0, len(uncached), _EMBEDDING_BATCH_SIZE):
            batch = uncached[start : start + _EMBEDDING_BATCH_SIZE]
            result = await self._encode_async(batch)
            if result:
                for text, vec in zip(batch, result):
                    self._embedding_cache[text] = vec

        # 返回所有请求文本的嵌入（从缓存读取）
        return {t: self._embedding_cache[t] for t in texts if t in self._embedding_cache}

    async def compute_semantic_hash(self, text: str) -> str:
        """计算文本的嵌入向量哈希，用于快速去重比对。
        嵌入失败时降级为字符级指纹（非语义，但仍可用于精确匹配去重）。
        """
        try:
            emb_map = await self._get_embeddings_batch([text])
            embedding = emb_map.get(text)
            if not embedding:
                raise ValueError("Failed to get embedding")
            # 取前8位浮点数拼接为字符串作为哈希
            return "|".join(f"{v:.6f}" for v in embedding[:8])
        except (ValueError, KeyError, RuntimeError, OSError) as e:
            logger.warning(f"compute_semantic_hash embedding failed, fallback to char fingerprint: {e}")
            # 降级：基于字符集合排序的确定性指纹
            chars = sorted(set(text.replace(" ", "")))
            return "char:" + "".join(chars)

    async def check_duplicate(
        self, text: str, existing_nodes: list, threshold: float = 0.85
    ) -> Tuple[bool, Optional[str]]:
        """实时检查单条文本是否与已有节点重复

        Args:
            text: 待检查的文本
            existing_nodes: 已有节点列表，每个节点需有 'label' 字段
            threshold: 相似度阈值，默认0.85

        Returns:
            (is_duplicate: bool, similar_node_id: str or None)
            如果重复返回 (True, 最相似节点的id)
            如果不重复返回 (False, None)
        """
        if not existing_nodes:
            return (False, None)

        try:
            # 收集所有需要嵌入的文本，一次性批量请求
            node_labels = [n.get("label", "") for n in existing_nodes if n.get("label")]
            all_texts = [text] + node_labels
            embeddings_map = await self._get_embeddings_batch(all_texts)

            text_embedding = embeddings_map.get(text)
            if not text_embedding:
                raise ValueError("Failed to get embedding for input text")

            max_sim = 0.0
            max_node_id: Optional[str] = None

            for node in existing_nodes:
                node_label = node.get("label", "")
                if not node_label:
                    continue
                node_embedding = embeddings_map.get(node_label)
                if not node_embedding:
                    continue
                sim = _cosine_similarity(text_embedding, node_embedding)
                if sim > max_sim:
                    max_sim = sim
                    max_node_id = node.get("id")

            if max_sim >= threshold:
                return (True, max_node_id)
            return (False, None)

        except (ValueError, KeyError, RuntimeError, OSError) as e:
            logger.warning(f"check_duplicate embedding failed, falling back to char overlap: {e}")
            # 降级：使用字符重叠相似度
            max_sim = 0.0
            max_node_id = None

            for node in existing_nodes:
                node_label = node.get("label", "")
                if not node_label:
                    continue
                sim = self._char_overlap_similarity(text, node_label)
                if sim > max_sim:
                    max_sim = sim
                    max_node_id = node.get("id")

            if max_sim >= threshold:
                return (True, max_node_id)
            return (False, None)

    def merge(
        self,
        conclusions: List[ProposedConclusion],
        threshold: float = 0.85,
    ) -> List[MergedConclusion]:
        """
        合并语义相似的结论（同步版本，内部使用字符重叠降级方案）。
        如需异步嵌入，请使用 merge_async。
        """
        return self._merge_with_embeddings(conclusions, embeddings=None, threshold=threshold)

    async def merge_async(
        self,
        conclusions: List[ProposedConclusion],
        threshold: float = 0.85,
    ) -> List[MergedConclusion]:
        """
        合并语义相似的结论（异步版本，使用DashScope嵌入）。
        若API调用失败则降级为字符重叠相似度。
        """
        if not conclusions:
            return []
        if len(conclusions) == 1:
            return [
                MergedConclusion(
                    text=conclusions[0].text,
                    source_agent_ids=[conclusions[0].agent_id],
                    original_texts=[conclusions[0].text],
                )
            ]
        texts = [c.text for c in conclusions]
        emb_map = await self._get_embeddings_batch(texts)
        embeddings = [emb_map.get(t) for t in texts]
        if not all(embeddings):
            embeddings = None  # 部分失败则整体降级
        return self._merge_with_embeddings(conclusions, embeddings, threshold)

    def _merge_with_embeddings(
        self,
        conclusions: List[ProposedConclusion],
        embeddings: Optional[List[List[float]]],
        threshold: float,
    ) -> List[MergedConclusion]:
        if not conclusions:
            return []

        if len(conclusions) == 1:
            return [
                MergedConclusion(
                    text=conclusions[0].text,
                    source_agent_ids=[conclusions[0].agent_id],
                    original_texts=[conclusions[0].text],
                )
            ]

        texts = [c.text for c in conclusions]

        # 贪心聚类
        assigned = [False] * len(conclusions)
        clusters: List[List[int]] = []

        for i in range(len(conclusions)):
            if assigned[i]:
                continue
            cluster = [i]
            assigned[i] = True
            for j in range(i + 1, len(conclusions)):
                if assigned[j]:
                    continue
                if embeddings is not None:
                    sim = _cosine_similarity(embeddings[i], embeddings[j])
                else:
                    sim = self._char_overlap_similarity(texts[i], texts[j])
                if sim >= threshold:
                    cluster.append(j)
                    assigned[j] = True
            clusters.append(cluster)

        merged_list: List[MergedConclusion] = []
        for cluster in clusters:
            cluster_conclusions = [conclusions[idx] for idx in cluster]
            merged_list.append(
                MergedConclusion(
                    text=cluster_conclusions[0].text,
                    source_agent_ids=[c.agent_id for c in cluster_conclusions],
                    original_texts=[c.text for c in cluster_conclusions],
                )
            )

        return merged_list
