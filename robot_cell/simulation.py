"""Event calendar for a single robot with a finite FIFO input buffer."""

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, fields
from enum import Enum
from math import ceil, isfinite
from random import Random
from statistics import mean

from .motion import (
    HOME, PICK, PICK_HOVER, PLACE, PLACE_HOVER, Motion, Point,
    forward_kinematics, inverse_kinematics,
)


class Policy(str, Enum):
    RETURN_HOME = "return_home"
    STAY_AT_PLACE = "stay_at_place"


@dataclass(frozen=True, slots=True)
class Config:
    horizon: float = 180.0
    arrival_interval: float = 7.0
    jitter: float = 0.15
    buffer_capacity: int = 4
    seed: int = 42
    empty_speed: float = 1.15
    loaded_speed: float = 0.80
    acceleration: float = 3.0
    grip_time: float = 0.28
    release_time: float = 0.22

    def __post_init__(self) -> None:
        bounds = {
            "horizon": (0.1, 1800.0),
            "arrival_interval": (0.2, 3600.0),
            "jitter": (0.0, 0.95),
            "buffer_capacity": (0, 200),
            "seed": (0, 2**32 - 1),
            "empty_speed": (0.05, 5.0),
            "loaded_speed": (0.05, 5.0),
            "acceleration": (0.05, 20.0),
            "grip_time": (0.01, 10.0),
            "release_time": (0.01, 10.0),
        }
        for field in fields(self):
            value = getattr(self, field.name)
            lower, upper = bounds[field.name]
            integer = field.name in ("buffer_capacity", "seed")
            valid_type = type(value) is int if integer else type(value) in (int, float)
            if not valid_type or not lower <= value <= upper:
                raise ValueError(f"{field.name} must be {'an integer' if integer else 'a number'} "
                                 f"between {lower} and {upper}.")
        if self.horizon / (self.arrival_interval * (1.0 - self.jitter)) > 20_000:
            raise ValueError("Choose a shorter horizon or a less frequent arrival schedule.")


@dataclass(slots=True)
class Part:
    part_id: int
    arrival_s: float
    rejected: bool = False
    started_s: float | None = None
    picked_s: float | None = None
    released_s: float | None = None
    ready_s: float | None = None

    @property
    def status(self) -> str:
        if self.rejected:
            return "rejected"
        if self.released_s is not None:
            return "completed"
        if self.started_s is not None:
            return "in_process"
        return "queued"


@dataclass(frozen=True, slots=True)
class Phase:
    name: str
    start_s: float
    end_s: float
    motion: Motion
    loaded: bool
    part_id: int


@dataclass(frozen=True, slots=True)
class Event:
    time_s: float
    kind: str
    part_id: int
    phase: str
    queue: int
    arrivals: int
    completed: int
    rejected: int


@dataclass(slots=True)
class Run:
    config: Config
    policy: Policy
    parts: list[Part]
    events: list[Event]
    phases: list[Phase]

    def metrics(self) -> dict:
        completed = [part for part in self.parts if part.released_s is not None]
        waits = sorted(part.started_s - part.arrival_s for part in completed)
        flows = [part.released_s - part.arrival_s for part in completed]
        finished_cycles = [part.ready_s - part.started_s for part in self.parts
                           if part.ready_s is not None]
        stats = self.events[-1]
        horizon = self.config.horizon
        queue_area = sum(left.queue * (right.time_s - left.time_s)
                         for left, right in zip(self.events, self.events[1:]))
        busy_time = sum(min(phase.end_s, horizon) - phase.start_s for phase in self.phases)
        return {
            "policy": self.policy.value,
            "horizon_s": horizon,
            "arrivals": stats.arrivals,
            "completed": stats.completed,
            "rejected": stats.rejected,
            "unfinished": stats.arrivals - stats.completed - stats.rejected,
            "queued_at_end": stats.queue,
            "throughput_per_min": stats.completed * 60 / horizon,
            "mean_wait_s": mean(waits) if waits else None,
            "p95_wait_s": waits[ceil(0.95 * len(waits)) - 1] if waits else None,
            "mean_flow_s": mean(flows) if flows else None,
            "mean_cycle_s": mean(finished_cycles) if finished_cycles else None,
            "utilization_pct": 100 * busy_time / horizon,
            "mean_queue": queue_area / horizon,
            "peak_queue": max(event.queue for event in self.events),
        }

    def playback(self, fps: int = 12) -> dict:
        """Sample exact planned positions including every event boundary."""
        horizon = self.config.horizon
        event_times = [event.time_s for event in self.events]
        starts = [phase.start_s for phase in self.phases]
        times = set(event_times)
        times.update(index / fps for index in range(ceil(horizon * fps)))
        frames = []
        for instant in sorted(times):
            event = self.events[bisect_right(event_times, instant) - 1]
            phase_index = bisect_right(starts, instant) - 1
            if phase_index < 0:
                position, name, part_id, loaded = HOME, "idle", None, False
            else:
                phase = self.phases[phase_index]
                if instant < phase.end_s:
                    position = phase.motion.position(instant - phase.start_s)
                    name, part_id, loaded = phase.name, phase.part_id, phase.loaded
                else:
                    position, name, part_id, loaded = phase.motion.end, "idle", None, False
            elbow, tip = forward_kinematics(*inverse_kinematics(position))
            # Compact arrays keep a long run small enough for responsive playback.
            frames.append([
                instant, *(round(value, 5) for value in (*elbow, *tip)),
                name, part_id, loaded, event.queue, event.completed, event.rejected,
            ])
        return {"metrics": self.metrics(), "frames": frames}


