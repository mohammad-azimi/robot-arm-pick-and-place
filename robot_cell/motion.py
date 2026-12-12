"""Cartesian motion profiles and planar two-link kinematics."""

from dataclasses import dataclass
from math import acos, atan2, cos, dist, sin, sqrt

Point = tuple[float, float]
SHOULDER: Point = (0.0, 0.0)
LINKS = (0.60, 0.50)
PICK: Point = (-0.52, 0.22)
PLACE: Point = (0.62, 0.22)
HOME: Point = (0.0, 0.87)
CLEARANCE = 0.58
PICK_HOVER: Point = (PICK[0], CLEARANCE)
PLACE_HOVER: Point = (PLACE[0], CLEARANCE)


def inverse_kinematics(point: Point) -> tuple[float, float]:
    """Find shoulder and relative elbow angles on a fixed IK branch."""
    x, z = point
    upper, forearm = LINKS
    cosine = (x * x + z * z - upper * upper - forearm * forearm)
    cosine /= 2 * upper * forearm
    if not -1.0 - 1e-12 <= cosine <= 1.0 + 1e-12:
        raise ValueError(f"Unreachable tool position: {point}")
    elbow = -acos(max(-1.0, min(1.0, cosine)))
    shoulder = atan2(z, x) - atan2(forearm * sin(elbow), upper + forearm * cos(elbow))
    return shoulder, elbow


def forward_kinematics(shoulder: float, elbow: float) -> tuple[Point, Point]:
    """Return elbow and tool-center positions for the given angles."""
    upper, forearm = LINKS
    joint = upper * cos(shoulder), upper * sin(shoulder)
    tip = (
        joint[0] + forearm * cos(shoulder + elbow),
        joint[1] + forearm * sin(shoulder + elbow),
    )
    return joint, tip


@dataclass(frozen=True, slots=True)
class Motion:
    """Straight-line motion with a cubic rest-to-rest time law."""

    start: Point
    end: Point
    duration: float

    @classmethod
    def plan(cls, start: Point, end: Point, max_speed: float, acceleration: float) -> "Motion":
        distance = dist(start, end)
        # Peaks of 3u² − 2u³ are 1.5 for speed and 6 for acceleration.
        duration = max(1.5 * distance / max_speed, sqrt(6.0 * distance / acceleration))
        return cls(start, end, duration)

    def position(self, elapsed: float) -> Point:
        if elapsed <= 0.0:
            return self.start
        if elapsed >= self.duration:
            return self.end
        time_fraction = elapsed / self.duration
        fraction = time_fraction * time_fraction * (3.0 - 2.0 * time_fraction)
        return (
            self.start[0] + fraction * (self.end[0] - self.start[0]),
            self.start[1] + fraction * (self.end[1] - self.start[1]),
        )
