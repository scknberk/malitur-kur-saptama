from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from kur_saptama.api import DesktopApi
from kur_saptama.remote import create_http_server, get_lan_ip


def get_web_dir() -> Path:
    """Resolve web assets directory both in source mode and PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "kur_saptama" / "web"
    return Path(__file__).resolve().parent / "kur_saptama" / "web"


def run_web_server(
    api: DesktopApi,
    host: str = "0.0.0.0",
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    web_dir = get_web_dir()
    server = create_http_server(api, web_dir, host=host, port=port)
    local_url = f"http://127.0.0.1:{port}/"
    lan_url = f"http://{get_lan_ip()}:{port}/"
    print(f"Kur Saptama web modu calisiyor: {local_url} (Ag/iPhone: {lan_url})")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(local_url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def run_desktop(api: DesktopApi, mobile: bool = False) -> None:
    import webview

    web_dir = get_web_dir()
    index_file = web_dir / "index.html"
    icon_file = web_dir / "icon.ico"
    if mobile:
        webview.create_window(
            title="Kur Saptama — Mobil Görünüm",
            url=index_file.as_uri(),
            js_api=api,
            width=410,
            height=840,
            min_size=(360, 660),
            background_color="#0b1120",
        )
    else:
        webview.create_window(
            title="Kur Saptama — Malitur & Piyasa Analizi",
            url=index_file.as_uri(),
            js_api=api,
            width=1240,
            height=860,
            min_size=(900, 620),
            background_color="#0b1120",
        )
    start_kwargs = {"debug": False}
    if icon_file.exists():
        start_kwargs["icon"] = str(icon_file)
    try:
        webview.start(**start_kwargs)
    finally:
        api.remote.shutdown()


def main() -> None:
    env_port = int(os.environ.get("PORT", "8765"))
    parser = argparse.ArgumentParser(description="Kur Saptama — Windows, macOS & iPhone Döviz Takip Uygulaması")
    parser.add_argument("--mobile", action="store_true", help="iPhone boyutunda ayrı mobil uygulama penceresi olarak başlat")
    parser.add_argument("--web", action="store_true", help="Web / mobil sunucu modunda başlat")
    parser.add_argument("--host", default="0.0.0.0", help="Web modu host (varsayılan: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=env_port, help="Web modu portu (varsayılan: 8765 veya $PORT)")
    parser.add_argument("--no-browser", action="store_true", help="Web modunda tarayıcıyı otomatik açma")
    parser.add_argument("--cli", action="store_true", help="Kurları terminalde yazdır ve çık")
    args = parser.parse_args()

    api = DesktopApi()

    if args.cli:
        data = api.refresh_all()
        snap = data["snapshot"]
        rec = data.get("recommended", {})
        print(f"\nGuncel Kurlar ({snap['fetched_at']})")
        print("-" * 64)
        print(f"{'Firma':<22} {'USD ($)':>12} {'EUR (€)':>12} {'Durum':>10}")
        print("-" * 64)
        for r in snap["rates"]:
            u = f"{r['usd']:.4f}" if r["usd"] is not None else "—"
            e = f"{r['eur']:.4f}" if r["eur"] is not None else "—"
            print(f"{r['name']:<22} {u:>12} {e:>12} {r['status']:>10}")
        print("-" * 64)
        ru = f"{rec['usd']:.4f}" if rec.get("usd") is not None else "—"
        re_ = f"{rec['eur']:.4f}" if rec.get("eur") is not None else "—"
        print(f"{'ONERILEN KUR (ORT.)':<22} {ru:>12} {re_:>12} {'ortalama':>10}")
        print("-" * 64)
        return

    # Auto-enable web mode when running in cloud containers (KUR_SAPTAMA_WEB=1 or PORT set)
    if args.web or os.environ.get("KUR_SAPTAMA_WEB") == "1":
        if api.storage.get_latest_snapshot() is None:
            threading.Thread(target=api.refresh_all, daemon=True).start()
        run_web_server(api, host=args.host, port=args.port, open_browser=not args.no_browser)
        return

    try:
        run_desktop(api, mobile=args.mobile)
    except Exception as exc:
        print(f"Masaustu pencere baslatilamadi ({exc}), web moduna geciliyor...")
        run_web_server(api, host=args.host, port=args.port, open_browser=True)


if __name__ == "__main__":
    main()
