import json
import os
import tempfile
from typing import List, Optional

import aiofiles

from models.agent import AgentState
from models.graph_models import KnowledgeGraph


class PersistService:
    """JSON文件持久化服务，保存/恢复图谱和Agent状态"""

    def __init__(
        self,
        graph_path: str,
        agents_state_path: str,
        session_meta_path: str,
    ) -> None:
        self._graph_path = graph_path
        self._agents_state_path = agents_state_path
        self._session_meta_path = session_meta_path

    # ──────────────────────────── 知识图谱 ────────────────────────────

    async def save_graph(self, graph: KnowledgeGraph) -> None:
        await self._write_json(self._graph_path, graph.model_dump())

    async def load_graph(self) -> Optional[KnowledgeGraph]:
        data = await self._read_json(self._graph_path)
        if data is None:
            return None
        return KnowledgeGraph(**data)

    # ──────────────────────────── Agent状态 ────────────────────────────

    async def save_agents_state(self, agents: List[AgentState]) -> None:
        await self._write_json(
            self._agents_state_path,
            [a.model_dump() for a in agents],
        )

    async def load_agents_state(self) -> Optional[List[AgentState]]:
        data = await self._read_json(self._agents_state_path)
        if data is None:
            return None
        return [AgentState(**item) for item in data]

    # ──────────────────────────── 会话元数据 ────────────────────────────

    async def save_session_meta(self, round: int, mode: str, topic: str = "") -> None:
        await self._write_json(
            self._session_meta_path,
            {"round": round, "mode": mode, "topic": topic},
        )

    async def load_session_meta(self) -> dict:
        data = await self._read_json(self._session_meta_path)
        return data or {"round": 0, "mode": "diverge", "topic": ""}

    # ──────────────────────────── 内部工具 ────────────────────────────

    async def _write_json(self, path: str, data) -> None:
        dir_path = os.path.dirname(path)
        os.makedirs(dir_path, exist_ok=True)
        content = json.dumps(data, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=dir_path, suffix=".tmp")
        try:
            async with aiofiles.open(fd, "w", encoding="utf-8", closefd=True) as f:
                await f.write(content)
                await f.flush()
            os.replace(tmp_path, path)
        except BaseException:
            os.unlink(tmp_path)
            raise

    async def _read_json(self, path: str):
        if not os.path.exists(path):
            return None
        async with aiofiles.open(path, "r", encoding="utf-8") as f:
            content = await f.read()
        return json.loads(content)
