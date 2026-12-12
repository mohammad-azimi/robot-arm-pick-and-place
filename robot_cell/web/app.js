"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("settings");
const policyButtons = Array.from(document.querySelectorAll("[data-policy]"));
const phaseNames = {
  idle: "Idle", approach: "Approaching pick", lower_pick: "Lowering to pick",
  grip: "Closing gripper", lift: "Lifting part", transfer: "Transferring part",
  lower_place: "Lowering to place", release: "Releasing part",
  retract: "Retracting", return_home: "Returning home",
};
const eventNames = {
  arrived: "Arrived", queued: "Joined queue", rejected: "Rejected: buffer full",
  started: "Robot reserved", picked: "Gripped", placed: "Placed", robot_ready: "Robot ready",
};
const metrics = [
  ["arrivals", "Part arrivals", 0], ["completed", "Parts placed", 0],
  ["rejected", "Rejected parts", 0], ["unfinished", "Unfinished at stop", 0],
  ["throughput_per_min", "Throughput (parts/min)", 2],
  ["mean_wait_s", "Mean wait of placed parts (s)", 2],
  ["p95_wait_s", "95th percentile wait (s)", 2],
  ["mean_flow_s", "Mean time from arrival to placement (s)", 2],
  ["mean_cycle_s", "Mean robot cycle (s)", 2],
  ["utilization_pct", "Robot utilization (%)", 1],
  ["mean_queue", "Time-weighted queue depth", 2], ["peak_queue", "Peak queue depth", 0],
];
const fieldLabels = {
  horizon: "Duration", arrival_interval: "Mean interval", jitter: "Jitter",
  buffer_capacity: "Waiting slots", seed: "Random seed",
};
const state = {
  data: null, policy: "return_home", time: 0, playing: false, lastTick: null,
  animation: null, lastLog: null,
};

function locateLast(records, t, getTime) {
  let left = 0;
  let right = records.length;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (getTime(records[mid]) <= t) left = mid + 1;
    else right = mid;
  }
  return left - 1;
}

