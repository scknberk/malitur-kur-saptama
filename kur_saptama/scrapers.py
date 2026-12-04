from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from statistics import median
from typing import Any, Callable

from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

COMMON_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

# For curl_cffi sessions, let curl_cffi provide its own matching User-Agent & Sec-Ch-Ua
CFFI_HEADERS = {
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}


def parse_tr_number(raw: str) -> float | None:
    """Parse Turkish/English formatted numbers like '55.879,50', '55,8795', '1.939', '51.14'."""
    if not raw:
        return None
    s = re.sub(r"[^\d.,]", "", raw.strip())
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif "." in s:
        parts = s.split(".")
        if len(parts) >= 2 and all(len(p) == 3 for p in parts[1:]):
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _is_plausible_rate(val: float | None, low: float = 15.0, high: float = 200.0) -> bool:
    return val is not None and low <= val <= high


def _dominant_rate(ratios: list[float], precision: int = 4) -> float | None:
    """Return the most frequent rounded rate (mode); fall back to median if all unique."""
    if not ratios:
        return None
    rounded = [round(r, precision) for r in ratios]
    counts = Counter(rounded)
    top_val, top_cnt = counts.most_common(1)[0]
    if top_cnt >= 2:
        return top_val
    return round(median(ratios), precision)


def _new_session() -> cffi_requests.Session:
    return cffi_requests.Session(impersonate="chrome")


def _result_template(
    key: str,
    name: str,
    category: str,
    source_url: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "name": name,
        "category": category,
        "usd": None,
        "eur": None,
        "usd_buy": None,
        "eur_buy": None,
        "status": "error",
        "source_url": source_url,
        "note": "",
        "elapsed_ms": 0,
    }


