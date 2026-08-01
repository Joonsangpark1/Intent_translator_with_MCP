import argparse
import asyncio
import json
import pathlib
import sys
import time
from datetime import datetime, timezone
from typing import Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

GATEWAY_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "mcp_gateway" / "limo_mcp_server.py"
LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"


def resolve(value, context):
    if isinstance(value, str) and value.startswith("$"):
        node = context
        for key in value[1:].split("."):
            node = node[key]
        return node
    if isinstance(value, dict):
        return {k: resolve(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, context) for v in value]
    return value


def default_next(order: list, current_id: str) -> Optional[str]:
    idx = order.index(current_id)
    return order[idx + 1] if idx + 1 < len(order) else None


async def call_tool(session: ClientSession, name: str, args: dict) -> dict:
    result = await session.call_tool(name, args)
    if result.structured_content is not None:
        return result.structured_content
    text = "".join(block.text for block in result.content if block.type == "text")
    return json.loads(text) if text else {}


async def execute(scenario: dict, session: ClientSession, log_path: pathlib.Path) -> dict:
    steps = scenario["steps"]
    steps_by_id = {s["id"]: s for s in steps}
    order = [s["id"] for s in steps]
    context = {"input": scenario["input"]}
    trace = []

    def log(entry: dict) -> None:
        entry["ts"] = datetime.now(timezone.utc).isoformat()
        trace.append(entry)
        print(f"[{entry['ts']}] {entry['step']} :: {entry['tool']} -> {entry['result']}")

    current_id = order[0]

    while current_id not in (None, "success", "fail"):
        step = steps_by_id[current_id]
        step_type = step["type"]

        if step_type == "call":
            args = resolve(step.get("args", {}), context)
            result = await call_tool(session, step["tool"], args)
            context[step["id"]] = {"result": result}
            log({"step": step["id"], "tool": step["tool"], "args": args, "result": result})
            current_id = step.get("next", default_next(order, current_id))

        elif step_type == "poll_until_match":
            args = resolve(step.get("args", {}), context)
            target = resolve(step["match"]["target"], context)
            match_field = step["match"]["field"]
            class_field = step["match"]["class_field"]
            stop_when = step.get("stop_when")
            deadline = time.monotonic() + step["timeout"]
            matched = None

            while time.monotonic() < deadline:
                result = await call_tool(session, step["tool"], args)
                log({"step": step["id"], "tool": step["tool"], "args": args, "result": result})

                for det in result.get(match_field) or []:
                    if det.get(class_field) == target:
                        matched = det
                        break
                if matched:
                    break

                if stop_when:
                    stop_result = await call_tool(session, stop_when["tool"], {})
                    log(
                        {
                            "step": f"{step['id']}.stop_check",
                            "tool": stop_when["tool"],
                            "args": {},
                            "result": stop_result,
                        }
                    )
                    if stop_result.get(stop_when["field"]) == stop_when["equals"]:
                        break

                await asyncio.sleep(step["poll_interval"])

            if matched and "interrupt" in step:
                interrupt_result = await call_tool(session, step["interrupt"]["tool"], {})
                log(
                    {
                        "step": f"{step['id']}.interrupt",
                        "tool": step["interrupt"]["tool"],
                        "args": {},
                        "result": interrupt_result,
                    }
                )

            context[step["id"]] = {
                "matched": matched is not None,
                "matched_detections": [matched] if matched else [],
            }
            log({"step": step["id"], "tool": "poll_until_match.summary", "args": {}, "result": context[step["id"]]})
            current_id = step.get("next", default_next(order, current_id))

        elif step_type == "branch":
            condition_value = resolve(f"${step['condition']}", context)
            current_id = step["on_true"] if condition_value else step["on_false"]

        else:
            raise ValueError(f"unknown step type: {step_type}")

    outcome = current_id if current_id in ("success", "fail") else "completed"
    final = {
        "scenario_id": scenario["scenario_id"],
        "input": scenario["input"],
        "outcome": outcome,
        "error": scenario.get("fail", {}).get("error") if outcome == "fail" else None,
        "trace": trace,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"scenario finished: outcome={outcome}, log written to {log_path}")
    return final


async def run_scenario(scenario: dict, gateway_script: pathlib.Path = GATEWAY_SCRIPT) -> dict:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = LOG_DIR / f"{scenario['scenario_id']}_{run_id}.json"

    params = StdioServerParameters(command=sys.executable, args=[str(gateway_script)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await execute(scenario, session, log_path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario_path")
    parser.add_argument(
        "--gateway",
        default=str(GATEWAY_SCRIPT),
        help="MCP gateway script to spawn (defaults to the real ROS2 gateway; point at mock_server.py to test without hardware)",
    )
    parsed_args = parser.parse_args()
    scenario_data = json.loads(pathlib.Path(parsed_args.scenario_path).read_text(encoding="utf-8"))
    asyncio.run(run_scenario(scenario_data, pathlib.Path(parsed_args.gateway)))