def arrival_times(config: Config) -> tuple[float, ...]:
    """Generate one seeded arrival stream to reuse across both policies."""
    rng = Random(config.seed)
    arrivals = []
    instant = 0.0
    while instant <= config.horizon:
        arrivals.append(instant)
        instant += config.arrival_interval * (1 + config.jitter * rng.uniform(-1, 1))
    return tuple(arrivals)


def plan_cycle(config: Config, start: Point, policy: Policy) -> list[tuple[str, Motion, bool]]:
    def move(name: str, origin: Point, target: Point,
             loaded: bool = False) -> tuple[str, Motion, bool]:
        speed = config.loaded_speed if loaded else config.empty_speed
        return name, Motion.plan(origin, target, speed, config.acceleration), loaded

    cycle = [
        move("approach", start, PICK_HOVER),
        move("lower_pick", PICK_HOVER, PICK),
        ("grip", Motion(PICK, PICK, config.grip_time), False),
        move("lift", PICK, PICK_HOVER, loaded=True),
        move("transfer", PICK_HOVER, PLACE_HOVER, loaded=True),
        move("lower_place", PLACE_HOVER, PLACE, loaded=True),
        ("release", Motion(PLACE, PLACE, config.release_time), True),
        move("retract", PLACE, PLACE_HOVER),
    ]
    if policy == Policy.RETURN_HOME:
        cycle.append(move("return_home", PLACE_HOVER, HOME))
    return cycle


def simulate(
    config: Config, policy: Policy, arrivals: tuple[float, ...] | None = None,
) -> Run:
    """Advance exactly to arrivals and phase ends, stopping at the horizon."""
    policy = Policy(policy)
    schedule = arrival_times(config) if arrivals is None else tuple(arrivals)
    if any(not isfinite(t) or not 0 <= t <= config.horizon for t in schedule):
        raise ValueError("Arrival times must be finite and within the horizon.")
    if any(left > right for left, right in zip(schedule, schedule[1:])):
        raise ValueError("Arrival times must be sorted.")

    run = Run(config, policy, [], [], [])
    waiting: deque[Part] = deque()
    remaining_steps: deque[tuple[str, Motion, bool]] = deque()
    active = None
    phase = None
    pose = HOME
    seen = placed = rejected = 0
    arrival_index = 0

    def record(time_s: float, kind: str, part_id: int = 0, name: str = "") -> None:
        run.events.append(Event(time_s, kind, part_id, name, len(waiting),
                                seen, placed, rejected))

    def advance_phase(time_s: float) -> None:
        nonlocal phase
        name, movement, loaded = remaining_steps.popleft()
        phase = Phase(name, time_s, time_s + movement.duration, movement, loaded,
                      active.part_id)
        run.phases.append(phase)
        record(time_s, "phase_start", active.part_id, name)

    def dispatch(part: Part, time_s: float) -> None:
        nonlocal active
        active = part
        part.started_s = time_s
        remaining_steps.extend(plan_cycle(config, pose, policy))
        record(time_s, "started", part.part_id)
        advance_phase(time_s)

    record(0.0, "run_start")
    while True:
        arrival_s = schedule[arrival_index] if arrival_index < len(schedule) else float("inf")
        boundary_s = phase.end_s if phase is not None else float("inf")
        time_s = min(arrival_s, boundary_s)
        if time_s > config.horizon:
            break

        # A phase finish and any queued dispatch take priority at equal times.
        if boundary_s <= arrival_s:
            pose = phase.motion.end
            if phase.name == "grip":
                active.picked_s = time_s
                record(time_s, "picked", active.part_id, phase.name)
            elif phase.name == "release":
                active.released_s = time_s
                placed += 1
                record(time_s, "placed", active.part_id, phase.name)
            if remaining_steps:
                advance_phase(time_s)
            else:
                active.ready_s = time_s
                record(time_s, "robot_ready", active.part_id, phase.name)
                active = phase = None
                if waiting:
                    dispatch(waiting.popleft(), time_s)
            continue

        arrival_index += 1
        seen += 1
        part = Part(seen, time_s)
        run.parts.append(part)
        if active is None:
            record(time_s, "arrived", part.part_id)
            dispatch(part, time_s)
        elif len(waiting) < config.buffer_capacity:
            waiting.append(part)
            record(time_s, "queued", part.part_id)
        else:
            part.rejected = True
            rejected += 1
            record(time_s, "rejected", part.part_id)

    record(config.horizon, "run_end")
    return run


def compare(config: Config) -> list[Run]:
    schedule = arrival_times(config)
    return [simulate(config, policy, schedule) for policy in Policy]
