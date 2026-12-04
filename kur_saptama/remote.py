from __future__ import annotations

import atexit
import gzip
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def get_lan_ip() -> str:
    """Detect primary local Wi-Fi/Ethernet IPv4 address."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _find_cloudflared() -> str | None:
    """Locate cloudflared on PATH or common Windows/macOS install folders."""
    found = shutil.which("cloudflared")
    if found:
        return found
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", "")) / "cloudflared" / "cloudflared.exe",
        Path(os.environ.get("ProgramFiles", "")) / "cloudflared" / "cloudflared.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "cloudflared.exe",
        Path("/opt/homebrew/bin/cloudflared"),
        Path("/usr/local/bin/cloudflared"),
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return None


def _build_inlined_index(api: Any, web_dir: Path) -> bytes:
    """Bundle index.html + styles.css + app.js + initial state into a single fast HTTP response."""
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    css = (web_dir / "styles.css").read_text(encoding="utf-8")
    js = (web_dir / "app.js").read_text(encoding="utf-8")

    # Inline CSS so mobile browsers never render unstyled HTML
    html = html.replace(
        '<link rel="stylesheet" href="styles.css" />',
        f"<style>\n{css}\n</style>",
    )

    # Pre-embed initial state when no PIN lock is active for instant 0-roundtrip load
    settings = api.storage.get_settings()
    pin = str(settings.get("remote_pin") or "").strip()
    bootstrap_script = ""
    if not pin:
        try:
            init_state = api.get_initial_state()
            safe_json = json.dumps(init_state, ensure_ascii=False).replace("</", "<\\/")
            bootstrap_script = f"<script>window.__INITIAL_STATE__ = {safe_json};</script>\n"
        except Exception:
            bootstrap_script = ""

    # Inline JS so mobile browsers never wait on a second script request
    html = html.replace(
        '<script src="app.js"></script>',
        f"{bootstrap_script}<script>\n{js}\n</script>",
    )
    return html.encode("utf-8")


def create_http_server(
    api: Any,
    web_dir: Path,
    host: str = "0.0.0.0",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer serving gzipped single-request PWA HTML and JSON API."""

    class AppHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(web_dir), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def _send_bytes(self, content_type: str, raw: bytes, status: HTTPStatus = HTTPStatus.OK) -> None:
            accept_enc = self.headers.get("Accept-Encoding", "")
            use_gzip = "gzip" in accept_enc.lower() and len(raw) > 512
            payload = gzip.compress(raw, compresslevel=6) if use_gzip else raw
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send_json(self, status: HTTPStatus, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes("application/json; charset=utf-8", raw, status=status)

        def do_GET(self) -> None:
            clean_path = self.path.split("?", 1)[0]
            if clean_path == "/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"})
                return
            if clean_path in ("/", "/index.html"):
                try:
                    raw_html = _build_inlined_index(api, web_dir)
                    self._send_bytes("text/html; charset=utf-8", raw_html)
                    return
                except Exception:
                    pass
            super().do_GET()

        def _check_pin(self, method_name: str) -> bool:
            if method_name == "check_auth":
                return True
            settings = api.storage.get_settings()
            pin = str(settings.get("remote_pin") or "").strip()
            if not pin:
                return True
            provided = (self.headers.get("X-Access-Pin") or "").strip()
            return provided == pin

        def do_POST(self) -> None:
            if not self.path.startswith("/api/"):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            method_name = self.path[len("/api/"):].strip("/")

            if method_name == "check_auth":
                settings = api.storage.get_settings()
                pin = str(settings.get("remote_pin") or "").strip()
                provided = (self.headers.get("X-Access-Pin") or "").strip()
                self._send_json(
                    HTTPStatus.OK,
                    {"required": bool(pin), "authorized": (not pin) or (provided == pin)},
                )
                return

            if not self._check_pin(method_name):
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"error": "Erişim PIN şifresi gerekli veya hatalı.", "auth_required": True},
                )
                return

            if method_name in {"start_remote_tunnel", "stop_remote_tunnel", "open_recommended_window"}:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Bu işlem yalnızca masaüstü uygulamasından yapılabilir."},
                )
                return

            fn = getattr(api, method_name, None)
            if not callable(fn) or method_name.startswith("_"):
                self.send_error(HTTPStatus.NOT_FOUND, "Unknown API method")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                args = payload.get("args", [])
                result = fn(*args)
                self._send_json(HTTPStatus.OK, result)
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    ThreadingHTTPServer.allow_reuse_address = True
    return ThreadingHTTPServer((host, port), AppHandler)