function tableRow(table, values) {
  const row = table.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function showMetrics() {
  const table = byId("summary");
  table.replaceChildren();
  const runs = Object.values(state.data.policies);
  for (const [key, label, decimals] of metrics) {
    const values = runs.map(({ metrics: run }) =>
      run[key] === null ? "—" : run[key].toFixed(decimals));
    tableRow(table, [label, ...values]);
  }
}

function circle(ctx, point, radius, fill, outline = null, width = 1) {
  ctx.beginPath();
  ctx.arc(point[0], point[1], radius, 0, 2 * Math.PI);
  ctx.fillStyle = fill;
  ctx.fill();
  if (outline) {
    ctx.lineWidth = width;
    ctx.strokeStyle = outline;
    ctx.stroke();
  }
}

function line(ctx, points, width, color) {
  ctx.beginPath();
  ctx.moveTo(...points[0]);
  for (const point of points.slice(1)) ctx.lineTo(...point);
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.stroke();
}

function drawPart(ctx, x, y, attached = false) {
  ctx.fillStyle = attached ? "#faad50" : "#df9649";
  ctx.fillRect(x - 12, y, 24, 21);
  ctx.fillStyle = attached ? "#ffd392" : "#eab37b";
  ctx.fillRect(x - 12, y, 24, 5);
  ctx.fillStyle = "#795029";
  ctx.fillRect(x - 2, y + 5, 4, 16);
}

function drawCell(frame, placements) {
  const canvas = byId("arm");
  const ctx = canvas.getContext("2d");
  const height = canvas.height;
  const width = canvas.width;
  const project = (x, z) => [445 + 218 * x, 237 - 218 * z];
  const base = project(0, 0);
  const elbow = project(frame[1], frame[2]);
  const tip = project(frame[3], frame[4]);
  const cell = state.data.cell;
  const infeed = project(...cell.pick);
  const outfeed = project(...cell.place);
  const home = project(...cell.home);
  const clearanceY = project(0, cell.clearance)[1];

  ctx.fillStyle = "#142232";
  ctx.fillRect(0, 0, width, height);
  ctx.lineCap = "butt";
  for (let x = 20; x < width; x += 24) line(ctx, [[x, 0], [x, height]], 1, "#1c2d40");
  for (let y = 16; y < height; y += 24) line(ctx, [[0, y], [width, y]], 1, "#1c2d40");

  ctx.font = "13px Segoe UI, sans-serif";
  ctx.fillStyle = "#b1c2d4";
  ctx.fillText("Home pose", home[0] + 14, home[1] + 4);
  circle(ctx, home, 5, "#142232", "#8db1cf", 1.5);
  ctx.setLineDash([6, 6]);
  line(ctx, [[infeed[0], clearanceY], [outfeed[0], clearanceY]], 1.5, "#527d92");
  ctx.setLineDash([]);
  ctx.font = "12px Segoe UI, sans-serif";
  ctx.fillStyle = "#b1c2d4";
  ctx.fillText("Transfer height", outfeed[0] + 11, clearanceY + 4);

  const beltY = infeed[1] + 24;
  const floor = 318;
  line(ctx, [[24, floor], [876, floor]], 2, "#334b62");
  const stations = [
    { start: 71, end: infeed[0] + 25, title: "INFEED", target: infeed },
    { start: outfeed[0] - 25, end: 825, title: "OUTFEED", target: outfeed },
  ];
  for (const belt of stations) {
    ctx.fillStyle = "#334c64";
    ctx.fillRect(belt.start, beltY, belt.end - belt.start, 22);
    ctx.fillStyle = "#4e6b83";
    for (let x = belt.start + 5; x < belt.end - 3; x += 11) ctx.fillRect(x, beltY + 3, 5, 16);
    ctx.fillStyle = "#294057";
    ctx.fillRect(belt.start + 9, beltY + 22, 10, floor - beltY - 22);
    ctx.fillRect(belt.end - 19, beltY + 22, 10, floor - beltY - 22);
    ctx.strokeStyle = "#87adca";
    ctx.strokeRect(belt.target[0] - 16, beltY - 22, 32, 22);
    ctx.fillStyle = "#c5d5e5";
    ctx.font = "bold 13px Segoe UI, sans-serif";
    ctx.fillText(belt.title, belt.start, 343);
  }

  const feederPart = frame[5] === "approach" || frame[5] === "lower_pick" || frame[5] === "grip";
  const waiting = Math.min(frame[8], 7);
  for (let i = 0; i < waiting; i++) drawPart(ctx, infeed[0] - 32 * (i + 1), infeed[1] + 2);
  if (feederPart) drawPart(ctx, infeed[0], infeed[1] + 2);
  if (frame[8] > 7) {
    ctx.fillStyle = "#f7e3c9";
    ctx.fillText("+" + (frame[8] - 7), 45, 205);
  }
  // The outfeed removes parts visually and has no capacity limit in the model.
  for (let index = frame[9] - 1; index >= 0; index--) {
    const x = outfeed[0] + 46 * (state.time - placements[index]);
    if (x + 12 > stations[1].end) break;
    drawPart(ctx, x, outfeed[1] + 2);
  }

  ctx.fillStyle = "#425c74";
  ctx.fillRect(base[0] - 17, base[1], 34, floor - base[1]);
  ctx.fillStyle = "#64849a";
  ctx.fillRect(base[0] - 30, floor - 12, 60, 12);
  ctx.lineCap = "round";
  line(ctx, [base, elbow], 24, "#153a46");
  line(ctx, [elbow, tip], 19, "#153a46");
  line(ctx, [base, elbow], 17, "#4daFA9");
  line(ctx, [elbow, tip], 12, "#81d6c6");
  circle(ctx, base, 14, "#182d3e", "#86c8c0", 3);
  circle(ctx, elbow, 11, "#182d3e", "#89dbcb", 3);
  circle(ctx, tip, 6, "#e5f1f5", "#344d5d", 2);
  if (frame[7]) drawPart(ctx, tip[0], tip[1] + 2, true);
}

function drawChart() {
  const canvas = byId("chart");
  const ctx = canvas.getContext("2d");
  const metric = byId("chart-metric").value;
  const fields = Object.values(state.data.policies);
  const duration = state.data.config.horizon;
  const left = 45;
  const right = canvas.width - 22;
  const top = 14;
  const bottom = canvas.height - 37;
  const x = (time) => left + time * (right - left) / duration;
  const max = Math.max(1, ...fields.map((run) => {
    return metric === "queue" ? run.metrics.peak_queue : run.metrics.completed;
  }));
  const step = Math.max(1, Math.ceil(max / 4));
  const yMax = Math.ceil(max / step) * step;
  const y = (count) => bottom - count * (bottom - top) / yMax;

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.lineCap = "butt";
  ctx.font = "13px Segoe UI, sans-serif";
  ctx.fillStyle = "#506174";
  ctx.textAlign = "right";
  for (let value = 0; value <= yMax; value += step) {
    line(ctx, [[left, y(value)], [right, y(value)]], 1, "#e4eaf1");
    ctx.fillText(String(value), left - 8, y(value) + 4);
  }
  ctx.textAlign = "center";
  for (let index = 0; index <= 5; index++) {
    const time = duration * index / 5;
    const label = Number.isInteger(time) ? String(time) : time.toFixed(duration < 1 ? 2 : 1);
    ctx.fillText(label, x(time), bottom + 19);
  }
  ctx.fillText("Simulation time (s)", (left + right) / 2, bottom + 35);

  for (const [index, run] of fields.entries()) {
    const points = run.series[metric].map(([time, count]) => [x(time), y(count)]);
    ctx.setLineDash(index === 1 ? [6, 4] : []);
    line(ctx, points, 2.5, index === 1 ? "#008477" : "#3455c7");
  }
  ctx.setLineDash([]);
  line(ctx, [[x(state.time), top], [x(state.time), bottom]], 1, "#6a8498");
}

function showEvents(run) {
  const last = locateLast(run.events, state.time, (event) => event.time_s);
  const key = state.policy + ":" + last;
  if (key === state.lastLog) return;
  state.lastLog = key;

  const table = byId("events");
  table.replaceChildren();
  let count = 0;
  for (let index = last; index >= 0 && count < 9; index--) {
    const event = run.events[index];
    if (!Object.hasOwn(eventNames, event.kind)) continue;
    tableRow(table, [event.time_s.toFixed(2), "#" + event.part_id, eventNames[event.kind]]);
    count += 1;
  }
  if (count === 0) {
    const cell = table.insertRow().insertCell();
    cell.colSpan = 3;
    cell.textContent = "No part events yet.";
  }
}

function render() {
  if (!state.data) return;
  const run = state.data.policies[state.policy];
  const { frames } = run;
  const frame = frames[Math.max(0, locateLast(frames, state.time, (item) => item[0]))];
  byId("phase").textContent = phaseNames[frame[5]];
  byId("part-label").textContent = frame[6] === null ? "" : "Part #" + frame[6];
  byId("live-queue").textContent = frame[8];
  byId("live-placed").textContent = frame[9];
  byId("live-rejected").textContent = frame[10];
  byId("time").value = state.time;
  byId("clock").textContent = state.time.toFixed(1) + " / " + state.data.config.horizon + " s";
  drawCell(frame, run.placements);
  drawChart();
  showEvents(run);
}

function pause() {
  if (state.animation !== null) cancelAnimationFrame(state.animation);
  state.animation = null;
  state.playing = false;
  state.lastTick = null;
  byId("play").textContent = "Play";
}

function tick(timestamp) {
  state.animation = null;
  if (!state.playing || state.data === null) return;
  if (state.lastTick !== null) {
    const increment = (timestamp - state.lastTick) / 1000 * Number(byId("speed").value);
    state.time = Math.min(state.data.config.horizon, state.time + increment);
  }
  state.lastTick = timestamp;
  render();
  if (state.time >= state.data.config.horizon) pause();
  else state.animation = requestAnimationFrame(tick);
}

function status(message, error = false) {
  byId("status").textContent = message;
  byId("status").dataset.error = String(error);
}

function setData(data) {
  pause();
  state.data = data;
  state.time = 0;
  state.lastLog = null;
  for (const run of Object.values(data.policies)) {
    run.placements = run.events.filter((event) => event.kind === "placed")
      .map((event) => event.time_s);
    run.series = {};
    for (const metric of ["completed", "queue"]) {
      const points = [[0, 0]];
      let last = 0;
      for (const event of run.events) {
        if (event[metric] === last) continue;
        points.push([event.time_s, last], [event.time_s, event[metric]]);
        last = event[metric];
      }
      points.push([data.config.horizon, last]);
      run.series[metric] = points;
    }
  }
  byId("time").max = data.config.horizon;
  byId("time").disabled = false;
  byId("run-parameters").replaceChildren();
  for (const [key, label] of Object.entries(fieldLabels)) {
    const entry = document.createElement("div");
    const title = document.createElement("dt");
    const value = document.createElement("dd");
    title.textContent = label;
    const unit = key === "horizon" || key === "arrival_interval" ? " s" : "";
    value.textContent = data.config[key] + unit;
    entry.append(title, value);
    byId("run-parameters").append(entry);
  }
  showMetrics();
  render();
  const count = data.policies.return_home.metrics.arrivals;
  status(`Both policies used the same ${count} arrivals.`);
}

async function submit() {
  const valid = Array.from(form.elements).find((element) => !element.validity.valid);
  if (valid) {
    const detail = valid.closest("details");
    if (detail) detail.open = true;
    form.reportValidity();
    return;
  }
  const values = Object.fromEntries(
    Array.from(new FormData(form), ([key, value]) => [key, Number(value)])
  );
  byId("run").disabled = true;
  status("Running both policies…");
  try {
    const response = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    setData(data);
  } catch (error) {
    status("Simulation could not run. " + error.message, true);
  } finally {
    byId("run").disabled = false;
  }
}

function saveCSV(name, rows) {
  const keys = Object.keys(rows[0]);
  const encode = (value) => '"' + String(value ?? "").replaceAll('"', '""') + '"';
  const lines = [keys, ...rows.map((row) => keys.map((key) => row[key]))];
  const blob = new Blob([lines.map((line) => line.map(encode).join(",")).join("\r\n") + "\r\n"],
                        { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

form.noValidate = true;
form.addEventListener("submit", (event) => {
  event.preventDefault();
  submit();
});
byId("preset").addEventListener("change", (event) => {
  if (event.target.value !== "custom") form.elements.arrival_interval.value = event.target.value;
});
form.elements.arrival_interval.addEventListener("input", (event) => {
  const interval = String(Number(event.target.value));
  byId("preset").value = ["10", "7", "4.5"].includes(interval) ? interval : "custom";
});
for (const button of policyButtons) {
  button.addEventListener("click", () => {
    state.policy = button.dataset.policy;
    for (const current of policyButtons) {
      current.setAttribute("aria-pressed", String(current === button));
    }
    render();
  });
}
byId("play").addEventListener("click", () => {
  if (!state.data) return;
  if (state.playing) {
    pause();
    return;
  }
  if (state.time >= state.data.config.horizon) state.time = 0;
  state.playing = true;
  byId("play").textContent = "Pause";
  state.animation = requestAnimationFrame(tick);
});
byId("reset").addEventListener("click", () => {
  pause();
  state.time = 0;
  render();
});
byId("next").addEventListener("click", () => {
  if (!state.data) return;
  pause();
  const events = state.data.policies[state.policy].events;
  const next = locateLast(events, state.time, (event) => event.time_s) + 1;
  if (next < events.length) state.time = events[next].time_s;
  render();
});
byId("time").addEventListener("input", (event) => {
  pause();
  state.time = Number(event.target.value);
  render();
});
byId("chart-metric").addEventListener("change", () => {
  if (state.data) drawChart();
});
byId("summary-download").addEventListener("click", () => {
  if (state.data) {
    saveCSV("robot_cell_summary.csv", Object.values(state.data.policies).map((run) => run.metrics));
  }
});
byId("events-download").addEventListener("click", () => {
  if (state.data) {
    const run = state.data.policies[state.policy];
    saveCSV(state.policy + "_events.csv", run.events);
  }
});
byId("time").disabled = true;

const offlineData = byId("offline-data");
if (offlineData) {
  form.hidden = true;
  byId("offline").hidden = false;
  byId("settings-title").textContent = "Run parameters";
  setData(JSON.parse(offlineData.textContent));
} else {
  submit();
}
