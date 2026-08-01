import asyncio
import pathlib
import sys

import anthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

GATEWAY_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "mcp_gateway" / "limo_mcp_server.py"

SYSTEM_PROMPT = (
    "당신은 LIMO 로봇의 상위 임무 관리자입니다. navigate_to, set_mode, "
    "cancel_current_goal, get_status 도구로 로봇을 제어합니다. costmap과 PID 같은 "
    "저수준 제어는 로봇 쪽(Worker)에서 이미 처리하므로, 좌표와 모드 수준의 결정만 내리세요."
)


async def run_manager(mission: str, model: str = "claude-opus-4-8") -> None:
    client = anthropic.AsyncAnthropic()
    params = StdioServerParameters(command=sys.executable, args=[str(GATEWAY_SCRIPT)])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_result = await session.list_tools()
            tools = [async_mcp_tool(t, session) for t in tools_result.tools]

            runner = client.beta.messages.tool_runner(
                model=model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=tools,
                messages=[{"role": "user", "content": mission}],
            )
            async for message in runner:
                for block in message.content:
                    if block.type == "text":
                        print(block.text)


if __name__ == "__main__":
    mission_text = sys.argv[1] if len(sys.argv) > 1 else "로봇을 (2.0, 1.0) 좌표로 이동시켜줘"
    asyncio.run(run_manager(mission_text))
