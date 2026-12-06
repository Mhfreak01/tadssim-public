"""Live view of the TADS agents.

A small FastAPI application that receives agent events from the
Multi-Agent Coordination Layer (``POST /event``), keeps the most recent ones in
memory and streams them to browsers over a WebSocket (``/ws``).  New clients
first receive the buffered history, so the page is useful even when it is
opened after the agents have already run.

Run it with the console script installed by this package::

    tads_web                      # http://127.0.0.1:8000
    tads_web --host 0.0.0.0       # reachable from other machines

or directly with uvicorn::

    python3 -m uvicorn tads.web.server:app --port 8000
"""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

HISTORY_SIZE = 500

app = FastAPI(title="TADS agent monitor")
_clients: List[WebSocket] = []
_history: Deque[Dict[str, Any]] = deque(maxlen=HISTORY_SIZE)


@app.get("/")
async def index() -> HTMLResponse:
    """Serve the monitor page."""
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/events")
async def list_events() -> List[Dict[str, Any]]:
    """Return the buffered events (oldest first); handy for debugging."""
    return list(_history)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Register a client, replay the history and keep the connection open."""
    await ws.accept()
    for event in list(_history):
        await ws.send_json(event)
    _clients.append(ws)
    try:
        while True:
            # Clients do not send data; awaiting is how we notice a disconnect.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if ws in _clients:
            _clients.remove(ws)


@app.post("/event")
async def post_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """Receive an event from the coordination layer and broadcast it."""
    event = dict(event)
    event.setdefault("agent", "unknown")
    event.setdefault("message", "")
    event.setdefault("meta", {})
    event.setdefault("time", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _history.append(event)

    for ws in list(_clients):
        try:
            await ws.send_json(event)
        except Exception:
            if ws in _clients:
                _clients.remove(ws)
    return {"status": "ok", "clients": len(_clients), "buffered": len(_history)}


def main() -> None:
    """Console entry point ``tads_web``."""
    import uvicorn

    parser = argparse.ArgumentParser(description="TADS agent monitor (web UI)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="bind address (use 0.0.0.0 to reach it from other machines)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
