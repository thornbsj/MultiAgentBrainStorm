#!/usr/bin/env python3
"""
AIBrainStorm CLI 调试工具

在后端已启动的情况下，通过命令行进入调试模式，逐步执行 LangGraph 节点，
查看 Agent 的 LLM 输入输出和知识图谱状态。

用法:
    python cli.py                       # 基础用法（连接 localhost:8000）
    python cli.py --host 0.0.0.0 -p 8000
    python cli.py --topic "讨论主题"     # 快速启动
    python cli.py --attach              # 附加到现有会话
    python cli.py --watch               # 观察模式（不暂停）
"""

import argparse
import asyncio
import os
import sys

from cli.models import CLIConfig, CLIMode
from cli.session import DebugSession


def parse_args() -> CLIConfig:
    parser = argparse.ArgumentParser(
        description="AIBrainStorm CLI 调试工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cli.py                       连接本地后端并创建新调试会话
  python cli.py -t "产品转化率优化"    指定主题快速启动
  python cli.py --attach              附加到已运行的会话
  python cli.py --watch               观察模式（仅显示事件流）

调试模式命令:
  /input [agent]   查看 LLM 输入
  /output [agent]  查看 LLM 输出
  /graph           查看知识图谱
  /status          查看会话状态
  /help            查看所有命令
  /quit            退出
        """,
    )

    parser.add_argument(
        "--host", "-H", default="localhost", help="后端地址 (默认: localhost)"
    )
    parser.add_argument(
        "--port", "-p", type=int,
        default=int(os.environ.get("BACKEND_PORT", "8001")),
        help="后端端口 (默认: 8001，可被 BACKEND_PORT 环境变量覆盖)"
    )
    parser.add_argument(
        "--topic", "-t", default=None, help="头脑风暴主题（跳过交互式输入）"
    )
    parser.add_argument(
        "--topic-description", "-d", default=None, help="主题详细描述（可选）"
    )
    parser.add_argument(
        "--warm-start", default=None, help="热启动思维锚点（可选，首轮Agent将以此为参考基准）"
    )
    parser.add_argument(
        "--attach", "-a", action="store_true", help="附加到现有运行中的会话"
    )
    parser.add_argument(
        "--watch", "-w", action="store_true", help="观察模式（不启用 debug_mode）"
    )
    parser.add_argument(
        "--no-color", action="store_true", help="禁用彩色输出"
    )
    parser.add_argument(
        "--auto", action="store_true",
        help="Auto 模式：自动生成主题描述、评分维度和 Agent，然后启动头脑风暴"
    )
    parser.add_argument(
        "--no-cache", action="store_true",
        help="禁用 DashScope 显式缓存（默认开启，可节省约 90%% Token 费用）"
    )

    args = parser.parse_args()

    mode = CLIMode.WATCH if args.watch else CLIMode.DEBUG

    return CLIConfig(
        host=args.host,
        port=args.port,
        mode=mode,
        topic=args.topic,
        topic_description=args.topic_description,
        warm_start_anchors=args.warm_start,
        attach=args.attach,
        no_color=args.no_color,
        auto_mode=args.auto,
        enable_explicit_cache=not args.no_cache,
    )


async def main():
    config = parse_args()
    session = DebugSession(config)
    await session.start()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n退出")
        sys.exit(0)
