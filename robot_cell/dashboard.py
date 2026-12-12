"""Serve the local dashboard or export an offline copy of a completed run."""

from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import webbrowser

from .motion import CLEARANCE, HOME, PICK, PLACE
from .simulation import Config, compare

ASSETS = Path(__file__).with_name("web")
FRAME_COLUMNS = (
    "time_s", "elbow_x", "elbow_z", "tool_x", "tool_z", "phase", "part_id", "loaded",
    "queue", "completed", "rejected",
)


def make_payload(config: Config) -> dict:
    by_policy = {}
    for run in compare(config):
        playback = run.playback()
        playback["events"] = [asdict(event) for event in run.events]
        by_policy[run.policy.value] = playback
    return {
        "config": asdict(config),
        "cell": {"pick": PICK, "place": PLACE, "home": HOME, "clearance": CLEARANCE},
        "frame_columns": FRAME_COLUMNS,
        "policies": by_policy,
    }


def render_dashboard(payload: dict) -> str:
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    style = (ASSETS / "style.css").read_text(encoding="utf-8")
    script = (ASSETS / "app.js").read_text(encoding="utf-8")
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = html.replace('<link rel="stylesheet" href="/style.css">', f"<style>{style}</style>")
    html = html.replace("<!-- offline-data -->",
                        f'<script type="application/json" id="offline-data">{data}</script>')
    return html.replace('<script src="/app.js" defer></script>', f"<script>{script}</script>")


def export_demo(path: Path, config: Config) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(make_payload(config)), encoding="utf-8")


class DashboardHandler(BaseHTTPRequestHandler):
    def respond(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status: HTTPStatus, data: dict) -> None:
        self.respond(status, json.dumps(data, separators=(",", ":"), allow_nan=False).encode(),
                     "application/json; charset=utf-8")

    def do_GET(self) -> None:
        routes = {
            "/": ("index.html", "text/html"),
            "/style.css": ("style.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"),
        }
        if self.path not in routes:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        filename, content_type = routes[self.path]
        self.respond(HTTPStatus.OK, (ASSETS / filename).read_bytes(),
                     f"{content_type}; charset=utf-8")

    def do_POST(self) -> None:
        if self.path != "/api/simulate":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("Request body must contain a simulation configuration.")
            values = json.loads(self.rfile.read(length))
            if not isinstance(values, dict):
                raise ValueError("Configuration must be a JSON object.")
            config = Config(**values)
        except (ValueError, TypeError) as error:
            self.json_response(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        self.json_response(HTTPStatus.OK, make_payload(config))


def serve(port: int, open_browser: bool) -> None:
    with ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Pick-and-place dashboard at {url} (Ctrl+C to stop)", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
