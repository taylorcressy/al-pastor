"""Tiny loopback HTTP server to catch OAuth callbacks during headless login."""

from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_CALLBACK_HOST = "127.0.0.1"
DEFAULT_CALLBACK_PORT = 4180
DEFAULT_CALLBACK_PATH = "/oauth2/callback"

_URL_RE = re.compile(r"https?://[^\s'\"<>]+")

_SUCCESS_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Al Pastor — Signed In</title>
  <style>
    body {
      font-family: system-ui, -apple-system, sans-serif;
      display: grid;
      place-items: center;
      min-height: 100vh;
      margin: 0;
      background: #141210;
      color: #f5efe6;
    }
    .card {
      text-align: center;
      padding: 2rem 2.5rem;
      border-radius: 12px;
      background: #1f1b18;
      border: 1px solid #3a312b;
      max-width: 420px;
    }
    h1 { margin: 0 0 0.75rem; font-size: 1.4rem; color: #f6b73c; }
    p { margin: 0; color: #cfc5b8; line-height: 1.5; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Signed in to Al Pastor</h1>
    <p>Authorization received. You can close this tab and return to your terminal.</p>
  </div>
</body>
</html>
"""

_ERROR_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Al Pastor — Sign-in Error</title>
  <style>
    body {
      font-family: system-ui, -apple-system, sans-serif;
      display: grid;
      place-items: center;
      min-height: 100vh;
      margin: 0;
      background: #141210;
      color: #f5efe6;
    }
    .card {
      text-align: center;
      padding: 2rem 2.5rem;
      border-radius: 12px;
      background: #1f1b18;
      border: 1px solid #5c2b29;
      max-width: 420px;
    }
    h1 { margin: 0 0 0.75rem; font-size: 1.4rem; color: #f27474; }
    p { margin: 0; color: #cfc5b8; line-height: 1.5; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Sign-in was not completed</h1>
    <p>Return to your terminal for details or try again.</p>
  </div>
</body>
</html>
"""


def extract_authorize_url(text: str) -> str | None:
    """Extract the first HTTP(S) authorize URL from `dd-cli` output."""
    matches = _URL_RE.findall(text)
    if not matches:
        return None
    for url in matches:
        if "redirect_uri=" in url or "authorize" in url:
            return url
    return matches[0]


def parse_callback_target(
    text: str,
    *,
    default_port: int = DEFAULT_CALLBACK_PORT,
    default_path: str = DEFAULT_CALLBACK_PATH,
) -> tuple[int, str]:
    """Extract the localhost callback port and path from a `dd-cli` authorize URL."""
    for match in _URL_RE.findall(text):
        parsed = urlparse(match)
        qs = parse_qs(parsed.query)
        redirect_values = qs.get("redirect_uri")
        if not redirect_values:
            continue
        redirect = urlparse(redirect_values[0])
        if redirect.hostname in ("localhost", "127.0.0.1") and redirect.port:
            return redirect.port, redirect.path or default_path
    return default_port, default_path


class _ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


class OAuthCallbackServer:
    """Loopback HTTP server that captures a single OAuth redirect callback."""

    def __init__(
        self,
        port: int = DEFAULT_CALLBACK_PORT,
        path: str = DEFAULT_CALLBACK_PATH,
        host: str = DEFAULT_CALLBACK_HOST,
    ) -> None:
        self.host = host
        self.port = port
        self.path = path
        self.event = threading.Event()
        self.received_url: str = ""
        self._httpd: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        """Bind and start serving in a background thread. Returns False if port is busy."""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != outer.path:
                    self.send_response(404)
                    self.end_headers()
                    return

                qs = parse_qs(parsed.query)
                has_error = "error" in qs
                outer.received_url = f"http://localhost:{outer.port}{self.path}"
                outer.event.set()

                body = (_ERROR_HTML if has_error else _SUCCESS_HTML).encode("utf-8")
                self.send_response(400 if has_error else 200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        try:
            self._httpd = _ReusableHTTPServer((self.host, self.port), Handler)
        except OSError:
            return False

        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        """Shut down the background HTTP server cleanly."""
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> OAuthCallbackServer:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
