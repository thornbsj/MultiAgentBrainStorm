"""Dimension, scoring, and auto-generation commands."""

from .dimensions import _interactive_dimension_config, cmd_eval_dimensions
from .scoring import cmd_score_graph
from .agent_dims import cmd_agent_dims
from .auto_gen import _get_topic_for_gen, cmd_gen_desc, cmd_gen_warm, cmd_gen_dims, cmd_auto

__all__ = [
    "_interactive_dimension_config",
    "cmd_eval_dimensions",
    "cmd_score_graph",
    "cmd_agent_dims",
    "_get_topic_for_gen",
    "cmd_gen_desc",
    "cmd_gen_warm",
    "cmd_gen_dims",
    "cmd_auto",
]
