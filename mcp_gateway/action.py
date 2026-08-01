import math
import threading
import time
from typing import Optional

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped, Twist
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient

VALID_MODES = {"idle", "patrol", "dock"}


class ActionModule:
    def __init__(
        self,
        node,
        pose_topic: str = "amcl_pose",
        nav_action: str = "navigate_to_pose",
        cmd_vel_topic: str = "cmd_vel",
    ):
        self.status = "idle"
        self.mode = "idle"
        self.last_goal = None
        self.last_pose = None
        self.look_around_result = None
        self._goal_handle = None
        self._action_client = ActionClient(node, NavigateToPose, nav_action)
        self._cmd_vel_pub = node.create_publisher(Twist, cmd_vel_topic, 10)
        self._look_around_thread: Optional[threading.Thread] = None
        self._look_around_interrupt = threading.Event()
        node.create_subscription(PoseWithCovarianceStamped, pose_topic, self._on_pose, 10)

    def _on_pose(self, msg: PoseWithCovarianceStamped) -> None:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        self.last_pose = {"x": p.x, "y": p.y, "yaw_rad": yaw}

    def send_goal(self, x: float, y: float, frame: str, yaw_deg: float) -> dict:
        if not self._action_client.wait_for_server(timeout_sec=2.0):
            return {"accepted": False, "reason": "nav2 action server unavailable"}

        goal = NavigateToPose.Goal()
        goal.pose = self._make_pose(x, y, frame, yaw_deg)

        accepted_event = threading.Event()
        result_holder: dict = {}

        def on_goal_response(future) -> None:
            result_holder["goal_handle"] = future.result()
            accepted_event.set()

        send_future = self._action_client.send_goal_async(goal, feedback_callback=self._on_feedback)
        send_future.add_done_callback(on_goal_response)

        if not accepted_event.wait(timeout=5.0):
            return {"accepted": False, "reason": "timed out waiting for goal response"}

        goal_handle = result_holder.get("goal_handle")
        if goal_handle is None or not goal_handle.accepted:
            self.status = "rejected"
            return {"accepted": False, "reason": "goal rejected by action server"}

        self._goal_handle = goal_handle
        self.status = "navigating"
        self.last_goal = {"x": x, "y": y, "frame": frame, "yaw_deg": yaw_deg}

        result_future = goal_handle.get_result_async()
        result_future.add_done_callback(self._on_result)
        return {"accepted": True}

    def _on_feedback(self, feedback_msg) -> None:
        self.status = "navigating"

    def _on_result(self, future) -> None:
        result = future.result()
        self.status = "succeeded" if result.status == GoalStatus.STATUS_SUCCEEDED else "failed"
        self._goal_handle = None

    def cancel_goal(self) -> dict:
        if self._goal_handle is None:
            return {"cancelled": False, "reason": "no active goal"}
        self._goal_handle.cancel_goal_async()
        self._goal_handle = None
        self.status = "cancelled"
        return {"cancelled": True}

    def look_around(self, steps: int, step_deg: float, step_duration: float) -> dict:
        if self.is_looking_around():
            return {"started": False, "reason": "look_around already in progress"}

        self._look_around_interrupt.clear()
        self.look_around_result = None
        self.status = "looking_around"

        def run() -> None:
            completed = 0
            for _ in range(steps):
                if self._look_around_interrupt.is_set():
                    break
                self._turn_step(step_deg, step_duration)
                completed += 1
            self.look_around_result = {
                "completed_steps": completed,
                "requested_steps": steps,
                "interrupted": self._look_around_interrupt.is_set(),
            }
            self.status = "idle"

        self._look_around_thread = threading.Thread(target=run, daemon=True)
        self._look_around_thread.start()
        return {"started": True}

    def interrupt_look_around(self) -> dict:
        if not self.is_looking_around():
            return {"interrupted": False, "reason": "look_around not in progress"}
        self._look_around_interrupt.set()
        return {"interrupted": True}

    def is_looking_around(self) -> bool:
        return self._look_around_thread is not None and self._look_around_thread.is_alive()

    def _turn_step(self, step_deg: float, duration: float) -> None:
        twist = Twist()
        twist.angular.z = math.radians(step_deg) / duration
        self._cmd_vel_pub.publish(twist)
        time.sleep(duration)
        self._cmd_vel_pub.publish(Twist())

    def set_mode(self, mode: str) -> dict:
        if mode not in VALID_MODES:
            return {"ok": False, "reason": f"unknown mode: {mode}"}
        self.mode = mode
        if mode in ("idle", "dock"):
            self.cancel_goal()
        return {"ok": True, "mode": mode}

    @staticmethod
    def _make_pose(x: float, y: float, frame: str, yaw_deg: float) -> PoseStamped:
        pose = PoseStamped()
        pose.header.frame_id = frame
        yaw = math.radians(yaw_deg)
        pose.pose.position.x = x
        pose.pose.position.y = y
        pose.pose.orientation.z = math.sin(yaw / 2.0)
        pose.pose.orientation.w = math.cos(yaw / 2.0)
        return pose