class RemoteAccessManager:
    """Manages background LAN web server + 1-click public HTTPS tunnel (Cloudflare / SSH)."""

    def __init__(self, api: Any, web_dir: Path, port: int = 8765) -> None:
        self.api = api
        self.web_dir = web_dir
        self.port = port
        self._server: ThreadingHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._tunnel_proc: subprocess.Popen[str] | None = None
        self._tunnel_url: str | None = None
        self._tunnel_provider: str | None = None
        self._tunnel_error: str | None = None
        self._lock = threading.Lock()
        atexit.register(self.shutdown)

    def ensure_server_running(self) -> tuple[bool, str]:
        with self._lock:
            if self._server is not None:
                return True, f"http://{get_lan_ip()}:{self.port}"
            for candidate_port in (self.port, 8766, 8767, 8768, 0):
                try:
                    srv = create_http_server(self.api, self.web_dir, host="0.0.0.0", port=candidate_port)
                    self.port = srv.server_address[1]
                    t = threading.Thread(target=srv.serve_forever, daemon=True)
                    t.start()
                    self._server = srv
                    self._server_thread = t
                    return True, f"http://{get_lan_ip()}:{self.port}"
                except OSError:
                    continue
            return False, "Yerel ağ portu açılamadı"

    def get_status(self) -> dict[str, Any]:
        if self._tunnel_proc is not None and self._tunnel_proc.poll() is not None:
            self._tunnel_proc = None
            self._tunnel_url = None
            self._tunnel_provider = None

        lan_ip = get_lan_ip()
        settings = self.api.storage.get_settings()
        return {
            "server_running": self._server is not None,
            "port": self.port,
            "lan_url": f"http://{lan_ip}:{self.port}" if self._server else None,
            "tunnel_active": bool(self._tunnel_proc and self._tunnel_url),
            "tunnel_url": self._tunnel_url,
            "tunnel_provider": self._tunnel_provider,
            "tunnel_error": self._tunnel_error,
            "has_pin": bool(str(settings.get("remote_pin") or "").strip()),
        }

    def start_tunnel(self) -> dict[str, Any]:
        ok, err_or_url = self.ensure_server_running()
        if not ok:
            return {"ok": False, "error": err_or_url, **self.get_status()}

        if self._tunnel_proc is not None and self._tunnel_proc.poll() is None and self._tunnel_url:
            return {"ok": True, **self.get_status()}

        self.stop_tunnel()
        self._tunnel_error = None

        # Strategy 1: Cloudflare Quick Tunnel (only if trycloudflare.com DNS is reachable in this region)
        cloudflared = _find_cloudflared()
        if cloudflared:
            url = self._launch_and_capture(
                [cloudflared, "tunnel", "--no-autoupdate", "--protocol", "http2", "--url", f"http://127.0.0.1:{self.port}"],
                r"https://[a-zA-Z0-9-]+\.trycloudflare\.com",
                "Cloudflare Tunnel (Hızlı)",
                timeout=14,
                verify_dns=True,
            )
            if url:
                return {"ok": True, **self.get_status()}

        # Strategy 2: Built-in OpenSSH -> localhost.run (works in Turkey & zero install on Windows/macOS)
        ssh_bin = shutil.which("ssh")
        if ssh_bin:
            null_file = "NUL" if platform.system() == "Windows" else "/dev/null"
            url = self._launch_and_capture(
                [
                    ssh_bin,
                    "-T",
                    "-o", "BatchMode=yes",
                    "-o", "StrictHostKeyChecking=no",
                    "-o", f"UserKnownHostsFile={null_file}",
                    "-o", "ServerAliveInterval=30",
                    "-o", "ServerAliveCountMax=3",
                    "-o", "ConnectTimeout=10",
                    "-R", f"80:127.0.0.1:{self.port}",
                    "nokey@localhost.run",
                ],
                r"https://[a-zA-Z0-9.-]+\.lhr\.life",
                "HTTPS Tünel (localhost.run)",
                timeout=16,
                verify_dns=True,
            )
            if url:
                return {"ok": True, **self.get_status()}

        self._tunnel_error = "HTTPS tünel başlatılamadı (internet bağlantısını veya güvenlik duvarını kontrol edin)."
        return {"ok": False, "error": self._tunnel_error, **self.get_status()}

    @staticmethod
    def _is_host_resolvable(url: str, retries: int = 3) -> bool:
        from urllib.parse import urlparse
        import time as _time

        host = urlparse(url).hostname
        if not host:
            return False
        for i in range(retries):
            try:
                socket.getaddrinfo(host, 443)
                return True
            except OSError:
                if i < retries - 1:
                    _time.sleep(1.2)
        return False

    def _launch_and_capture(
        self,
        cmd: list[str],
        url_regex: str,
        provider_name: str,
        timeout: int = 16,
        verify_dns: bool = True,
    ) -> str | None:
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if platform.system() == "Windows":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
        except Exception as exc:
            self._tunnel_error = str(exc)
            return None

        found_url: list[str] = []
        done_evt = threading.Event()
        pattern = re.compile(url_regex)

        def _reader() -> None:
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    if not found_url:
                        m = pattern.search(line)
                        if m:
                            found_url.append(m.group(0))
                            done_evt.set()
            except Exception:
                pass
            finally:
                done_evt.set()

        threading.Thread(target=_reader, daemon=True).start()
        done_evt.wait(timeout=timeout)

        if found_url:
            candidate = found_url[0]
            if not verify_dns or self._is_host_resolvable(candidate):
                self._tunnel_proc = proc
                self._tunnel_url = candidate
                self._tunnel_provider = provider_name
                return candidate

        try:
            proc.terminate()
        except Exception:
            pass
        return None

    def stop_tunnel(self) -> dict[str, Any]:
        if self._tunnel_proc is not None:
            try:
                self._tunnel_proc.terminate()
                self._tunnel_proc.wait(timeout=3)
            except Exception:
                try:
                    self._tunnel_proc.kill()
                except Exception:
                    pass
        self._tunnel_proc = None
        self._tunnel_url = None
        self._tunnel_provider = None
        return {"ok": True, **self.get_status()}

    def shutdown(self) -> None:
        self.stop_tunnel()
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
