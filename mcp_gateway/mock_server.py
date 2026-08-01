import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from mcp.server.mcpserver import MCPServer

VALID_MODES = {"idle", "patrol", "dock"}


@dataclass
class MockState:
    mode: str = "idle"
    nav_status: str = "idle"
    last_goal: Optional[dict] = None
    pose: dict = field(default_factory=lambda: {"x": 0.0, "y": 0.0, "yaw_rad": 0.0})
    looking_around: bool = False
    look_around_interrupt: threading.Event = field(default_factory=threading.Event)
    detect_call_count: int = 0
    detect_after_calls: int = 3


state = MockState()
mcp = MCPServer("limo-worker-mock")


@mcp.tool()
def get_perception() -> dict:
    """Perception: 카메라·맵 상태 스냅샷 (mock, 항상 고정값 반환)"""
    return {
        "last_frame_stamp": time.time(),
        "frame_size": {"width": 640, "height": 480},
        "map_stamp": time.time(),
        "map_info": {"width": 200, "height": 200, "resolution": 0.05},
    }


@mcp.tool()
def detect_objects() -> dict:
    """Reasoning: 객체 탐지 (mock) — 호출이 detect_after_calls번 쌓이면 사람을 '발견'한 것으로 시뮬레이션"""
    state.detect_call_count += 1
    if state.detect_call_count >= state.detect_after_calls:
        return {"detections": [{"class": "person", "confidence": 0.91, "bbox": [120, 80, 260, 400]}]}
    return {"detections": []}


@mcp.tool()
def plan_path(goal_x: float, goal_y: float) -> dict:
    """Reasoning: 경로 계획 (mock) — 시작점과 목표점을 잇는 2점짜리 경로만 반환"""
    start = state.pose
    return {"waypoints": [{"x": start["x"], "y": start["y"]}, {"x": goal_x, "y": goal_y}]}


@mcp.tool()
def query_context(question: str) -> dict:
    """Reasoning: RAG/KG 조회 (mock)"""
    return {"answer": f"(mock) no knowledge base connected yet: {question}"}


@mcp.tool()
def check_object_state(object_class: str, detections: list) -> dict:
    """Reasoning: 객체 상태 점검 (mock)"""
    if not detections:
        return {"state": None, "reason": "no detections given"}
    return {"state": {"object_class": object_class, "moving": False, "distance_m": 1.8}}


@mcp.tool()
def get_status() -> dict:
    """Action: 현재 위치, 내비게이션 상태, 모드를 반환 (mock)"""
    return {"mode": state.mode, "nav_status": state.nav_status, "pose": state.pose, "last_goal": state.last_goal}


@mcp.tool()
def navigate_to(x: float, y: float, frame: str = "map", yaw_deg: float = 0.0) -> dict:
    """Action: 목표 좌표로 이동 (mock) — 접수 여부만 즉시 반환, 1초 뒤 백그라운드에서 '도착' 처리"""
    state.last_goal = {"x": x, "y": y, "frame": frame, "yaw_deg": yaw_deg}
    state.nav_status = "navigating"

    def finish() -> None:
        time.sleep(1.0)
        state.pose = {"x": x, "y": y, "yaw_rad": 0.0}
        state.nav_status = "succeeded"

    threading.Thread(target=finish, daemon=True).start()
    return {"accepted": True}


@mcp.tool()
def set_mode(mode: str) -> dict:
    """Action: 임무 모드 전환 (mock)"""
    if mode not in VALID_MODES:
        return {"ok": False, "reason": f"unknown mode: {mode}"}
    state.mode = mode
    return {"ok": True, "mode": mode}


@mcp.tool()
def cancel_current_goal() -> dict:
    """Action: 진행 중인 목표 취소 (mock)"""
    if state.nav_status != "navigating":
        return {"cancelled": False, "reason": "no active goal"}
    state.nav_status = "cancelled"
    return {"cancelled": True}


@mcp.tool()
def look_around(steps: int = 8, step_deg: float = 45.0, step_duration: float = 1.0) -> dict:
    """Action: 제자리 스캔 (mock) — 백그라운드 스레드에서 스텝을 진행하는 척 함"""
    if state.looking_around:
        return {"started": False, "reason": "look_around already in progress"}

    state.look_around_interrupt.clear()
    state.looking_around = True

    def run() -> None:
        for _ in range(steps):
            if state.look_around_interrupt.is_set():
                break
            time.sleep(step_duration)
        state.looking_around = False

    threading.Thread(target=run, daemon=True).start()
    return {"started": True}


@mcp.tool()
def interrupt_look_around() -> dict:
    """Action: 진행 중인 look_around 중단 (mock)"""
    if not state.looking_around:
        return {"interrupted": False, "reason": "look_around not in progress"}
    state.look_around_interrupt.set()
    return {"interrupted": True}


@mcp.tool()
def is_looking_around() -> dict:
    """Action: look_around 진행 여부 (mock)"""
    return {"looking_around": state.looking_around}


if __name__ == "__main__":
    mcp.run(transport="stdio")
