# Robotic Pick-and-Place

A discrete-event Python simulator for a planar pick-and-place workcell. It models a two-link arm with inverse kinematics and a finite FIFO input buffer. The browser dashboard compares two policies on the same arrival stream. **Return home** clears the outfeed and returns to a fixed pose. **Stay at place** clears the outfeed and waits above the placement station.

![Python dashboard showing the robot arm pick up an orange part, release it at the outfeed, and return home](docs/robot-arm-demo.gif)

*First cycle under Return home in the nominal run with seed 42. The first placement is recorded at 6.27 s.*

## Run the dashboard

The simulator uses the Python 3.10+ standard library and runs on a local browser. From the project folder in Windows Command Prompt:

```cmd
py -3.12 -m robot_cell serve --open
```

On macOS or Linux, replace `py -3.12` with `python3`. If your default browser does not open, visit [127.0.0.1:8000](http://127.0.0.1:8000/). Use `--port 8001` if port 8000 is occupied.

1. Choose a demand preset or change the arrival interval, duration, seed, and buffer.
2. Select **Run comparison** to send one configuration to the Python simulator for both policies.
3. Switch policies in **Workcell playback**. Use **Play**, **Next event**, or the time slider to inspect motion, queueing, and placement.
4. Switch the comparison plot between cumulative placements and waiting parts. Export the summary or the active policy's event log as CSV.

To generate an offline replay that opens as a single file in any modern browser:

```cmd
py -3.12 -m robot_cell demo --config examples/nominal.json
```

## Model

- Parts arrive through a seeded synthetic schedule. The first arrives at time zero. With mean interarrival time `m` and jitter fraction `j`, later gaps are `m × (1 + j × U[-1, 1])`.
- One robot processes parts in FIFO order. The waiting buffer excludes the active part. A full buffer rejects a new arrival. At a tie, the robot finishes its phase and dispatches any waiting part before handling the new arrival.
- The two-link arm uses analytic inverse kinematics. Each motion follows a straight Cartesian segment with a cubic time law whose peak tool speed and acceleration respect the configured bounds. A loaded part travels horizontally at the clearance waypoint height.
- A part is completed when the release dwell ends. The robot remains busy through retract and, under Return home, the trip to the home pose. Mean wait and flow time use placed parts. Mean robot cycle uses cycles that have reached the ready state at the fixed horizon.
- The model uses a fixed planar workspace, perfect gripping and an unlimited outfeed. It abstracts robot dynamics, collisions, conveyor travel times and hardware I/O.

The application studies the robotic-arm control task from the [AnyLogic Cloud Robotic Arm example](https://cloud.anylogic.com/model/3d6bf8aa-2bd5-444d-8cac-6b5ac24b7a2a?mode=SETTINGS). The [AnyLogic modelling article](https://www.anylogic.com/blog/a-robotic-arm-model-gradual-optimization-with-anylogic/) describes the stages from service-time abstraction to articulated motion. The [Noorjax library documentation](https://noorjax.com/en/blog/robotic-arm-library/) describes the embedded queue, load/unload dwell and two release options used to frame the policy comparison. The [AnyLogic Demo Models guide](https://anylogic.help/anylogic/introduction/demo-models.html) explains access to Cloud and desktop examples. This independent Python model uses synthetic parameters and generates its own results.

## Reproduce the results

```cmd
py -3.12 -m robot_cell compare --config examples/nominal.json --output runs/nominal
py -3.12 -m robot_cell experiments --output runs/study
py -3.12 -m unittest discover -s tests -v
```

In the 180 s nominal run with seed 42, both policies received 27 arrivals.

| Measure | Return home | Stay at place |
| --- | ---: | ---: |
| Parts placed | 21 | 24 |
| Parts rejected | 1 | 0 |
| Unfinished at horizon | 5 | 3 |
| Throughput (parts/min) | 7.00 | 8.00 |
| Mean wait of placed parts (s) | 15.21 | 8.47 |
| Mean flow time of placed parts (s) | 21.48 | 15.14 |

The scenario study uses 10 matched seeds (42–51) per demand level and a 360 s horizon. At nominal demand, throughput averaged 7.17 versus 7.83 parts/min, and mean waiting fell from 21.97 to 13.31 s. At light demand, both policies placed about 6 parts/min. The home pose is closer to the pick approach waypoint, so average arrival-to-placement time was about 0.41 s shorter under Return home in the light scenario.

| Path | Contents |
| --- | --- |
| `robot_cell/motion.py` | Joint geometry and speed-bounded Cartesian motion |
| `robot_cell/simulation.py` | Event scheduling, the robot controller, and performance measures |
| `robot_cell/dashboard.py` and `robot_cell/web/` | Local dashboard and offline replay |
| `examples/nominal.json` | Reproducible single-run settings |
| `results/example/` | Single-run configuration, summary, part records and event trace |
| `results/study/` | Per-run data, means and sample SDs, and paired differences (Stay at place minus Return home) |
| `tests/` | Motion, event-ordering, horizon and reproducibility checks |
