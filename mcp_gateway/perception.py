from dataclasses import dataclass
from typing import Optional

from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import Image


@dataclass
class PerceptionState:
    last_frame: Optional[Image] = None
    last_frame_stamp: Optional[float] = None
    frame_width: Optional[int] = None
    frame_height: Optional[int] = None
    map: Optional[OccupancyGrid] = None
    map_stamp: Optional[float] = None


class PerceptionModule:
    def __init__(self, node, image_topic: str = "image_raw", map_topic: str = "map"):
        self.state = PerceptionState()
        node.create_subscription(Image, image_topic, self._on_image, 1)
        node.create_subscription(OccupancyGrid, map_topic, self._on_map, 1)

    def _on_image(self, msg: Image) -> None:
        self.state.last_frame = msg
        self.state.last_frame_stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        self.state.frame_width = msg.width
        self.state.frame_height = msg.height

    def _on_map(self, msg: OccupancyGrid) -> None:
        self.state.map = msg
        self.state.map_stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

    def snapshot(self) -> dict:
        s = self.state
        frame_size = {"width": s.frame_width, "height": s.frame_height} if s.frame_width is not None else None
        map_info = None
        if s.map is not None:
            map_info = {
                "width": s.map.info.width,
                "height": s.map.info.height,
                "resolution": s.map.info.resolution,
            }
        return {
            "last_frame_stamp": s.last_frame_stamp,
            "frame_size": frame_size,
            "map_stamp": s.map_stamp,
            "map_info": map_info,
        }
