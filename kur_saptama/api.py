from __future__ import annotations

import csv
import io
import platform
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from kur_saptama.remote import RemoteAccessManager
from kur_saptama.scrapers import PROVIDERS, fetch_all_rates, fetch_provider
from kur_saptama.storage import RateStorage, get_app_data_dir, now_tr_str

MARKET_KEYS = {"kapalicarsi", "tcmb"}


def _get_web_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "kur_saptama" / "web"
    return Path(__file__).resolve().parent / "web"


def compute_recommended(rates: list[dict[str, Any]], include_market: bool = True) -> dict[str, Any]:
    """Compute exact average USD and EUR rates across active market/competitor providers."""
    filtered = [
        r for r in rates
        if r.get("key") != "malitur" and (include_market or r.get("key") not in MARKET_KEYS)
    ]
    usd_vals = [float(r["usd"]) for r in filtered if r.get("usd") is not None]
    eur_vals = [float(r["eur"]) for r in filtered if r.get("eur") is not None]

    agency_only = [
        r for r in rates
        if r.get("key") not in MARKET_KEYS and r.get("key") != "malitur"
    ]
    ag_usd = [float(r["usd"]) for r in agency_only if r.get("usd") is not None]
    ag_eur = [float(r["eur"]) for r in agency_only if r.get("eur") is not None]

    return {
        "include_market": include_market,
        "usd": round(sum(usd_vals) / len(usd_vals), 4) if usd_vals else None,
        "eur": round(sum(eur_vals) / len(eur_vals), 4) if eur_vals else None,
        "usd_count": len(usd_vals),
        "eur_count": len(eur_vals),
        "agencies_usd": round(sum(ag_usd) / len(ag_usd), 4) if ag_usd else None,
        "agencies_eur": round(sum(ag_eur) / len(ag_eur), 4) if ag_eur else None,
        "agencies_usd_count": len(ag_usd),
        "agencies_eur_count": len(ag_eur),
        "sources": [
            {"key": r["key"], "name": r["name"], "usd": r.get("usd"), "eur": r.get("eur")}
            for r in filtered
            if r.get("usd") is not None or r.get("eur") is not None
        ],
    }


def _diff_obj(val: float | None, ref: float | None) -> dict[str, float] | None:
    if val is None or ref is None or ref == 0:
        return None
    diff = round(val - ref, 4)
    pct = round((diff / ref) * 100.0, 2)
    return {"diff": diff, "pct": pct, "per_1000": round(diff * 1000.0, 2)}


def _analyze_currency(
    our_val: float | None,
    curr_key: str,
    rates: list[dict[str, Any]],
    recommended: dict[str, Any],
) -> dict[str, Any]:
    if our_val is None:
        return {"configured": False}

    kc = next((r for r in rates if r.get("key") == "kapalicarsi"), None)
    tcmb = next((r for r in rates if r.get("key") == "tcmb"), None)
    kc_val = kc.get(curr_key) if kc else None
    tcmb_val = tcmb.get(curr_key) if tcmb else None
    rec_val = recommended.get(curr_key)
    ag_avg = recommended.get(f"agencies_{curr_key}")

    agencies = [
        r for r in rates
        if r.get("key") not in MARKET_KEYS
        and r.get("key") != "malitur"
        and r.get(curr_key) is not None
    ]

    # Rank ascending (1 = lowest / most price-competitive for customers)
    ranked_vals = sorted([float(a[curr_key]) for a in agencies] + [our_val])
    rank = ranked_vals.index(our_val) + 1
    total_ranked = len(ranked_vals)

    competitors = []
    cheaper_than = []
    more_expensive_than = []
    for ag in sorted(agencies, key=lambda x: float(x[curr_key])):
        ag_val = float(ag[curr_key])
        diff = round(our_val - ag_val, 4)
        pct = round((diff / ag_val) * 100.0, 2) if ag_val else 0.0
        if diff < -0.0001:
            cheaper_than.append(ag["name"])
        elif diff > 0.0001:
            more_expensive_than.append(ag["name"])
        competitors.append({
            "key": ag["key"],
            "name": ag["name"],
            "rate": ag_val,
            "diff": diff,
            "pct": pct,
            "per_1000": round(diff * 1000.0, 2),
        })

    # Smart decision verdict
    if kc_val is not None and our_val < kc_val:
        verdict = {
            "status": "danger",
            "label": "Maliyet Altı Riski",
            "detail": f"Kapalı Çarşı satışının {abs(our_val - kc_val):.4f} TL altında.",
        }
    elif ag_avg is not None and our_val <= ag_avg + 0.15:
        verdict = {
            "status": "optimal",
            "label": "Rekabetçi & Kârlı",
            "detail": "Kapalı Çarşı üstünde ve rakip ortalamasına göre rekabetçi bölgede.",
        }
    elif ag_avg is not None:
        verdict = {
            "status": "high",
            "label": "Piyasa Ortalaması Üstü",
            "detail": f"Acente ortalamasının {our_val - ag_avg:+.4f} TL üzerinde.",
        }
    else:
        verdict = {
            "status": "neutral",
            "label": "Kayıtlı",
            "detail": "Rakip verisi beklendiği için karşılaştırma sınırlı.",
        }

    return {
        "configured": True,
        "value": our_val,
        "rank": rank,
        "total_ranked": total_ranked,
        "vs_kapalicarsi": _diff_obj(our_val, kc_val),
        "vs_tcmb": _diff_obj(our_val, tcmb_val),
        "vs_recommended": _diff_obj(our_val, rec_val),
        "vs_agencies_avg": _diff_obj(our_val, ag_avg),
        "cheaper_than": cheaper_than,
        "more_expensive_than": more_expensive_than,
        "competitors": competitors,
        "verdict": verdict,
    }