def _finalize_status(res: dict[str, Any], started: float) -> dict[str, Any]:
    res["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    if res["usd"] is not None:
        res["usd"] = round(float(res["usd"]), 4)
    if res["eur"] is not None:
        res["eur"] = round(float(res["eur"]), 4)
    if res["usd_buy"] is not None:
        res["usd_buy"] = round(float(res["usd_buy"]), 4)
    if res["eur_buy"] is not None:
        res["eur_buy"] = round(float(res["eur_buy"]), 4)

    if res["usd"] is not None and res["eur"] is not None:
        res["status"] = "ok"
    elif res["usd"] is not None or res["eur"] is not None:
        res["status"] = "partial"
    else:
        res["status"] = "error"
    return res


# ---------------------------------------------------------------------------
# 1. Kapalı Çarşı (Altınkaynak Kapalı Çarşı JSON + doviz.com + Truncgil)
# ---------------------------------------------------------------------------
def _fetch_kapalicarsi_altinkaynak(res: dict[str, Any]) -> bool:
    url = "https://static.altinkaynak.com/public/Currency"
    s = _new_session()
    r = s.get(url, headers=COMMON_HEADERS, timeout=10)
    if r.status_code != 200:
        return False
    items = r.json()
    updated = ""
    for item in items:
        kod = str(item.get("Kod") or "").upper()
        buy = parse_tr_number(str(item.get("Alis") or ""))
        sell = parse_tr_number(str(item.get("Satis") or ""))
        if kod == "USD" and _is_plausible_rate(sell):
            res["usd_buy"] = buy
            res["usd"] = sell
            updated = str(item.get("GuncellenmeZamani") or "")
        elif kod == "EUR" and _is_plausible_rate(sell):
            res["eur_buy"] = buy
            res["eur"] = sell
            if not updated:
                updated = str(item.get("GuncellenmeZamani") or "")
    if res["usd"] and res["eur"]:
        res["source_url"] = "https://www.altinkaynak.com/Doviz/Kur/Guncel"
        time_part = updated.split(" ")[-1] if updated else ""
        res["note"] = f"Altınkaynak Kapalı Çarşı ({time_part})" if time_part else "Altınkaynak Kapalı Çarşı canlı"
        return True
    return False


def _fetch_kapalicarsi_doviz(res: dict[str, Any]) -> bool:
    url = "https://kur.doviz.com/kapalicarsi"
    s = _new_session()
    r = s.get(url, headers=COMMON_HEADERS, timeout=12)
    if r.status_code != 200:
        return False
    soup = BeautifulSoup(r.text, "html.parser")
    for tr in soup.select("table tr"):
        row_text = " ".join(tr.get_text(" ", strip=True).split())
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue
        upper = row_text.upper()
        first_col = cells[0].upper()
        if first_col.startswith("USD") and "DOLAR" in upper and "EURO" not in upper:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["usd_buy"] = buy
                res["usd"] = sell
        elif first_col.startswith("EUR") and "EURO" in upper and "DOLAR" not in upper:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["eur_buy"] = buy
                res["eur"] = sell
    if res["usd"] and res["eur"]:
        res["source_url"] = url
        res["note"] = "Kapalı Çarşı canlı alış/satış (doviz.com)"
        return True
    return False


def fetch_kapalicarsi(preferred_source: str = "altinkaynak") -> dict[str, Any]:
    started = time.perf_counter()
    res = _result_template(
        "kapalicarsi",
        "Kapalı Çarşı",
        "market",
        "https://www.altinkaynak.com/Doviz/Kur/Guncel",
    )

    order = (
        [_fetch_kapalicarsi_doviz, _fetch_kapalicarsi_altinkaynak]
        if preferred_source == "doviz"
        else [_fetch_kapalicarsi_altinkaynak, _fetch_kapalicarsi_doviz]
    )
    last_err = ""
    for fn in order:
        try:
            if fn(res):
                return _finalize_status(res, started)
        except Exception as exc:
            last_err = str(exc)

    # Tertiary fallback: Truncgil Finance API
    try:
        fallback_url = "https://finance.truncgil.com/api/today.json"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(fallback_url, headers=COMMON_HEADERS)
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        rates = data.get("Rates", {})
        usd_obj = rates.get("USD", {})
        eur_obj = rates.get("EUR", {})
        if usd_obj.get("Selling"):
            res["usd"] = float(usd_obj["Selling"])
            res["usd_buy"] = float(usd_obj.get("Buying", res["usd"]))
        if eur_obj.get("Selling"):
            res["eur"] = float(eur_obj["Selling"])
            res["eur_buy"] = float(eur_obj.get("Buying", res["eur"]))
        if res["usd"] and res["eur"]:
            res["source_url"] = fallback_url
            res["note"] = "Serbest piyasa yedek kaynak (Truncgil)"
    except Exception as exc:
        res["note"] = f"Kapalı Çarşı verisi alınamadı: {last_err or exc}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 1b. TCMB — Türkiye Cumhuriyet Merkez Bankası (today.xml)
# ---------------------------------------------------------------------------
def fetch_tcmb(rate_type: str = "forex") -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.tcmb.gov.tr/kurlar/today.xml"
    res = _result_template(
        "tcmb",
        "Merkez Bankası",
        "official",
        "https://www.tcmb.gov.tr/kurlar/kurlar_tr.html",
    )

    xml_bytes: bytes | None = None
    last_err = ""
    try:
        s = _new_session()
        r = s.get(url, headers=COMMON_HEADERS, timeout=12)
        if r.status_code == 200 and r.content:
            xml_bytes = r.content
    except Exception as exc:
        last_err = str(exc)

    if not xml_bytes:
        try:
            ctx = ssl.create_default_context()
            req = urllib.request.Request(url, headers=COMMON_HEADERS)
            with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
                xml_bytes = resp.read()
        except Exception as exc:
            last_err = str(exc)

    if xml_bytes:
        try:
            root = ET.fromstring(xml_bytes)
            tarih = root.attrib.get("Tarih", "")
            use_banknote = rate_type == "banknote"
            buy_tag = "BanknoteBuying" if use_banknote else "ForexBuying"
            sell_tag = "BanknoteSelling" if use_banknote else "ForexSelling"
            alt_sell_tag = "ForexSelling" if use_banknote else "BanknoteSelling"

            alt_usd = None
            alt_eur = None
            for cur in root.findall("Currency"):
                code = (cur.attrib.get("CurrencyCode") or "").upper()
                if code not in ("USD", "EUR"):
                    continue
                buy_v = parse_tr_number(cur.findtext(buy_tag) or "")
                sell_v = parse_tr_number(cur.findtext(sell_tag) or "")
                alt_v = parse_tr_number(cur.findtext(alt_sell_tag) or "")
                if code == "USD" and _is_plausible_rate(sell_v):
                    res["usd_buy"] = buy_v
                    res["usd"] = sell_v
                    alt_usd = alt_v
                elif code == "EUR" and _is_plausible_rate(sell_v):
                    res["eur_buy"] = buy_v
                    res["eur"] = sell_v
                    alt_eur = alt_v

            if res["usd"] and res["eur"]:
                kind_lbl = "Efektif Satış" if use_banknote else "Döviz Satış"
                alt_lbl = "Döviz Satış" if use_banknote else "Efektif Satış"
                extra = ""
                if alt_usd and alt_eur:
                    extra = f" · {alt_lbl}: {alt_usd:.4f} $ / {alt_eur:.4f} €".replace(".", ",")
                res["note"] = f"TCMB {kind_lbl} ({tarih}){extra}"
        except Exception as exc:
            res["note"] = f"TCMB XML ayrıştırma hatası: {exc}"
    else:
        res["note"] = f"TCMB verisi alınamadı: {last_err}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 1c. Garanti BBVA (kur.doviz.com/garanti-bbva + canlidoviz.com fallback)
# ---------------------------------------------------------------------------
def _fetch_garanti_doviz(res: dict[str, Any]) -> bool:
    url = "https://kur.doviz.com/garanti-bbva"
    s = _new_session()
    r = s.get(url, headers=CFFI_HEADERS, timeout=16)
    if r.status_code != 200:
        return False
    soup = BeautifulSoup(r.text, "html.parser")
    updated = ""
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue
        first_col = cells[0].upper()
        upper = " ".join(cells).upper()
        if first_col.startswith("USD") and "DOLAR" in upper and "EURO" not in upper:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["usd_buy"] = buy
                res["usd"] = sell
                if len(cells) >= 4 and re.search(r"\d{2}:\d{2}", cells[3]):
                    updated = cells[3].strip()
        elif first_col.startswith("EUR") and "EURO" in upper and "DOLAR" not in upper:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["eur_buy"] = buy
                res["eur"] = sell
                if not updated and len(cells) >= 4 and re.search(r"\d{2}:\d{2}", cells[3]):
                    updated = cells[3].strip()
    if res["usd"] and res["eur"]:
        res["source_url"] = "https://www.garantibbva.com.tr/doviz-kurlari"
        res["note"] = f"Garanti BBVA canlı alış/satış ({updated})" if updated else "Garanti BBVA canlı alış/satış"
        return True
    return False


def _fetch_garanti_canlidoviz(res: dict[str, Any]) -> bool:
    url = "https://canlidoviz.com/doviz-kurlari/garanti-bankasi"
    s = _new_session()
    r = s.get(url, headers=CFFI_HEADERS, timeout=16)
    if r.status_code != 200:
        return False
    soup = BeautifulSoup(r.text, "html.parser")
    updated = ""
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue
        first_col = cells[0].upper()
        if first_col.startswith("USD") and "EURO" not in first_col:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["usd_buy"] = buy
                res["usd"] = sell
                for c in reversed(cells):
                    if re.search(r"\d{2}:\d{2}", c):
                        updated = c.strip()[:8]
                        break
        elif first_col.startswith("EUR") and "DOLAR" not in first_col:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["eur_buy"] = buy
                res["eur"] = sell
    if res["usd"] and res["eur"]:
        res["source_url"] = "https://www.garantibbva.com.tr/doviz-kurlari"
        res["note"] = f"Garanti BBVA canlı alış/satış ({updated})" if updated else "Garanti BBVA canlı alış/satış"
        return True
    return False


def fetch_garanti() -> dict[str, Any]:
    started = time.perf_counter()
    res = _result_template(
        "garanti",
        "Garanti BBVA",
        "bank",
        "https://www.garantibbva.com.tr/doviz-kurlari",
    )
    last_err = ""
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        candidates = []
        for fn in (_fetch_garanti_doviz, _fetch_garanti_canlidoviz):
            cand = dict(res)
            candidates.append((pool.submit(fn, cand), cand))
        for fut in as_completed([f for f, _ in candidates]):
            cand = next(c for f, c in candidates if f is fut)
            try:
                if fut.result() and cand.get("usd") and cand.get("eur"):
                    return _finalize_status(cand, started)
            except Exception as exc:
                last_err = str(exc)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    res["note"] = f"Garanti BBVA verisi alınamadı: {last_err}" if last_err else "Garanti BBVA verisi alınamadı"
    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 1d. Yapı Kredi FX (yapikredi.com.tr + canlidoviz.com parallel race)
# ---------------------------------------------------------------------------
def _fetch_yapikredi_official(res: dict[str, Any]) -> bool:
    url = "https://www.yapikredi.com.tr/yatirimci-kosesi/doviz-kurlari/"
    s = _new_session()
    r = s.get(url, headers=CFFI_HEADERS, timeout=16)
    if r.status_code != 200:
        return False
    soup = BeautifulSoup(r.text, "html.parser")
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 4:
            continue
        code = cells[0].strip().upper()
        if code == "USD":
            buy = parse_tr_number(cells[2])
            sell = parse_tr_number(cells[3])
            if _is_plausible_rate(sell):
                res["usd_buy"] = buy
                res["usd"] = sell
        elif code == "EUR":
            buy = parse_tr_number(cells[2])
            sell = parse_tr_number(cells[3])
            if _is_plausible_rate(sell):
                res["eur_buy"] = buy
                res["eur"] = sell
    if res["usd"] and res["eur"]:
        res["source_url"] = url
        res["note"] = "Yapı Kredi FX canlı alış/satış (resmi)"
        return True
    return False


def _fetch_yapikredi_canlidoviz(res: dict[str, Any]) -> bool:
    url = "https://canlidoviz.com/doviz-kurlari/yapi-kredi"
    s = _new_session()
    r = s.get(url, headers=CFFI_HEADERS, timeout=16)
    if r.status_code != 200:
        return False
    soup = BeautifulSoup(r.text, "html.parser")
    updated = ""
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue
        first_col = cells[0].upper()
        if first_col.startswith("USD") and "EURO" not in first_col:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["usd_buy"] = buy
                res["usd"] = sell
                for c in reversed(cells):
                    if re.search(r"\d{2}:\d{2}", c):
                        updated = c.strip()[:8]
                        break
        elif first_col.startswith("EUR") and "DOLAR" not in first_col:
            buy = parse_tr_number(cells[1])
            sell = parse_tr_number(cells[2])
            if _is_plausible_rate(sell):
                res["eur_buy"] = buy
                res["eur"] = sell
    if res["usd"] and res["eur"]:
        res["source_url"] = "https://www.yapikredi.com.tr/yatirimci-kosesi/doviz-kurlari/"
        res["note"] = f"Yapı Kredi FX canlı alış/satış ({updated})" if updated else "Yapı Kredi FX canlı alış/satış"
        return True
    return False


def fetch_yapikredi() -> dict[str, Any]:
    started = time.perf_counter()
    res = _result_template(
        "yapikredi",
        "Yapı Kredi FX",
        "bank",
        "https://www.yapikredi.com.tr/yatirimci-kosesi/doviz-kurlari/",
    )
    last_err = ""
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        candidates = []
        for fn in (_fetch_yapikredi_official, _fetch_yapikredi_canlidoviz):
            cand = dict(res)
            candidates.append((pool.submit(fn, cand), cand))
        for fut in as_completed([f for f, _ in candidates]):
            cand = next(c for f, c in candidates if f is fut)
            try:
                if fut.result() and cand.get("usd") and cand.get("eur"):
                    return _finalize_status(cand, started)
            except Exception as exc:
                last_err = str(exc)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    res["note"] = f"Yapı Kredi FX verisi alınamadı: {last_err}" if last_err else "Yapı Kredi FX verisi alınamadı"
    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 2. Tatilsepeti (direct JS variables on yurtdisi-turlar)
# ---------------------------------------------------------------------------
def fetch_tatilsepeti() -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.tatilsepeti.com/yurtdisi-turlar"
    res = _result_template("tatilsepeti", "Tatilsepeti", "agency", url)

    try:
        s = _new_session()
        r = s.get(url, headers=COMMON_HEADERS, timeout=15)
        r.raise_for_status()
        html = r.text

        usd_m = re.search(
            r'(?:ttl_exchange_rate_usd|\busd)\s*=\s*["\']?(\d{2}[.,]\d{2,4})["\']?',
            html,
            re.I,
        )
        eur_m = re.search(
            r'(?:ttl_exchange_rate_eur|\beur)\s*=\s*["\']?(\d{2}[.,]\d{2,4})["\']?',
            html,
            re.I,
        )

        if usd_m:
            val = parse_tr_number(usd_m.group(1))
            if _is_plausible_rate(val):
                res["usd"] = val
        if eur_m:
            val = parse_tr_number(eur_m.group(1))
            if _is_plausible_rate(val):
                res["eur"] = val

        if res["usd"] and res["eur"]:
            res["note"] = "Doğrudan site kur değişkeni"
        else:
            res["note"] = "Kur değişkenleri sayfada bulunamadı"
    except Exception as exc:
        res["note"] = f"Hata: {exc}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 3. Jolly Tur (data-currency + data-priceTl vs displayed price, dominant mode)
# ---------------------------------------------------------------------------
def fetch_jolly() -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.jollytur.com/amerika-turlari"
    res = _result_template("jolly", "Jolly Tur", "agency", url)

    try:
        s = _new_session()
        usd_ratios: list[float] = []
        eur_ratios: list[float] = []

        for page_url in [
            "https://www.jollytur.com/amerika-turlari",
            "https://www.jollytur.com/misir-turlari",
        ]:
            r = s.get(page_url, headers=COMMON_HEADERS, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            for el in soup.select("[data-pricetl], [data-priceTl]"):
                curr = (el.get("data-currency") or "").strip()
                tl_raw = el.get("data-pricetl") or el.get("data-priceTl") or ""
                tl_val = parse_tr_number(tl_raw)
                text_val = parse_tr_number(el.get_text(" ", strip=True))
                if not tl_val or not text_val or text_val <= 10:
                    continue
                ratio = tl_val / text_val
                if not _is_plausible_rate(ratio):
                    continue
                if "$" in curr or "USD" in curr.upper():
                    usd_ratios.append(ratio)
                elif "€" in curr or "EUR" in curr.upper() or "\u20ac" in curr:
                    eur_ratios.append(ratio)
            if len(usd_ratios) >= 5 and len(eur_ratios) >= 5:
                break

        res["usd"] = _dominant_rate(usd_ratios, precision=2)
        res["eur"] = _dominant_rate(eur_ratios, precision=2)

        if res["usd"] and res["eur"]:
            res["note"] = f"Canlı tur dönüşümü ({len(usd_ratios)} USD, {len(eur_ratios)} EUR)"
        else:
            res["note"] = "Bazı kurlar sayfadan çıkarılamadı"
    except Exception as exc:
        res["note"] = f"Hata: {exc}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 4. Tatilbudur (c-card__current-price + c-card__price--text TL equivalent)
# ---------------------------------------------------------------------------
def _extract_tatilbudur_rates(html: str, target_currency: str) -> list[float]:
    ratios: list[float] = []
    pattern = re.compile(
        r'class="c-card__current-price[^"]*"[^>]*>\s*([\d.,]+)\s*'
        + re.escape(target_currency)
        + r"\s*</div>.*?(\d{1,3}(?:\.\d{3})*,\d{2})\s*TL",
        re.S | re.I,
    )
    for foreign_str, tl_str in pattern.findall(html):
        foreign_val = parse_tr_number(foreign_str)
        tl_val = parse_tr_number(tl_str)
        if foreign_val and tl_val and foreign_val > 20:
            ratio = tl_val / foreign_val
            if _is_plausible_rate(ratio):
                ratios.append(ratio)
    return ratios


def fetch_tatilbudur() -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.tatilbudur.com/yurtdisi-turlar"
    res = _result_template("tatilbudur", "Tatilbudur", "agency", url)

    try:
        s = _new_session()
        usd_ratios: list[float] = []
        eur_ratios: list[float] = []

        for page_url, want_curr in [
            ("https://www.tatilbudur.com/yurtdisi-turlar/amerika-turlari", "USD"),
            ("https://www.tatilbudur.com/yurtdisi-turlar/vizesiz-turlar", "EUR"),
        ]:
            r = s.get(page_url, headers=COMMON_HEADERS, timeout=18)
            if r.status_code != 200:
                continue
            if want_curr == "USD":
                usd_ratios.extend(_extract_tatilbudur_rates(r.text, "USD"))
                if not eur_ratios:
                    eur_ratios.extend(_extract_tatilbudur_rates(r.text, "EUR"))
            else:
                eur_ratios.extend(_extract_tatilbudur_rates(r.text, "EUR"))
                if not usd_ratios:
                    usd_ratios.extend(_extract_tatilbudur_rates(r.text, "USD"))

        res["usd"] = _dominant_rate(usd_ratios, precision=4)
        res["eur"] = _dominant_rate(eur_ratios, precision=4)

        if res["usd"] and res["eur"]:
            res["note"] = f"Canlı tur TL karşılığı ({len(usd_ratios)} USD, {len(eur_ratios)} EUR)"
        else:
            res["note"] = "Kur verisi eksik döndü"
    except Exception as exc:
        res["note"] = f"Hata: {exc}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 5. Touristica (other-price USD/EUR + itemprop="price" TL)
# ---------------------------------------------------------------------------
def _extract_touristica_rate(html: str, currency: str) -> tuple[float | None, int]:
    pattern = re.compile(
        r"([\d.]+)\s*"
        + re.escape(currency)
        + r'.*?itemprop="price"[^>]*>\s*([\d.,]+)\s*TL',
        re.S,
    )
    pairs: list[tuple[float, float, float]] = []
    for f_str, tl_str in pattern.findall(html):
        f_val = parse_tr_number(f_str)
        tl_val = parse_tr_number(tl_str)
        if f_val and tl_val and f_val > 50:
            r = tl_val / f_val
            if _is_plausible_rate(r):
                pairs.append((f_val, tl_val, r))
    if not pairs:
        return None, 0
    # Filter outliers far from median, then take high-value weighted ratio
    med = median(p[2] for p in pairs)
    clean = [p for p in pairs if abs(p[2] - med) <= 0.05] or pairs
    # Larger tour amounts have tiny ±0.5 TL rounding error; weight by amount^2
    w_num = sum((p[0] ** 2) * p[2] for p in clean)
    w_den = sum(p[0] ** 2 for p in clean)
    return round(w_num / w_den, 4), len(clean)


def fetch_touristica() -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.touristica.com.tr/yurtdisi-turlar"
    res = _result_template("touristica", "Touristica", "agency", url)

    try:
        s = _new_session()
        r_usd = s.get("https://www.touristica.com.tr/amerika-turlari", headers=COMMON_HEADERS, timeout=15)
        u_count = 0
        e_count = 0
        if r_usd.status_code == 200:
            res["usd"], u_count = _extract_touristica_rate(r_usd.text, "USD")

        r_eur = s.get("https://www.touristica.com.tr/italya-turlari", headers=COMMON_HEADERS, timeout=15)
        if r_eur.status_code == 200:
            res["eur"], e_count = _extract_touristica_rate(r_eur.text, "EUR")

        if res["usd"] and res["eur"]:
            res["note"] = f"Ağırlıklı tur dönüşümü ({u_count} USD, {e_count} EUR)"
        else:
            res["note"] = "Bazı kurlar sayfadan çıkarılamadı"
    except Exception as exc:
        res["note"] = f"Hata: {exc}"

    return _finalize_status(res, started)


# ---------------------------------------------------------------------------
# 6. SSC Tur (/ajax/updateRooms/{tid} returns exact JSON "rate")
# ---------------------------------------------------------------------------
SSC_KNOWN_USD_TOURS = [
    "/turkmenistan-hava-yollari-ile-vietnam-laos-kambocya-tayland-turu--11-gece-otel-konaklamali-",
    "/turk-havayollari-ile-asyanin-uc-buyuk-efsanesi-guney-kore-japonya-cin-11-gece-otel-konakmali",
]

SSC_KNOWN_EUR_TOURS = [
    "/vizesiz-air-cairo-ile-kizildeniz-ruyasi-prestij-sharm-el-sheikh-turu-3-gece5-gun",
]


def _ssc_get_rate_from_tour(
    session: cffi_requests.Session,
    tour_path: str,
    diag: list[str] | None = None,
) -> tuple[float | None, str | None]:
    url = "https://www.ssc.com.tr" + tour_path
    r = None
    for _ in range(2):
        try:
            r = session.get(url, headers=CFFI_HEADERS, timeout=15)
            if r.status_code == 200 and len(r.text) > 1000:
                break
            if diag is not None:
                diag.append(f"GET {r.status_code}")
        except Exception as exc:
            if diag is not None:
                diag.append(f"GET err:{type(exc).__name__}")
            time.sleep(0.3)
    if not r or r.status_code != 200:
        return None, None

    tid_m = re.search(r'data-tid="(\d+)"', r.text)
    if not tid_m:
        return None, None
    tid = tid_m.group(1)
    av_m = re.search(r"availableDates\s*=\s*(\[[^\]]+\])", r.text)
    dates = list(
        dict.fromkeys(
            re.findall(r"\d{2}\.\d{2}\.202[6-9]", av_m.group(1) if av_m else r.text)
        )
    )
    if not dates:
        return None, None

    ajax_headers = {
        **CFFI_HEADERS,
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://www.ssc.com.tr",
        "Referer": url,
    }
    for dt in dates[:6]:
        try:
            r2 = session.post(
                "https://www.ssc.com.tr/ajax/getOptionsByDate/",
                data={"dateid": dt, "tid": tid},
                headers=ajax_headers,
                timeout=12,
            )
        except Exception:
            continue

        opt_m = re.search(r'<input[^>]*name="option"[^>]*value="(\d+)"', r2.text)
        opts = (
            [opt_m.group(1)]
            if opt_m
            else [v for v in re.findall(r'<option[^>]*value="(\d+)"', r2.text) if v != "0"]
        )
        rooms_sel = re.search(r'<select[^>]*name="room"[^>]*>(.*?)</select>', r2.text, re.S)
        rooms = (
            [v for v in re.findall(r'value="(\d+)"', rooms_sel.group(1)) if v != "0"]
            if rooms_sel
            else []
        )
        if not opts:
            continue

        for opt_val in opts[:2]:
            room_candidates = rooms[:2] if rooms else [None]
            for room_val in room_candidates:
                form = {
                    "option": opt_val,
                    "dateid": dt,
                    "wami": "0",
                    "pax[adult][]": "2",
                    "pax[child][]": "0",
                    "pax[baby][]": "0",
                }
                if room_val:
                    form["room"] = room_val
                try:
                    r4 = session.post(
                        f"https://www.ssc.com.tr/ajax/updateRooms/{tid}",
                        data=form,
                        headers=ajax_headers,
                        timeout=12,
                    )
                    payload = r4.json()
                except Exception:
                    continue
                rate = payload.get("rate")
                cur = (payload.get("total_real_price_cur") or "").upper()
                if rate is not None:
                    try:
                        f_rate = float(rate)
                        if _is_plausible_rate(f_rate):
                            return f_rate, cur
                    except (TypeError, ValueError):
                        pass
    return None, None


def _ssc_find_tours_by_symbol(
    session: cffi_requests.Session,
    categories: list[str],
    symbol: str,
    exclude: set[str] | None = None,
) -> list[str]:
    found: list[str] = []
    skip = exclude or set()
    for cat in categories:
        try:
            r = session.get(f"https://www.ssc.com.tr/{cat}", headers=CFFI_HEADERS, timeout=14)
            if r.status_code != 200:
                continue
            cards = re.findall(
                r'<div class="tprice[^>]*>(.*?)</div>.*?href="([^"]+)"',
                r.text,
                re.S,
            )
            for price_html, href in cards:
                if symbol in price_html and href.startswith("/") and href not in skip and href not in found:
                    found.append(href)
        except Exception:
            continue
    return found


def _ssc_fetch_currency(
    known_tours: list[str],
    categories: list[str],
    symbol: str,
    want_cur: str,
    diag: list[str] | None = None,
) -> float | None:
    for profile in ("chrome", "safari"):
        s = cffi_requests.Session(impersonate=profile)
        tried: set[str] = set()

        for path in known_tours:
            tried.add(path)
            rate, cur = _ssc_get_rate_from_tour(s, path, diag=diag)
            if rate and (cur == want_cur or cur == ""):
                return rate

        discovered = _ssc_find_tours_by_symbol(s, categories, symbol, exclude=tried)
        for path in discovered[:8]:
            rate, cur = _ssc_get_rate_from_tour(s, path, diag=diag)
            if rate and (cur == want_cur or cur == ""):
                return rate

        # If Cloudflare 403 blocked every request, try next profile once
        if diag and not any("403" in d for d in diag):
            break

    return None


def fetch_ssc() -> dict[str, Any]:
    started = time.perf_counter()
    url = "https://www.ssc.com.tr/"
    res = _result_template("ssc", "SSC Tur", "agency", url)
    diag: list[str] = []

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_usd = pool.submit(
                _ssc_fetch_currency,
                SSC_KNOWN_USD_TOURS,
                ["tayland-turlari", "uzakdogu-turlari", "afrika-turlari", "misir-turlari", "amerika-turlari"],
                "$",
                "USD",
                diag,
            )
            f_eur = pool.submit(
                _ssc_fetch_currency,
                SSC_KNOWN_EUR_TOURS,
                ["misir-turlari", "avrupa-turlari", "vizesiz-turlar", "dubai-turlari"],
                "€",
                "EUR",
                diag,
            )
            res["usd"] = f_usd.result()
            res["eur"] = f_eur.result()

        if res["usd"] and res["eur"]:
            res["note"] = "SSC rezervasyon motoru doğrudan kur JSON"
        else:
            # On cloud servers geo-restricted by SSC's Cloudflare (HTTP 403),
            # fall back to the latest auto-synced Turkish-origin SSC rate.
            synced = _fetch_ssc_synced_fallback()
            if synced:
                res["usd"] = synced["usd"]
                res["eur"] = synced["eur"]
                ts = synced.get("updated_at") or ""
                res["note"] = f"Otomatik senkronize SSC kuru ({ts})" if ts else "Otomatik senkronize SSC kuru"
            else:
                detail = f" ({', '.join(dict.fromkeys(diag))[:60]})" if diag else ""
                res["note"] = f"SSC erişimi kısıtlı{detail}"
    except Exception as exc:
        res["note"] = f"Hata: {exc}"

    return _finalize_status(res, started)


def _fetch_ssc_synced_fallback() -> dict[str, Any] | None:
    """Read latest auto-synced SSC rate published by the Turkish desktop sync job."""
    sync_url = os.environ.get(
        "SSC_SYNC_STATE_URL",
        "https://raw.githubusercontent.com/scknberk/malitur-kur-saptama/main/synced_state.json",
    )
    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(
            f"{sync_url}?t={int(time.time())}",
            headers={"User-Agent": "kur-saptama-cloud", "Cache-Control": "no-cache"},
        )
        with urllib.request.urlopen(req, timeout=6, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        ssc = data.get("ssc") or {}
        u = float(ssc["usd"]) if ssc.get("usd") is not None else None
        e = float(ssc["eur"]) if ssc.get("eur") is not None else None
        if _is_plausible_rate(u) and _is_plausible_rate(e):
            return {"usd": u, "eur": e, "updated_at": ssc.get("updated_at", "")}
    except Exception:
        pass
    return None


PROVIDERS: list[tuple[str, Callable[..., dict[str, Any]]]] = [
    ("kapalicarsi", fetch_kapalicarsi),
    ("tcmb", fetch_tcmb),
    ("garanti", fetch_garanti),
    ("yapikredi", fetch_yapikredi),
    ("ssc", fetch_ssc),
    ("jolly", fetch_jolly),
    ("touristica", fetch_touristica),
    ("tatilbudur", fetch_tatilbudur),
    ("tatilsepeti", fetch_tatilsepeti),
]

PROVIDER_MAP: dict[str, Callable[..., dict[str, Any]]] = dict(PROVIDERS)


def fetch_provider(key: str, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    fn = PROVIDER_MAP.get(key)
    if not fn:
        raise ValueError(f"Bilinmeyen kaynak: {key}")
    if key == "kapalicarsi":
        pref = (settings or {}).get("kapalicarsi_source", "altinkaynak")
        return fetch_kapalicarsi(preferred_source=pref)
    if key == "tcmb":
        rtype = (settings or {}).get("tcmb_rate_type", "forex")
        return fetch_tcmb(rate_type=rtype)
    return fn()


def fetch_all_rates(settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Fetch all 7 sources concurrently and return in canonical display order."""
    results_by_key: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
        future_map = {
            pool.submit(fetch_provider, key, settings): key
            for key, _ in PROVIDERS
        }
        for future in as_completed(future_map):
            key = future_map[future]
            try:
                results_by_key[key] = future.result()
            except Exception as exc:
                res = _result_template(key, key.title(), "agency", "")
                res["note"] = f"Beklenmeyen hata: {exc}"
                results_by_key[key] = res

    return [results_by_key[key] for key, _ in PROVIDERS]
