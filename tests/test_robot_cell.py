"""Regression cases for motion, release timing, and event ordering."""

from dataclasses import replace
from math import dist
import unittest

from robot_cell.motion import (
    CLEARANCE, HOME, LINKS, PICK, PLACE, Motion, forward_kinematics, inverse_kinematics,
)
from robot_cell.simulation import Config, Policy, compare, plan_cycle, simulate


class MotionTest(unittest.TestCase):
    def test_inverse_kinematics_along_all_segments(self):
        for policy in Policy:
            for start in (HOME, (PLACE[0], CLEARANCE)):
                for _, movement, _ in plan_cycle(Config(), start, policy):
                    for step in range(21):
                        point = movement.position(movement.duration * step / 20)
                        elbow, tip = forward_kinematics(*inverse_kinematics(point))
                        self.assertLess(dist(tip, point), 1e-10)
                        self.assertAlmostEqual(dist((0, 0), elbow), LINKS[0])
                        self.assertAlmostEqual(dist(elbow, tip), LINKS[1])

    def test_speed_and_acceleration_bounds(self):
        for end in [(0.01, 0.02), (1.14, 0.0), (0.0, 0.0)]:
            speed, acceleration = 0.8, 3.0
            move = Motion.plan((0.0, 0.0), end, speed, acceleration)
            length = dist(move.start, move.end)
            self.assertEqual(move.position(0.0), move.start)
            self.assertEqual(move.position(move.duration), move.end)
            if length:
                self.assertLessEqual(1.5 * length / move.duration, speed + 1e-12)
                self.assertLessEqual(6 * length / move.duration**2, acceleration + 1e-12)
                self.assertAlmostEqual(dist(move.start, move.position(move.duration / 2)),
                                       length / 2)
        with self.assertRaises(ValueError):
            inverse_kinematics((2.0, 0.0))

    def test_gripper_attaches_at_pick_and_detaches_at_place(self):
        run = simulate(Config(), Policy.STAY_AT_PLACE, (0.0,))
        part = run.parts[0]
        frames = {row[0]: row for row in run.playback()["frames"]}
        picked = frames[part.picked_s]
        placed = frames[part.released_s]
        self.assertEqual(tuple(picked[3:5]), PICK)
        self.assertTrue(picked[7])
        self.assertEqual(tuple(placed[3:5]), PLACE)
        self.assertFalse(placed[7])
        self.assertEqual(placed[9], 1)
        self.assertGreater(part.ready_s, part.released_s)


class SimulationTest(unittest.TestCase):
    def test_fifo_rejection_and_cycle_end_tie(self):
        config = Config(buffer_capacity=1)
        first = simulate(config, Policy.RETURN_HOME, (0.0,)).parts[0]
        run = simulate(config, Policy.RETURN_HOME, (0.0, 0.1, 0.2, first.ready_s))
        parts = run.parts
        self.assertEqual([part.status for part in parts],
                         ["completed", "completed", "rejected", "completed"])
        self.assertEqual(parts[1].started_s, first.ready_s)
        self.assertGreater(parts[3].started_s, parts[1].started_s)
        self.assertEqual(run.metrics()["peak_queue"], 1)

    def test_capacity_zero_accepts_at_ready_time(self):
        config = Config(buffer_capacity=0)
        first = simulate(config, Policy.STAY_AT_PLACE, (0.0,)).parts[0]
        run = simulate(config, Policy.STAY_AT_PLACE, (0.0, 1.0, first.ready_s))
        self.assertTrue(run.parts[1].rejected)
        self.assertEqual(run.parts[2].started_s, first.ready_s)
        self.assertEqual(run.metrics()["peak_queue"], 0)

    def test_release_is_counted_even_if_horizon_cuts_off_retract(self):
        config = Config()
        release = simulate(config, Policy.RETURN_HOME, (0.0,)).parts[0].released_s
        run = simulate(replace(config, horizon=release), Policy.RETURN_HOME, (0.0,))
        metrics = run.metrics()
        self.assertEqual(metrics["completed"], 1)
        self.assertIsNone(metrics["mean_cycle_s"])
        self.assertEqual(metrics["unfinished"], 0)
        self.assertAlmostEqual(metrics["utilization_pct"], 100)

    def test_nominal_replay_is_reproducible_and_balanced(self):
        config = Config()
        runs = compare(config)
        self.assertEqual(runs, compare(config))
        self.assertEqual([part.arrival_s for part in runs[0].parts],
                         [part.arrival_s for part in runs[1].parts])
        self.assertEqual([run.metrics()["completed"] for run in runs], [21, 24])
        for run in runs:
            result = run.metrics()
            self.assertEqual(result["arrivals"],
                             result["completed"] + result["rejected"] + result["unfinished"])
            self.assertLessEqual(result["peak_queue"], config.buffer_capacity)
            self.assertLessEqual(result["utilization_pct"], 100 + 1e-10)

    def test_empty_and_censored_runs_return_defined_metrics(self):
        empty = simulate(Config(), Policy.RETURN_HOME, ())
        self.assertEqual(empty.metrics()["utilization_pct"], 0)
        self.assertIsNone(empty.metrics()["mean_wait_s"])
        cutoff = compare(Config(horizon=0.1))[0]
        self.assertEqual(cutoff.metrics()["unfinished"], 1)
        self.assertIsNone(cutoff.metrics()["mean_wait_s"])

    def test_invalid_inputs_are_rejected(self):
        for values in ({"jitter": 1.0}, {"seed": True}, {"horizon": float("nan")},
                       {"buffer_capacity": 1.5}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Config(**values)
        with self.assertRaises(ValueError):
            simulate(Config(), Policy.RETURN_HOME, (3.0, 2.0))


if __name__ == "__main__":
    unittest.main()
