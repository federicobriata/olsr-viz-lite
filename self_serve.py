#!/usr/bin/env python3
"""
self_serve.py (Flask edition)

"""

import os
import subprocess
from pathlib import Path
from typing import Dict, Tuple

from flask import Flask, request, Response, send_from_directory, abort

APP_ROOT = Path(__file__).parent.resolve()
CGI_ROOT = APP_ROOT / "cgi-bin"
RESOURCES_ROOT = APP_ROOT / "resources"

STATIC_ROOT = APP_ROOT

app = Flask(__name__, static_folder=None)

def run_cgi_like(
    script_path: Path,
    method: str,
    query_string: str,
    body: bytes,
    content_type: str,
) -> Tuple[Dict[str, str], bytes, int, bytes]:

    if not script_path.exists() or not script_path.is_file():
        abort(404, f"Script non trovato: {script_path.name}")
    if not os.access(script_path, os.X_OK):
        abort(403, f"Script non eseguibile: {script_path.name}")

    env = os.environ.copy()
    env.update({
        "REQUEST_METHOD": method,
        "QUERY_STRING": query_string or "",
        "CONTENT_LENGTH": str(len(body)) if body else "",
        "CONTENT_TYPE": content_type or "",
        "GATEWAY_INTERFACE": "CGI/1.1",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "SERVER_SOFTWARE": "Flask-CGI-Adapter",
        "SCRIPT_NAME": f"/cgi-bin/{script_path.name}",
        "PATH_INFO": "",
    })

    proc = subprocess.run(
        [str(script_path)],
        input=body,
        env=env,
        capture_output=True,
        check=False
    )

    raw = proc.stdout

    header_end = raw.find(b"\r\n\r\n")
    if header_end == -1:
        header_end = raw.find(b"\n\n")

    headers: Dict[str, str] = {}
    body_bytes = raw
    if header_end != -1:
        header_block = raw[:header_end].decode("utf-8", errors="replace")
        body_bytes = raw[header_end + (4 if raw[header_end:header_end+4] == b"\r\n\r\n" else 2):]
        for line in header_block.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip()] = v.strip()

    if "Content-Type" not in headers:
        headers["Content-Type"] = "text/plain; charset=utf-8"

    return headers, body_bytes, proc.returncode, proc.stderr


@app.get("/")
def serve_index():
    f = STATIC_ROOT / "index.html"
    if not f.exists():
        abort(404, "index.html not found")
    return send_from_directory(str(STATIC_ROOT), "index.html")

@app.get("/olsr-viz.js")
def serve_js():
    f = STATIC_ROOT / "olsr-viz.js"
    if not f.exists():
        abort(404, "olsr-viz.js not found")
    return send_from_directory(str(STATIC_ROOT), "olsr-viz.js")

@app.get("/resources/<path:subpath>")
def serve_resources(subpath: str):
    return send_from_directory(str(RESOURCES_ROOT), subpath)


@app.route("/cgi-bin/<path:script_name>", methods=["GET", "POST"])
def cgi_proxy(script_name: str):
    # Costruisci il path e impedisci path traversal
    script_path = (CGI_ROOT / script_name).resolve()
    try:
        script_path.relative_to(CGI_ROOT)
    except ValueError:
        abort(403, "Access denied")

    body = request.get_data() if request.method == "POST" else b""
    headers, body_bytes, rc, err = run_cgi_like(
        script_path=script_path,
        method=request.method,
        query_string=request.query_string.decode("utf-8", errors="ignore"),
        body=body,
        content_type=request.headers.get("Content-Type", "")
    )

    if rc != 0 and err:
        app.logger.warning("Script %s exit=%s: %s",
                           script_path.name, rc, err.decode(errors="ignore"))

    resp = Response(body_bytes, status=200)
    for k, v in headers.items():
        if k.lower() not in {"status", "content-length"}:
            resp.headers[k] = v
    return resp


if __name__ == "__main__":
    try:
        PORT = int(os.environ.get("PORT", "8089"), 10)
    except (TypeError, ValueError):
        PORT = 8089
    HOST = os.environ.get("HOST", "127.0.0.1")

    print(f"[self_serve.py] Document root: {APP_ROOT}")
    print(f"[self_serve.py] CGI root:      {CGI_ROOT}")
    print(f"[self_serve.py] Resources root: {RESOURCES_ROOT}")
    print(f"[self_serve.py] Serving HTTP on {HOST}:{PORT} ...")

    app.run(host=HOST, port=PORT)
