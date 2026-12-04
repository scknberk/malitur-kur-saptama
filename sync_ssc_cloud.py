"""Lightweight background sync: fetches live SSC Tur rate from TR IP and syncs to Render + GitHub."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from kur_saptama.scrapers import fetch_ssc
from kur_saptama.storage import RateStorage, now_tr_str

GITHUB_OWNER = "scknberk"
GITHUB_REPO = "malitur-kur-saptama"
STATE_PATH = "synced_state.json"


def _find_gh() -> str | None:
    p = shutil.which("gh")
    if p:
        return p
    for cand in [
        Path(os.environ.get("ProgramFiles", "")) / "GitHub CLI" / "gh.exe",
        Path("/opt/homebrew/bin/gh"),
        Path("/usr/local/bin/gh"),
    ]:
        if cand.is_file():
            return str(cand)
    return None


def _update_github_state(
    ssc_usd: float | None,
    ssc_eur: float | None,
    updated_at: str,
    malitur: dict[str, object] | None = None,
) -> bool:
    gh = _find_gh()
    if not gh:
        return False
    kwargs = {"capture_output": True, "text": True}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    tok = subprocess.run([gh, "auth", "token"], **kwargs)
    token = (tok.stdout or "").strip()
    if tok.returncode != 0 or not token:
        return False

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "kur-saptama-sync",
        "Content-Type": "application/json",
    }
    api_url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/contents/{STATE_PATH}"

    existing_sha = None
    existing_data: dict[str, object] = {}
    try:
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=12) as r:
            obj = json.loads(r.read().decode("utf-8"))
            existing_sha = obj.get("sha")
            raw_content = base64.b64decode(obj.get("content", "")).decode("utf-8", errors="replace")
            parsed = json.loads(raw_content)
            if isinstance(parsed, dict):
                existing_data = parsed
    except Exception:
        pass

    new_doc: dict[str, object] = dict(existing_data)
    changed = False

    if ssc_usd is not None and ssc_eur is not None:
        cur_ssc = existing_data.get("ssc") if isinstance(existing_data.get("ssc"), dict) else {}
        if cur_ssc.get("usd") != ssc_usd or cur_ssc.get("eur") != ssc_eur:
            new_doc["ssc"] = {"usd": ssc_usd, "eur": ssc_eur, "updated_at": updated_at}
            changed = True

    if malitur and (malitur.get("usd") is not None or malitur.get("eur") is not None):
        cur_mal = existing_data.get("malitur") if isinstance(existing_data.get("malitur"), dict) else {}
        if cur_mal.get("usd") != malitur.get("usd") or cur_mal.get("eur") != malitur.get("eur"):
            new_doc["malitur"] = malitur
            changed = True

    if not changed:
        return True

    b64 = base64.b64encode(json.dumps(new_doc, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii")
    payload: dict[str, object] = {
        "message": "Auto-sync live SSC & Malitur state",
        "content": b64,
        "branch": "main",
    }
    if existing_sha:
        payload["sha"] = existing_sha

    req_put = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        method="PUT",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req_put, timeout=15) as r:
            return r.status in (200, 201)
    except Exception:
        return False


def main() -> None:
    storage = RateStorage()
    settings = storage.get_settings()
    cloud_url = str(settings.get("cloud_sync_url") or "https://malitur-kur-saptama.onrender.com").rstrip("/")
    headers = {"Content-Type": "application/json"}
    pin = str(settings.get("remote_pin") or "").strip()
    if pin:
        headers["X-Access-Pin"] = pin

    # 1. Pull latest team Malitur rate from cloud first (newest timestamp wins — never overwrite team!)
    best_malitur: dict[str, object] | None = None
    local_ts = str(settings.get("malitur_updated_at") or "")
    local_u = settings.get("malitur_usd")
    local_e = settings.get("malitur_eur")
    if local_u is not None or local_e is not None:
        best_malitur = {"usd": local_u, "eur": local_e, "updated_at": local_ts}

    try:
        req_get = urllib.request.Request(f"{cloud_url}/api/get_live_sync", data=b'{"args":[null]}', headers=headers)
        with urllib.request.urlopen(req_get, timeout=15) as r:
            cdata = json.loads(r.read().decode("utf-8"))
        c_u = cdata.get("malitur_usd")
        c_e = cdata.get("malitur_eur")
        c_ts = str(cdata.get("malitur_updated_at") or "")
        if (c_u is not None or c_e is not None) and (not local_ts or c_ts >= local_ts):
            best_malitur = {"usd": c_u, "eur": c_e, "updated_at": c_ts}
            if c_u != local_u or c_e != local_e or c_ts != local_ts:
                storage.save_settings({
                    "malitur_usd": c_u,
                    "malitur_eur": c_e,
                    "malitur_updated_at": c_ts,
                })
    except Exception:
        pass

    # 2. Fetch live SSC from Turkish IP & back up both SSC + team Malitur rate to GitHub
    ssc = fetch_ssc()
    now_str = now_tr_str("%Y-%m-%d %H:%M")

    payload: dict[str, object] = {}
    ssc_ok = ssc.get("status") == "ok" and ssc.get("usd") and ssc.get("eur")
    if ssc_ok:
        payload["providers"] = {
            "ssc": {
                "name": "SSC Tur",
                "usd": ssc["usd"],
                "eur": ssc["eur"],
                "source_url": "https://www.ssc.com.tr/",
            }
        }
    _update_github_state(
        float(ssc["usd"]) if ssc_ok else None,
        float(ssc["eur"]) if ssc_ok else None,
        now_str,
        malitur=best_malitur,
    )

    if best_malitur:
        payload["malitur"] = best_malitur

    # 3. Push live SSC (and newest Malitur if needed) to Render cloud
    if payload:
        req = urllib.request.Request(
            f"{cloud_url}/api/sync_external_rates",
            data=json.dumps({"args": [payload]}).encode("utf-8"),
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"CLOUD_SYNC_OK: {r.status}, ssc={ssc.get('usd')}/{ssc.get('eur')}", flush=True)
        except Exception as exc:
            print(f"CLOUD_SYNC_ERR: {exc}", flush=True)


if __name__ == "__main__":
    main()