def compute_malitur_analysis(
    rates: list[dict[str, Any]],
    settings: dict[str, Any],
    recommended: dict[str, Any],
) -> dict[str, Any]:
    usd = settings.get("malitur_usd")
    eur = settings.get("malitur_eur")
    usd_f = float(usd) if usd is not None else None
    eur_f = float(eur) if eur is not None else None
    return {
        "configured": usd_f is not None or eur_f is not None,
        "usd_value": usd_f,
        "eur_value": eur_f,
        "updated_at": settings.get("malitur_updated_at"),
        "usd": _analyze_currency(usd_f, "usd", rates, recommended),
        "eur": _analyze_currency(eur_f, "eur", rates, recommended),
    }


class DesktopApi:
    """Bridge exposed to the pywebview frontend (and HTTP fallback server)."""

    def __init__(self) -> None:
        self.storage = RateStorage()
        self._current_snapshot: dict[str, Any] | None = self.storage.get_latest_snapshot()
        self._recommended_window: Any = None
        self.remote = RemoteAccessManager(self, _get_web_dir())

    def get_remote_status(self) -> dict[str, Any]:
        self.remote.ensure_server_running()
        return self.remote.get_status()

    def start_remote_tunnel(self) -> dict[str, Any]:
        return self.remote.start_tunnel()

    def stop_remote_tunnel(self) -> dict[str, Any]:
        return self.remote.stop_tunnel()

    def set_remote_pin(self, pin: str) -> dict[str, Any]:
        cleaned = str(pin or "").strip()
        self.storage.save_settings({"remote_pin": cleaned})
        return {"ok": True, **self.remote.get_status()}

    def get_initial_state(self) -> dict[str, Any]:
        settings = self.storage.get_settings()
        latest = self.storage.get_latest_snapshot()
        self._current_snapshot = latest
        previous = (
            self.storage.get_previous_valid_rates(latest["snapshot_id"])
            if latest
            else {}
        )
        rates = latest["rates"] if latest else []
        recommended = compute_recommended(rates, bool(settings.get("include_market_in_avg", True)))
        malitur = compute_malitur_analysis(rates, settings, recommended)
        return {
            "platform": platform.system(),
            "data_dir": str(get_app_data_dir()),
            "settings": settings,
            "snapshot": latest,
            "previous": previous,
            "recommended": recommended,
            "malitur": malitur,
            "history": self.storage.get_history(limit=20),
            "providers": [k for k, _ in PROVIDERS],
        }

    def get_recommended_state(self) -> dict[str, Any]:
        settings = self.storage.get_settings()
        latest = self.storage.get_latest_snapshot()
        rates = latest["rates"] if latest else []
        include_market = bool(settings.get("include_market_in_avg", True))
        market = next((r for r in rates if r["key"] == "kapalicarsi"), None)
        recommended = compute_recommended(rates, include_market)
        return {
            "fetched_at": latest["fetched_at"] if latest else None,
            "settings": settings,
            "market": market,
            "recommended": recommended,
            "malitur": compute_malitur_analysis(rates, settings, recommended),
        }

    def save_malitur_rate(self, usd: float | None, eur: float | None) -> dict[str, Any]:
        updates: dict[str, Any] = {
            "malitur_usd": round(float(usd), 4) if usd is not None else None,
            "malitur_eur": round(float(eur), 4) if eur is not None else None,
            "malitur_updated_at": now_tr_str("%Y-%m-%d %H:%M"),
        }
        settings = self.storage.save_settings(updates)
        latest = self.storage.get_latest_snapshot()
        rates = latest["rates"] if latest else []
        recommended = compute_recommended(rates, bool(settings.get("include_market_in_avg", True)))
        return {
            "ok": True,
            "settings": settings,
            "malitur": compute_malitur_analysis(rates, settings, recommended),
        }

    def refresh_all(self) -> dict[str, Any]:
        settings = self.storage.get_settings()
        previous_snap = self.storage.get_latest_snapshot()
        prev_by_key = (
            {r["key"]: r for r in previous_snap["rates"]}
            if previous_snap
            else {}
        )
        previous_map = {
            k: {"usd": v.get("usd"), "eur": v.get("eur")}
            for k, v in prev_by_key.items()
        }

        results = fetch_all_rates(settings=settings)
        merged_results: list[dict[str, Any]] = []
        for item in results:
            prev_item = prev_by_key.get(item["key"])
            if (
                item["status"] == "error"
                and prev_item
                and prev_item.get("status") == "manual"
                and (prev_item.get("usd") is not None or prev_item.get("eur") is not None)
            ):
                kept = dict(prev_item)
                kept["note"] = "Manuel kur korundu (site yanıt vermedi)"
                merged_results.append(kept)
            else:
                merged_results.append(item)

        meta = self.storage.save_snapshot(merged_results)
        snapshot = {
            "snapshot_id": meta["snapshot_id"],
            "fetched_at": meta["fetched_at"],
            "rates": merged_results,
        }
        self._current_snapshot = snapshot
        recommended = compute_recommended(
            merged_results, bool(settings.get("include_market_in_avg", True))
        )
        return {
            "snapshot": snapshot,
            "previous": previous_map,
            "recommended": recommended,
            "malitur": compute_malitur_analysis(merged_results, settings, recommended),
            "history": self.storage.get_history(limit=20),
        }

    def refresh_one(self, provider_key: str) -> dict[str, Any]:
        settings = self.storage.get_settings()
        updated = fetch_provider(provider_key, settings=settings)
        latest = self.storage.get_latest_snapshot()
        if latest:
            rates = [
                updated if r["key"] == provider_key else r
                for r in latest["rates"]
            ]
            if not any(r["key"] == provider_key for r in rates):
                rates.append(updated)
            previous_map = {
                r["key"]: {"usd": r["usd"], "eur": r["eur"]}
                for r in latest["rates"]
            }
        else:
            rates = [updated]
            previous_map = {}

        meta = self.storage.save_snapshot(rates)
        snapshot = {
            "snapshot_id": meta["snapshot_id"],
            "fetched_at": meta["fetched_at"],
            "rates": rates,
        }
        self._current_snapshot = snapshot
        recommended = compute_recommended(
            rates, bool(settings.get("include_market_in_avg", True))
        )
        return {
            "updated": updated,
            "snapshot": snapshot,
            "previous": previous_map,
            "recommended": recommended,
            "malitur": compute_malitur_analysis(rates, settings, recommended),
            "history": self.storage.get_history(limit=20),
        }

    def set_manual_rate(
        self,
        provider_key: str,
        usd: float | None,
        eur: float | None,
    ) -> dict[str, Any]:
        if provider_key == "malitur":
            res = self.save_malitur_rate(usd, eur)
            latest = self.storage.get_latest_snapshot()
            res["snapshot"] = latest
            res["history"] = self.storage.get_history(limit=20)
            return res

        settings = self.storage.get_settings()
        latest = self.storage.get_latest_snapshot()
        if not latest:
            return {"error": "Henüz bir kur kaydı yok."}

        new_rates = []
        for r in latest["rates"]:
            item = dict(r)
            if item["key"] == provider_key:
                if usd is not None:
                    item["usd"] = round(float(usd), 4)
                if eur is not None:
                    item["eur"] = round(float(eur), 4)
                item["status"] = "manual"
                item["note"] = "Manuel güncellendi (" + datetime.now().strftime("%H:%M") + ")"
            new_rates.append(item)

        meta = self.storage.save_snapshot(new_rates)
        snapshot = {
            "snapshot_id": meta["snapshot_id"],
            "fetched_at": meta["fetched_at"],
            "rates": new_rates,
        }
        self._current_snapshot = snapshot
        recommended = compute_recommended(
            new_rates, bool(settings.get("include_market_in_avg", True))
        )
        return {
            "snapshot": snapshot,
            "recommended": recommended,
            "malitur": compute_malitur_analysis(new_rates, settings, recommended),
            "history": self.storage.get_history(limit=20),
        }

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        return self.storage.save_settings(updates)

    def clear_history(self) -> dict[str, Any]:
        self.storage.clear_history()
        self._current_snapshot = None
        return {"ok": True, "history": []}

    def open_url(self, url: str) -> dict[str, Any]:
        if url and url.startswith(("https://", "http://")):
            webbrowser.open(url)
            return {"ok": True}
        return {"ok": False}

    def open_recommended_window(self) -> dict[str, Any]:
        """Open a dedicated floating always-on-top window displaying Önerilen Kur."""
        try:
            import webview

            if self._recommended_window is not None:
                try:
                    self._recommended_window.restore()
                    self._recommended_window.show()
                    return {"ok": True, "mode": "focused"}
                except Exception:
                    self._recommended_window = None

            rec_file = _get_web_dir() / "recommended.html"
            win = webview.create_window(
                title="Önerilen Kur — Ortalama",
                url=rec_file.as_uri(),
                js_api=self,
                width=460,
                height=540,
                min_size=(380, 420),
                on_top=True,
                background_color="#0b1120",
            )

            def _on_closed() -> None:
                self._recommended_window = None

            win.events.closed += _on_closed
            self._recommended_window = win
            return {"ok": True, "mode": "desktop"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def export_csv(self) -> dict[str, Any]:
        latest = self.storage.get_latest_snapshot()
        if not latest:
            return {"ok": False, "error": "Dışa aktarılacak kur verisi yok."}

        settings = self.storage.get_settings()
        ref = next((r for r in latest["rates"] if r["key"] == "kapalicarsi"), None)
        ref_usd = ref["usd"] if ref else None
        ref_eur = ref["eur"] if ref else None
        rec = compute_recommended(latest["rates"], bool(settings.get("include_market_in_avg", True)))

        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";")
        writer.writerow([
            "Tarih",
            "Firma",
            "USD Alış",
            "USD Satış/Kur",
            "USD Fark (Kapalı Çarşı)",
            "EUR Alış",
            "EUR Satış/Kur",
            "EUR Fark (Kapalı Çarşı)",
            "Durum",
            "Not",
        ])
        for r in latest["rates"]:
            usd_diff = (
                f"{r['usd'] - ref_usd:+.4f}".replace(".", ",")
                if r.get("usd") and ref_usd and r["key"] != "kapalicarsi"
                else ""
            )
            eur_diff = (
                f"{r['eur'] - ref_eur:+.4f}".replace(".", ",")
                if r.get("eur") and ref_eur and r["key"] != "kapalicarsi"
                else ""
            )
            writer.writerow([
                latest["fetched_at"],
                r["name"],
                f"{r['usd_buy']:.4f}".replace(".", ",") if r.get("usd_buy") else "",
                f"{r['usd']:.4f}".replace(".", ",") if r.get("usd") else "",
                usd_diff,
                f"{r['eur_buy']:.4f}".replace(".", ",") if r.get("eur_buy") else "",
                f"{r['eur']:.4f}".replace(".", ",") if r.get("eur") else "",
                eur_diff,
                r["status"],
                r.get("note", ""),
            ])

        m_usd = settings.get("malitur_usd")
        m_eur = settings.get("malitur_eur")
        if m_usd is not None or m_eur is not None:
            writer.writerow([
                latest["fetched_at"],
                "MALİTUR (BİZİM KUR)",
                "",
                f"{m_usd:.4f}".replace(".", ",") if m_usd is not None else "",
                f"{m_usd - ref_usd:+.4f}".replace(".", ",") if m_usd is not None and ref_usd else "",
                "",
                f"{m_eur:.4f}".replace(".", ",") if m_eur is not None else "",
                f"{m_eur - ref_eur:+.4f}".replace(".", ",") if m_eur is not None and ref_eur else "",
                "bizim_kur",
                f"Güncelleme: {settings.get('malitur_updated_at') or ''}",
            ])

        writer.writerow([
            latest["fetched_at"],
            "ÖNERİLEN KUR (ORTALAMA)",
            "",
            f"{rec['usd']:.4f}".replace(".", ",") if rec.get("usd") else "",
            f"{rec['usd'] - ref_usd:+.4f}".replace(".", ",") if rec.get("usd") and ref_usd else "",
            "",
            f"{rec['eur']:.4f}".replace(".", ",") if rec.get("eur") else "",
            f"{rec['eur'] - ref_eur:+.4f}".replace(".", ",") if rec.get("eur") and ref_eur else "",
            "ortalama",
            f"{rec['usd_count']} USD / {rec['eur_count']} EUR kaynağı",
        ])

        export_dir = _resolve_desktop_dir()
        filename = f"kur_saptama_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        out_path = export_dir / filename
        out_path.write_text("\ufeff" + buf.getvalue(), encoding="utf-8")
        return {"ok": True, "path": str(out_path), "filename": filename}


def _resolve_desktop_dir() -> Path:
    """Find the real Desktop directory on Windows (including localized OneDrive) and macOS."""
    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0:
                p = Path(buf.value)
                if p.exists():
                    return p
        except Exception:
            pass
    for candidate in [
        Path.home() / "OneDrive" / "Masaüstü",
        Path.home() / "OneDrive" / "Desktop",
        Path.home() / "Masaüstü",
        Path.home() / "Desktop",
    ]:
        if candidate.exists():
            return candidate
    return get_app_data_dir()
