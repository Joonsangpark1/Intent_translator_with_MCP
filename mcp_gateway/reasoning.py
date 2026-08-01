from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from typing import Callable

DetectFn = Callable[[object], list]
PlanFn = Callable[[dict, dict], list]
ContextQueryFn = Callable[[str], str]
StateCheckFn = Callable[[str, list], dict]


def _no_op_detect(_frame) -> list:
    return []


def _no_op_plan(_start: dict, _goal: dict) -> list:
    return []


def _no_op_query_context(_question: str) -> str:
    return ""


def _no_op_check_state(_object_class: str, _detections: list) -> dict:
    return {}


class ReasoningModule:
    def __init__(
        self,
        detect_fn: DetectFn = _no_op_detect,
        plan_fn: PlanFn = _no_op_plan,
        query_context_fn: ContextQueryFn = _no_op_query_context,
        check_state_fn: StateCheckFn = _no_op_check_state,
        max_workers: int = 2,
    ):
        self._detect_fn = detect_fn
        self._plan_fn = plan_fn
        self._query_context_fn = query_context_fn
        self._check_state_fn = check_state_fn
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def detect_objects(self, frame, timeout: float = 5.0) -> dict:
        future = self._pool.submit(self._detect_fn, frame)
        try:
            return {"detections": future.result(timeout=timeout)}
        except FutureTimeoutError:
            return {"detections": None, "reason": "detection timed out"}

    def plan_path(self, start: dict, goal: dict, timeout: float = 10.0) -> dict:
        future = self._pool.submit(self._plan_fn, start, goal)
        try:
            return {"waypoints": future.result(timeout=timeout)}
        except FutureTimeoutError:
            return {"waypoints": None, "reason": "planning timed out"}

    def query_context(self, question: str, timeout: float = 15.0) -> dict:
        future = self._pool.submit(self._query_context_fn, question)
        try:
            return {"answer": future.result(timeout=timeout)}
        except FutureTimeoutError:
            return {"answer": None, "reason": "context query timed out"}

    def check_object_state(self, object_class: str, detections: list, timeout: float = 5.0) -> dict:
        future = self._pool.submit(self._check_state_fn, object_class, detections)
        try:
            return {"state": future.result(timeout=timeout)}
        except FutureTimeoutError:
            return {"state": None, "reason": "state check timed out"}
