from typing import List, Literal
from pydantic import BaseModel, ConfigDict, Field


class LLMParams(BaseModel):
    temperature: float = Field(default=1.0, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    presence_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)
    frequency_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)


class AgentMeta(BaseModel):
    """Agent元数据，从 config/agents/{id}/agent.json 加载"""
    # 允许同时使用字段名（jump_thinking）和别名（JumpThinking）填充，
    # 这样 agent.json 里写 "JumpThinking": true 和 Python 代码中通过字段名访问都有效。
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    personality: str
    avatar_url: str = ""
    llm_params: LLMParams = Field(default_factory=LLMParams)
    # 是否拥有“赦免权”：为 True 时，主持人需特别注重该 Agent 天马行空的想法，
    # 即使荒谬也尽量通过 add_node 收录入知识图谱。
    jump_thinking: bool = Field(default=False, alias="JumpThinking")


class AgentState(BaseModel):
    """Agent运行时状态"""
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    personality: str
    avatar_url: str = ""
    agent_dir: str = ""
    skills_manifest: str = ""
    skills_text: str = ""
    llm_params: LLMParams = Field(default_factory=LLMParams)
    working_memory: List[str] = Field(default_factory=list)
    personal_cache: List[str] = Field(default_factory=list)
    last_speech_round: int = 0
    status: Literal["idle", "speaking", "thinking", "voting"] = "idle"
    # 赦免权标识，从 AgentMeta 透传
    jump_thinking: bool = Field(default=False, alias="JumpThinking")

    @classmethod
    def from_meta(cls, meta: AgentMeta, agent_dir: str = "", skills_manifest: str = "", skills_text: str = "") -> "AgentState":
        return cls(
            id=meta.id,
            name=meta.name,
            personality=meta.personality,
            avatar_url=meta.avatar_url,
            agent_dir=agent_dir,
            skills_manifest=skills_manifest,
            skills_text=skills_text,
            llm_params=meta.llm_params,
            jump_thinking=meta.jump_thinking,
        )
