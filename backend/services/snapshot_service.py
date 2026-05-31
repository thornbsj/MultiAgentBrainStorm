"""会话快照服务：保存和恢复完整的会话状态（包括图谱、BrainStormState、LLM历史）"""
import json
import os
import shutil
from datetime import datetime
from typing import Any, Dict, List, Optional

import aiofiles

from config import app_config


class SnapshotService:
    """会话快照服务，用于调试模式下的状态保存和恢复"""

    def __init__(self, snapshots_dir: str = None) -> None:
        self._snapshots_dir = snapshots_dir or app_config.SESSION_SNAPSHOTS_DIR
        os.makedirs(self._snapshots_dir, exist_ok=True)

    async def save_snapshot(
        self,
        session_id: str,
        brain_storm_state: Dict[str, Any],
        graph_data: Dict[str, Any],
        llm_calls: List[Dict[str, Any]],
        action_log: List[Dict[str, Any]],
        snapshot_name: str = "",
        next_action: str = "",
    ) -> str:
        """
        保存完整的会话快照。

        Args:
            session_id: 会话ID
            brain_storm_state: LangGraph的完整状态（BrainStormState）
            graph_data: 知识图谱数据
            llm_calls: LLM调用历史
            action_log: Agent行动日志
            snapshot_name: 快照名称（可选，默认为时间戳）
            next_action: 下一步动作提示（如 continue_divergence, continue_convergence 等）

        Returns:
            快照文件路径
        """
        if not snapshot_name:
            snapshot_name = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 创建快照目录：snapshots_dir/session_id/snapshot_name/
        snapshot_dir = os.path.join(self._snapshots_dir, session_id, snapshot_name)
        os.makedirs(snapshot_dir, exist_ok=True)

        # 1. 保存 BrainStormState
        state_path = os.path.join(snapshot_dir, "state.json")
        await self._write_json(state_path, brain_storm_state)

        # 2. 保存知识图谱
        graph_path = os.path.join(snapshot_dir, "graph.json")
        await self._write_json(graph_path, graph_data)

        # 3. 保存 LLM 调用历史
        llm_path = os.path.join(snapshot_dir, "llm_calls.jsonl")
        await self._write_jsonl(llm_path, llm_calls)

        # 4. 保存行动日志
        action_path = os.path.join(snapshot_dir, "action_log.jsonl")
        await self._write_jsonl(action_path, action_log)

        # 5. 保存快照元数据
        meta = {
            "session_id": session_id,
            "snapshot_name": snapshot_name,
            "created_at": datetime.now().isoformat(),
            "next_action": next_action,
            "state_summary": {
                "phase": brain_storm_state.get("phase", ""),
                "round": brain_storm_state.get("round", 0),
                "div_round": brain_storm_state.get("div_round", 0),
                "topic": brain_storm_state.get("topic", ""),
                "eval_current_node_index": brain_storm_state.get("eval_current_node_index", 0),
                "eval_current_round": brain_storm_state.get("eval_current_round", 0),
                "eval_node_queue_length": len(brain_storm_state.get("eval_node_queue", [])),
                "current_macro_index": brain_storm_state.get("current_macro_index", 0),
                "current_micro_round": brain_storm_state.get("current_micro_round", 0),
                "no_new_ideas_streak": brain_storm_state.get("no_new_ideas_streak", 0),
                "waiting_for_confirmation": brain_storm_state.get("waiting_for_confirmation", False),
            },
            "stats": {
                "llm_calls_count": len(llm_calls),
                "action_log_count": len(action_log),
                "graph_nodes_count": len(graph_data.get("nodes", [])),
                "graph_edges_count": len(graph_data.get("edges", [])),
            },
        }
        meta_path = os.path.join(snapshot_dir, "meta.json")
        await self._write_json(meta_path, meta)

        return snapshot_dir

    async def load_snapshot(
        self,
        session_id: str,
        snapshot_name: str,
    ) -> Optional[Dict[str, Any]]:
        """
        加载会话快照。

        Args:
            session_id: 会话ID
            snapshot_name: 快照名称

        Returns:
            包含 state, graph, llm_calls, action_log, meta 的字典，如果快照不存在则返回 None
        """
        snapshot_dir = os.path.join(self._snapshots_dir, session_id, snapshot_name)

        if not os.path.exists(snapshot_dir):
            return None

        # 1. 加载 BrainStormState
        state_path = os.path.join(snapshot_dir, "state.json")
        if not os.path.exists(state_path):
            return None
        state = await self._read_json(state_path)

        # 2. 加载知识图谱
        graph_path = os.path.join(snapshot_dir, "graph.json")
        graph = await self._read_json(graph_path) if os.path.exists(graph_path) else {}

        # 3. 加载 LLM 调用历史
        llm_path = os.path.join(snapshot_dir, "llm_calls.jsonl")
        llm_calls = await self._read_jsonl(llm_path) if os.path.exists(llm_path) else []

        # 4. 加载行动日志
        action_path = os.path.join(snapshot_dir, "action_log.jsonl")
        action_log = await self._read_jsonl(action_path) if os.path.exists(action_path) else []

        # 5. 加载元数据
        meta_path = os.path.join(snapshot_dir, "meta.json")
        meta = await self._read_json(meta_path) if os.path.exists(meta_path) else {}

        return {
            "state": state,
            "graph": graph,
            "llm_calls": llm_calls,
            "action_log": action_log,
            "meta": meta,
            "snapshot_dir": snapshot_dir,
        }

    async def list_snapshots(self, session_id: str = "") -> List[Dict[str, Any]]:
        """
        列出所有快照。

        Args:
            session_id: 会话ID（可选，为空则列出所有会话的快照）

        Returns:
            快照元数据列表
        """
        snapshots = []

        if session_id:
            # 列出指定会话的所有快照
            session_dir = os.path.join(self._snapshots_dir, session_id)
            if os.path.exists(session_dir):
                for snapshot_name in os.listdir(session_dir):
                    meta_path = os.path.join(session_dir, snapshot_name, "meta.json")
                    if os.path.exists(meta_path):
                        meta = await self._read_json(meta_path)
                        if meta:
                            snapshots.append(meta)
        else:
            # 列出所有会话的所有快照
            if os.path.exists(self._snapshots_dir):
                for sid in os.listdir(self._snapshots_dir):
                    session_dir = os.path.join(self._snapshots_dir, sid)
                    if os.path.isdir(session_dir):
                        for snapshot_name in os.listdir(session_dir):
                            meta_path = os.path.join(session_dir, snapshot_name, "meta.json")
                            if os.path.exists(meta_path):
                                meta = await self._read_json(meta_path)
                                if meta:
                                    snapshots.append(meta)

        # 按创建时间排序（最新的在前）
        snapshots.sort(key=lambda s: s.get("created_at", ""), reverse=True)
        return snapshots

    async def delete_snapshot(self, session_id: str, snapshot_name: str) -> bool:
        """删除快照"""
        snapshot_dir = os.path.join(self._snapshots_dir, session_id, snapshot_name)
        if os.path.exists(snapshot_dir):
            shutil.rmtree(snapshot_dir)
            return True
        return False

    # ──────────────────────────── 内部工具 ────────────────────────────

    async def _write_json(self, path: str, data: Any) -> None:
        """写入 JSON 文件（原子写入）"""
        import tempfile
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

    async def _read_json(self, path: str) -> Optional[Any]:
        """读取 JSON 文件"""
        if not os.path.exists(path):
            return None
        async with aiofiles.open(path, "r", encoding="utf-8") as f:
            content = await f.read()
        return json.loads(content)

    async def _write_jsonl(self, path: str, records: List[Dict[str, Any]]) -> None:
        """写入 JSONL 文件"""
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            for record in records:
                line = json.dumps(record, ensure_ascii=False) + "\n"
                await f.write(line)

    async def _read_jsonl(self, path: str) -> List[Dict[str, Any]]:
        """读取 JSONL 文件"""
        if not os.path.exists(path):
            return []
        records = []
        async with aiofiles.open(path, "r", encoding="utf-8") as f:
            async for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return records
