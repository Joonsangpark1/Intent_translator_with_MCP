import threading

import rclpy
from rclpy.node import Node

from mcp.server.mcpserver import MCPServer

from action import ActionModule
from perception import PerceptionModule
from reasoning import ReasoningModule
from yolo_detector import make_yolo_detector


class LimoGatewayNode(Node):
    def __init__(self):
        super().__init__("limo_mcp_gateway")
        self.perception = PerceptionModule(self)
        self.action = ActionModule(self)
        self.reasoning = ReasoningModule(detect_fn=make_yolo_detector())


rclpy.init()
_node = LimoGatewayNode()
_spin_thread = threading.Thread(target=rclpy.spin, args=(_node,), daemon=True)
_spin_thread.start()

mcp = MCPServer("limo-worker")


@mcp.tool()
def get_perception() -> dict:
    """Perception: 카메라·맵 등 최근 획득 데이터의 캐시된 상태를 즉시 반환"""
    return _node.perception.snapshot()


@mcp.tool()
def detect_objects() -> dict:
    """Reasoning: 가장 최근 카메라 프레임에 대해 객체 탐지(YOLO 등)를 실행"""
    frame = _node.perception.state.last_frame
    if frame is None:
        return {"detections": None, "reason": "no frame received yet"}
    return _node.reasoning.detect_objects(frame)


@mcp.tool()
def plan_path(goal_x: float, goal_y: float) -> dict:
    """Reasoning: 현재 위치에서 목표까지 경로/행동 시퀀스를 계획 (CoT, RAG/KG 조회를 포함할 수 있음)"""
    start = _node.action.last_pose or {"x": 0.0, "y": 0.0}
    return _node.reasoning.plan_path(start, {"x": goal_x, "y": goal_y})


@mcp.tool()
def query_context(question: str) -> dict:
    """Reasoning: RAG/KG를 조회해 정책 판단에 필요한 맥락 정보를 반환"""
    return _node.reasoning.query_context(question)


@mcp.tool()
def look_around(steps: int = 8, step_deg: float = 45.0, step_duration: float = 1.0) -> dict:
    """Action: 제자리에서 회전하며 주변을 스캔 (비동기 시작, 완료를 기다리지 않음)"""
    return _node.action.look_around(steps, step_deg, step_duration)


@mcp.tool()
def interrupt_look_around() -> dict:
    """Action: 진행 중인 look_around 스캔을 중단"""
    return _node.action.interrupt_look_around()


@mcp.tool()
def is_looking_around() -> dict:
    """Action: look_around 스캔이 아직 진행 중인지 확인"""
    return {"looking_around": _node.action.is_looking_around()}


@mcp.tool()
def check_object_state(object_class: str, detections: list) -> dict:
    """Reasoning: 주어진 탐지 결과를 바탕으로 지정 객체 클래스의 상태(위치/움직임 등)를 점검"""
    return _node.reasoning.check_object_state(object_class, detections)


@mcp.tool()
def get_status() -> dict:
    """Action: 현재 위치, 내비게이션 상태, 모드를 반환"""
    a = _node.action
    return {"mode": a.mode, "nav_status": a.status, "pose": a.last_pose, "last_goal": a.last_goal}


@mcp.tool()
def navigate_to(x: float, y: float, frame: str = "map", yaw_deg: float = 0.0) -> dict:
    """Action: 지정 좌표로 Nav2 목표를 전송하고 접수 여부만 즉시 반환 (완료는 get_status로 폴링)"""
    return _node.action.send_goal(x, y, frame, yaw_deg)


@mcp.tool()
def set_mode(mode: str) -> dict:
    """Action: 임무 모드 전환 (idle / patrol / dock). idle, dock 전환 시 진행 중인 목표를 취소"""
    return _node.action.set_mode(mode)


@mcp.tool()
def cancel_current_goal() -> dict:
    """Action: 진행 중인 내비게이션 목표를 취소"""
    return _node.action.cancel_goal()


if __name__ == "__main__":
    mcp.run(transport="stdio")
