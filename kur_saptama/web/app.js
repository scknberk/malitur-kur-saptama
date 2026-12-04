(function () {
  "use strict";

  const MARKET_KEYS = new Set(["kapalicarsi", "tcmb", "garanti", "yapikredi"]);

  const state = {
    snapshot: null,
    viewingHistorySnapshot: null,
    previous: {},
    history: [],
    settings: {
      auto_refresh_minutes: 15,
      theme: "dark",
      decimal_places: 4,
      kapalicarsi_source: "altinkaynak",
      tcmb_rate_type: "forex",
      include_market_in_avg: true,
      malitur_usd: null,
      malitur_eur: null,
      malitur_updated_at: null,
    },
    sortBy: "default",
    sortDir: "asc",
    calcCurrency: "eur",
    isRefreshing: false,
    countdownSec: 0,
    countdownTimer: null,
  };

  const isDesktopWebview = () => Boolean(window.pywebview && window.pywebview.api);

  // Detect iOS & PWA standalone mode for Dynamic Island / Notch safe topbar clearance
  (function detectPlatform() {
    const ua = navigator.userAgent || "";
    const isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const isStandalone = window.navigator.standalone === true ||
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    if (isIOS) document.documentElement.classList.add("is-ios");
    if (isStandalone) document.documentElement.classList.add("is-standalone");
  })();

  const api = {
    async call(method, ...args) {
      if (isDesktopWebview() && typeof window.pywebview.api[method] === "function") {
        return await window.pywebview.api[method](...args);
      }
      const headers = { "Content-Type": "application/json" };
      const savedPin = localStorage.getItem("kur_saptama_pin") || "";
      if (savedPin) headers["X-Access-Pin"] = savedPin;

      const resp = await fetch(`/api/${method}`, {
        method: "POST",
        headers,
        body: JSON.stringify({ args }),
      });
      if (resp.status === 401) {
        showPinLock();
        throw new Error("PIN şifresi gerekli");
      }
      if (!resp.ok) throw new Error(`API hatası: ${resp.status}`);
      return await resp.json();
    },
  };

  const els = {
    statusDot: document.getElementById("globalStatusDot"),
    lastUpdated: document.getElementById("lastUpdatedText"),
    countdownPill: document.getElementById("countdownPill"),
    btnRefreshAll: document.getElementById("btnRefreshAll"),
    refreshAllIcon: document.getElementById("refreshAllIcon"),
    btnOpenRecommended: document.getElementById("btnOpenRecommended"),
    btnRemoteAccess: document.getElementById("btnRemoteAccess"),
    btnCopyWhatsapp: document.getElementById("btnCopyWhatsapp"),
    btnExportCsv: document.getElementById("btnExportCsv"),
    btnThemeToggle: document.getElementById("btnThemeToggle"),
    btnBackToLive: document.getElementById("btnBackToLive"),
    tableModeHint: document.getElementById("tableModeHint"),
    liveCounter: document.getElementById("liveCounter"),
    tbody: document.getElementById("ratesTableBody"),
    mobileRateCards: document.getElementById("mobileRateCards"),
    mobileSortBar: document.getElementById("mobileSortBar"),
    mobileBottomNav: document.getElementById("mobileBottomNav"),

    kpiKcUsd: document.getElementById("kpiKcUsd"),
    kpiKcUsdSub: document.getElementById("kpiKcUsdSub"),
    kpiKcEur: document.getElementById("kpiKcEur"),
    kpiKcEurSub: document.getElementById("kpiKcEurSub"),
    kpiTcmbUsd: document.getElementById("kpiTcmbUsd"),
    kpiTcmbUsdSub: document.getElementById("kpiTcmbUsdSub"),
    kpiTcmbEur: document.getElementById("kpiTcmbEur"),
    kpiTcmbEurSub: document.getElementById("kpiTcmbEurSub"),
    kpiGarantiUsd: document.getElementById("kpiGarantiUsd"),
    kpiGarantiUsdSub: document.getElementById("kpiGarantiUsdSub"),
    kpiGarantiEur: document.getElementById("kpiGarantiEur"),
    kpiGarantiEurSub: document.getElementById("kpiGarantiEurSub"),
    kpiYkUsd: document.getElementById("kpiYkUsd"),
    kpiYkUsdSub: document.getElementById("kpiYkUsdSub"),
    kpiYkEur: document.getElementById("kpiYkEur"),
    kpiYkEurSub: document.getElementById("kpiYkEurSub"),
    kpiUsdSpread: document.getElementById("kpiUsdSpread"),
    kpiUsdMin: document.getElementById("kpiUsdMin"),
    kpiUsdMinName: document.getElementById("kpiUsdMinName"),
    kpiUsdMax: document.getElementById("kpiUsdMax"),
    kpiUsdMaxName: document.getElementById("kpiUsdMaxName"),
    kpiEurSpread: document.getElementById("kpiEurSpread"),
    kpiEurMin: document.getElementById("kpiEurMin"),
    kpiEurMinName: document.getElementById("kpiEurMinName"),
    kpiEurMax: document.getElementById("kpiEurMax"),
    kpiEurMaxName: document.getElementById("kpiEurMaxName"),

    recSourceCount: document.getElementById("recSourceCount"),
    chkIncludeMarketAvg: document.getElementById("chkIncludeMarketAvg"),
    recAgencyOnlyHint: document.getElementById("recAgencyOnlyHint"),
    recUsdVal: document.getElementById("recUsdVal"),
    recUsdDiff: document.getElementById("recUsdDiff"),
    recEurVal: document.getElementById("recEurVal"),
    recEurDiff: document.getElementById("recEurDiff"),
    btnRecPopout: document.getElementById("btnRecPopout"),
    btnRecCopy: document.getElementById("btnRecCopy"),

    maliturForm: document.getElementById("maliturForm"),
    maliturUsdInput: document.getElementById("maliturUsdInput"),
    maliturEurInput: document.getElementById("maliturEurInput"),
    maliturUpdatedHint: document.getElementById("maliturUpdatedHint"),
    btnApplyRecommendedToMalitur: document.getElementById("btnApplyRecommendedToMalitur"),
    maliturAnalysisGrid: document.getElementById("maliturAnalysisGrid"),

    calcAmount: document.getElementById("calcAmount"),
    calcResultsGrid: document.getElementById("calcResultsGrid"),
    historyList: document.getElementById("historyList"),
    settingAutoRefresh: document.getElementById("settingAutoRefresh"),
    settingKcSource: document.getElementById("settingKcSource"),
    settingTcmbType: document.getElementById("settingTcmbType"),
    settingDecimals: document.getElementById("settingDecimals"),
    settingDataDir: document.getElementById("settingDataDir"),
    btnClearHistory: document.getElementById("btnClearHistory"),

    manualModal: document.getElementById("manualModal"),
    manualModalTitle: document.getElementById("manualModalTitle"),
    manualRateForm: document.getElementById("manualRateForm"),
    manualKey: document.getElementById("manualKey"),
    manualUsd: document.getElementById("manualUsd"),
    manualEur: document.getElementById("manualEur"),
    btnCloseModal: document.getElementById("btnCloseModal"),
    btnCancelModal: document.getElementById("btnCancelModal"),

    remoteModal: document.getElementById("remoteModal"),
    btnCloseRemoteModal: document.getElementById("btnCloseRemoteModal"),
    remoteTunnelBadge: document.getElementById("remoteTunnelBadge"),
    remoteTunnelSub: document.getElementById("remoteTunnelSub"),
    remoteTunnelUrlRow: document.getElementById("remoteTunnelUrlRow"),
    remoteTunnelUrl: document.getElementById("remoteTunnelUrl"),
    btnCopyTunnelUrl: document.getElementById("btnCopyTunnelUrl"),
    remoteQrWrap: document.getElementById("remoteQrWrap"),
    remoteQrImg: document.getElementById("remoteQrImg"),
    btnStartTunnel: document.getElementById("btnStartTunnel"),
    btnStopTunnel: document.getElementById("btnStopTunnel"),
    remoteLanUrl: document.getElementById("remoteLanUrl"),
    btnToggleLanQr: document.getElementById("btnToggleLanQr"),
    remoteLanQrWrap: document.getElementById("remoteLanQrWrap"),
    remoteLanQrImg: document.getElementById("remoteLanQrImg"),
    btnCopyLanUrl: document.getElementById("btnCopyLanUrl"),
    remotePinBadge: document.getElementById("remotePinBadge"),
    remotePinInput: document.getElementById("remotePinInput"),
    btnSaveRemotePin: document.getElementById("btnSaveRemotePin"),

    pinLockModal: document.getElementById("pinLockModal"),
    pinUnlockForm: document.getElementById("pinUnlockForm"),
    pinUnlockInput: document.getElementById("pinUnlockInput"),

    toastContainer: document.getElementById("toastContainer"),
  };

  function fmtRate(val, decimals) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const d = decimals ?? state.settings.decimal_places ?? 4;
    return Number(val).toFixed(d).replace(".", ",");
  }

  function fmtMoney(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return Number(val).toLocaleString("tr-TR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function fmtSignedMoney(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const sign = val > 0 ? "+" : "";
    return `${sign}${fmtMoney(val)} TL`;
  }

  function fmtDiff(val, ref) {
    if (val == null || ref == null || ref === 0) return null;
    const diff = val - ref;
    const pct = (diff / ref) * 100;
    const sign = diff > 0 ? "+" : "";
    const d = state.settings.decimal_places ?? 4;
    return {
      diff,
      pct,
      text: `${sign}${diff.toFixed(d).replace(".", ",")}`,
      pctText: `${sign}%${pct.toFixed(2).replace(".", ",")}`,
      cls: Math.abs(diff) < 0.0001 ? "diff-zero" : diff > 0 ? "diff-pos" : "diff-neg",
    };
  }

  function parseInputRate(raw) {
    const cleaned = String(raw || "").trim().replace(",", ".");
    if (!cleaned) return null;
    const num = Number(cleaned);
    return Number.isFinite(num) && num > 0 ? num : null;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(message, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    els.toastContainer.appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  function activeSnapshot() {
    return state.viewingHistorySnapshot || state.snapshot;
  }

  function getMaliturRow() {
    const u = state.settings.malitur_usd;
    const e = state.settings.malitur_eur;
    if (u == null && e == null) return null;
    return {
      key: "malitur",
      name: "Malitur",
      category: "own",
      usd: u != null ? Number(u) : null,
      eur: e != null ? Number(e) : null,
      usd_buy: null,
      eur_buy: null,
      status: "manual",
      source_url: "",
      note: state.settings.malitur_updated_at
        ? `Bizim kur (${state.settings.malitur_updated_at})`
        : "Bizim manuel kurumuz",
      elapsed_ms: 0,
    };
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    els.btnThemeToggle.textContent = theme === "dark" ? "☀️" : "🌙";
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute("content", theme === "dark" ? "#111827" : "#ffffff");
    }
  }

  function startCountdown() {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    const mins = Number(state.settings.auto_refresh_minutes || 0);
    if (mins <= 0) {
      els.countdownPill.textContent = "Manuel";
      return;
    }
    state.countdownSec = mins * 60;
    updateCountdownDisplay();
    state.countdownTimer = setInterval(() => {
      if (state.isRefreshing) return;
      state.countdownSec -= 1;
      if (state.countdownSec <= 0) {
        refreshAllRates(true);
      } else {
        updateCountdownDisplay();
      }
    }, 1000);
  }

  function updateCountdownDisplay() {
    const m = Math.floor(state.countdownSec / 60);
    const s = state.countdownSec % 60;
    els.countdownPill.textContent = `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function computeLocalRecommended(rates) {
    const includeMarket = Boolean(state.settings.include_market_in_avg);
    const pool = rates.filter((r) => r.key !== "malitur" && (includeMarket || !MARKET_KEYS.has(r.key)));
    const uVals = pool.map((r) => r.usd).filter((v) => v != null);
    const eVals = pool.map((r) => r.eur).filter((v) => v != null);

    const agPool = rates.filter((r) => !MARKET_KEYS.has(r.key) && r.key !== "malitur");
    const agU = agPool.map((r) => r.usd).filter((v) => v != null);
    const agE = agPool.map((r) => r.eur).filter((v) => v != null);

    const avg = (arr) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null);
    return {
      usd: avg(uVals),
      eur: avg(eVals),
      usdCount: uVals.length,
      eurCount: eVals.length,
      agUsd: avg(agU),
      agEur: avg(agE),
    };
  }

  function renderAll() {
    const snap = activeSnapshot();
    const isHistory = Boolean(state.viewingHistorySnapshot);
    els.btnBackToLive.classList.toggle("hidden", !isHistory);

    if (!snap || !snap.rates || snap.rates.length === 0) {
      els.lastUpdated.textContent = "Henüz kur çekilmedi";
      els.tbody.innerHTML = '<tr><td colspan="7" class="empty-cell">Kurları görmek için "Tümünü Yenile" butonuna tıklayın.</td></tr>';
      renderMaliturAnalysis([]);
      return;
    }

    els.statusDot.className = state.isRefreshing ? "status-dot loading" : "status-dot live";
    els.lastUpdated.textContent = isHistory
      ? `Geçmiş Kayıt: ${snap.fetched_at}`
      : `Son Güncelleme: ${snap.fetched_at}`;
    els.tableModeHint.textContent = isHistory
      ? `Şu anda ${snap.fetched_at} tarihli geçmiş kaydı görüntülüyorsunuz.`
      : "Tüm firmalar Kapalı Çarşı satış kuru ile kıyaslanır. Sıralamak için sütun başlıklarına tıklayın.";

    const rates = snap.rates;
    const market = rates.find((r) => r.key === "kapalicarsi");
    const tcmb = rates.find((r) => r.key === "tcmb");
    const garanti = rates.find((r) => r.key === "garanti");
    const yapikredi = rates.find((r) => r.key === "yapikredi");
    const agencies = rates.filter((r) => !MARKET_KEYS.has(r.key) && r.key !== "malitur");
    const refUsd = market ? market.usd : null;
    const refEur = market ? market.eur : null;

    // KPI Cards: Kapalı Çarşı, TCMB, Garanti BBVA & Yapı Kredi FX
    els.kpiKcUsd.textContent = market && market.usd ? fmtRate(market.usd) : "—";
    els.kpiKcUsdSub.textContent = market && market.usd_buy ? `Alış: ${fmtRate(market.usd_buy)}` : "Satış kuru";
    els.kpiKcEur.textContent = market && market.eur ? fmtRate(market.eur) : "—";
    els.kpiKcEurSub.textContent = market && market.eur_buy ? `Alış: ${fmtRate(market.eur_buy)}` : "Satış kuru";

    els.kpiTcmbUsd.textContent = tcmb && tcmb.usd ? fmtRate(tcmb.usd) : "—";
    els.kpiTcmbUsdSub.textContent = tcmb && tcmb.usd_buy ? `Alış: ${fmtRate(tcmb.usd_buy)}` : "Resmi kur";
    els.kpiTcmbEur.textContent = tcmb && tcmb.eur ? fmtRate(tcmb.eur) : "—";
    els.kpiTcmbEurSub.textContent = tcmb && tcmb.eur_buy ? `Alış: ${fmtRate(tcmb.eur_buy)}` : "Resmi kur";

    if (els.kpiGarantiUsd) {
      els.kpiGarantiUsd.textContent = garanti && garanti.usd ? fmtRate(garanti.usd) : "—";
      els.kpiGarantiUsdSub.textContent = garanti && garanti.usd_buy ? `Alış: ${fmtRate(garanti.usd_buy)}` : "Banka satış";
      els.kpiGarantiEur.textContent = garanti && garanti.eur ? fmtRate(garanti.eur) : "—";
      els.kpiGarantiEurSub.textContent = garanti && garanti.eur_buy ? `Alış: ${fmtRate(garanti.eur_buy)}` : "Banka satış";
    }

    if (els.kpiYkUsd) {
      els.kpiYkUsd.textContent = yapikredi && yapikredi.usd ? fmtRate(yapikredi.usd) : "—";
      els.kpiYkUsdSub.textContent = yapikredi && yapikredi.usd_buy ? `Alış: ${fmtRate(yapikredi.usd_buy)}` : "FX satış";
      els.kpiYkEur.textContent = yapikredi && yapikredi.eur ? fmtRate(yapikredi.eur) : "—";
      els.kpiYkEurSub.textContent = yapikredi && yapikredi.eur_buy ? `Alış: ${fmtRate(yapikredi.eur_buy)}` : "FX satış";
    }

    // Agency Min/Max KPI Cards
    const validUsdAgencies = agencies.filter((a) => a.usd != null);
    const validEurAgencies = agencies.filter((a) => a.eur != null);

    let minUsd = null, maxUsd = null, minEur = null, maxEur = null;
    if (validUsdAgencies.length) {
      minUsd = validUsdAgencies.reduce((a, b) => (a.usd <= b.usd ? a : b));
      maxUsd = validUsdAgencies.reduce((a, b) => (a.usd >= b.usd ? a : b));
      els.kpiUsdMin.textContent = fmtRate(minUsd.usd);
      els.kpiUsdMinName.textContent = minUsd.name;
      els.kpiUsdMax.textContent = fmtRate(maxUsd.usd);
      els.kpiUsdMaxName.textContent = maxUsd.name;
      els.kpiUsdSpread.textContent = `Makas: ${fmtRate(maxUsd.usd - minUsd.usd, 2)} ₺`;
    } else {
      els.kpiUsdMin.textContent = "—"; els.kpiUsdMinName.textContent = "—";
      els.kpiUsdMax.textContent = "—"; els.kpiUsdMaxName.textContent = "—";
      els.kpiUsdSpread.textContent = "—";
    }

    if (validEurAgencies.length) {
      minEur = validEurAgencies.reduce((a, b) => (a.eur <= b.eur ? a : b));
      maxEur = validEurAgencies.reduce((a, b) => (a.eur >= b.eur ? a : b));
      els.kpiEurMin.textContent = fmtRate(minEur.eur);
      els.kpiEurMinName.textContent = minEur.name;
      els.kpiEurMax.textContent = fmtRate(maxEur.eur);
      els.kpiEurMaxName.textContent = maxEur.name;
      els.kpiEurSpread.textContent = `Makas: ${fmtRate(maxEur.eur - minEur.eur, 2)} ₺`;
    } else {
      els.kpiEurMin.textContent = "—"; els.kpiEurMinName.textContent = "—";
      els.kpiEurMax.textContent = "—"; els.kpiEurMaxName.textContent = "—";
      els.kpiEurSpread.textContent = "—";
    }

    const okCount = rates.filter((r) => r.status === "ok" || r.status === "manual").length;
    els.liveCounter.textContent = `${okCount} / ${rates.length} aktif`;

    // Table Rows: Kapalı Çarşı & TCMB pinned at top, Malitur + Agencies sortable below
    const maliturRow = getMaliturRow();
    const sortableList = maliturRow ? [maliturRow, ...agencies] : [...agencies];

    if (state.sortBy !== "default") {
      const dir = state.sortDir === "asc" ? 1 : -1;
      sortableList.sort((a, b) => {
        const getVal = (item) => {
          if (state.sortBy === "usd") return item.usd;
          if (state.sortBy === "eur") return item.eur;
          if (state.sortBy === "usd_diff") return item.usd != null && refUsd != null ? item.usd - refUsd : null;
          if (state.sortBy === "eur_diff") return item.eur != null && refEur != null ? item.eur - refEur : null;
          return null;
        };
        const va = getVal(a);
        const vb = getVal(b);
        if (va == null && vb == null) return 0;
        if (va == null) return 1;
        if (vb == null) return -1;
        return (va - vb) * dir;
      });
    }

    const pinned = [market, tcmb, garanti, yapikredi].filter(Boolean);
    const orderedRows = [...pinned, ...sortableList];
    const isNarrow = window.innerWidth <= 768;

    if (!isNarrow) {
    els.tbody.innerHTML = orderedRows
      .map((item) => {
        const isKc = item.key === "kapalicarsi";
        const isTcmb = item.key === "tcmb";
        const isGaranti = item.key === "garanti";
        const isYk = item.key === "yapikredi";
        const isMalitur = item.key === "malitur";
        const isMarketLike = isKc || isTcmb || isGaranti || isYk;

        const initials = isTcmb
          ? "MB"
          : isGaranti
            ? "GB"
            : isYk
              ? "YK"
              : isMalitur
                ? "ML"
                : item.name
                    .split(" ")
                    .map((w) => w[0])
                    .join("")
                    .slice(0, 2)
                    .toUpperCase();

        const prev = !isHistory ? state.previous[item.key] : null;
        const usdDelta = prev && prev.usd != null && item.usd != null ? item.usd - prev.usd : 0;
        const eurDelta = prev && prev.eur != null && item.eur != null ? item.eur - prev.eur : 0;

        const usdDiff = isKc ? null : fmtDiff(item.usd, refUsd);
        const eurDiff = isKc ? null : fmtDiff(item.eur, refEur);

        const usdPill = !isMarketLike && !isMalitur && minUsd && item.key === minUsd.key && validUsdAgencies.length > 1
          ? '<span class="pill-extreme pill-min">Min</span>'
          : !isMarketLike && !isMalitur && maxUsd && item.key === maxUsd.key && validUsdAgencies.length > 1
            ? '<span class="pill-extreme pill-max">Max</span>'
            : "";

        const eurPill = !isMarketLike && !isMalitur && minEur && item.key === minEur.key && validEurAgencies.length > 1
          ? '<span class="pill-extreme pill-min">Min</span>'
          : !isMarketLike && !isMalitur && maxEur && item.key === maxEur.key && validEurAgencies.length > 1
            ? '<span class="pill-extreme pill-max">Max</span>'
            : "";

        const statusMap = {
          ok: { cls: "badge-ok", label: "Canlı" },
          partial: { cls: "badge-partial", label: "Kısmi" },
          manual: { cls: isMalitur ? "badge-malitur" : "badge-manual", label: isMalitur ? "Bizim Kur" : "Manuel" },
          error: { cls: "badge-error", label: "Hata" },
        };
        const st = statusMap[item.status] || statusMap.error;

        const usdSubHtml = isMarketLike && item.usd_buy
          ? `<span class="rate-sub mono">Alış: ${fmtRate(item.usd_buy)}</span>`
          : Math.abs(usdDelta) >= 0.0001
            ? `<span class="rate-sub mono ${usdDelta > 0 ? "delta-up" : "delta-down"}">${usdDelta > 0 ? "▲" : "▼"} ${Math.abs(usdDelta).toFixed(4).replace(".", ",")}</span>`
            : "";

        const eurSubHtml = isMarketLike && item.eur_buy
          ? `<span class="rate-sub mono">Alış: ${fmtRate(item.eur_buy)}</span>`
          : Math.abs(eurDelta) >= 0.0001
            ? `<span class="rate-sub mono ${eurDelta > 0 ? "delta-up" : "delta-down"}">${eurDelta > 0 ? "▲" : "▼"} ${Math.abs(eurDelta).toFixed(4).replace(".", ",")}</span>`
            : "";

        const rowClass = isKc ? "row-market" : isTcmb ? "row-tcmb" : isGaranti ? "row-garanti" : isYk ? "row-yapikredi" : isMalitur ? "row-malitur" : "";
        const badgeHtml = isKc
          ? '<span class="badge badge-gold">PİYASA</span>'
          : isTcmb
            ? '<span class="badge badge-tcmb">RESMİ</span>'
            : isGaranti
              ? '<span class="badge badge-garanti">BANKA</span>'
              : isYk
                ? '<span class="badge badge-yapikredi">FX</span>'
                : isMalitur
                  ? '<span class="badge badge-malitur">BİZİM KUR</span>'
                  : "";

        const actionsHtml = isMalitur
          ? `<button class="icon-btn" data-action="focus-malitur" title="Malitur kurunu düzenle">✎</button>`
          : `
              <button class="icon-btn" data-action="refresh-one" data-key="${item.key}" title="Bu kaynağı yenile" ${isHistory ? "disabled" : ""}>↻</button>
              <button class="icon-btn" data-action="manual" data-key="${item.key}" title="Manuel kur gir" ${isHistory ? "disabled" : ""}>✎</button>
              ${item.source_url ? `<button class="icon-btn" data-action="open-url" data-url="${escapeHtml(item.source_url)}" title="Web sitesini aç">↗</button>` : ""}
            `;

        return `
          <tr class="${rowClass}" data-key="${item.key}">
            <td>
              <div class="firm-cell">
                <div class="firm-avatar">${initials}</div>
                <div>
                  <div class="firm-name"><span class="firm-name-text">${escapeHtml(item.key === "tcmb" ? "Merkez Bankası" : item.name)}</span> ${badgeHtml}</div>
                  <div class="firm-note">${escapeHtml(item.note || "")}</div>
                </div>
              </div>
            </td>
            <td class="num">
              <div class="rate-main mono">${usdPill} ${fmtRate(item.usd)}</div>
              ${usdSubHtml}
            </td>
            <td class="num mono">
              ${isKc
                ? '<span class="muted">Baz Kur</span>'
                : usdDiff
                  ? `<div class="${usdDiff.cls}">${usdDiff.text}</div><div class="rate-sub">${usdDiff.pctText}</div>`
                  : "—"}
            </td>
            <td class="num">
              <div class="rate-main mono">${eurPill} ${fmtRate(item.eur)}</div>
              ${eurSubHtml}
            </td>
            <td class="num mono">
              ${isKc
                ? '<span class="muted">Baz Kur</span>'
                : eurDiff
                  ? `<div class="${eurDiff.cls}">${eurDiff.text}</div><div class="rate-sub">${eurDiff.pctText}</div>`
                  : "—"}
            </td>
            <td>
              <span class="badge ${st.cls}" title="${escapeHtml(item.note || "")} (${item.elapsed_ms || 0} ms)">
                ${st.label}
              </span>
            </td>
            <td class="actions-col">
              <div class="row-actions">${actionsHtml}</div>
            </td>
          </tr>
        `;
      })
      .join("");
    }

    if (isNarrow) {
      renderMobileCards(orderedRows, { refUsd, refEur, minUsd, maxUsd, minEur, maxEur, validUsdAgencies, validEurAgencies, isHistory });
    }
    renderRecommended();
    renderMaliturAnalysis(rates);
    renderCalculator();
    renderHistory();
  }

  function renderMobileCards(orderedRows, ctx) {
    if (!els.mobileRateCards) return;
    if (!orderedRows || !orderedRows.length) {
      els.mobileRateCards.innerHTML = '<div class="muted" style="text-align:center;padding:20px;">Kurlar yükleniyor...</div>';
      return;
    }

    els.mobileRateCards.innerHTML = orderedRows
      .map((item) => {
        const isKc = item.key === "kapalicarsi";
        const isTcmb = item.key === "tcmb";
        const isGaranti = item.key === "garanti";
        const isYk = item.key === "yapikredi";
        const isMalitur = item.key === "malitur";
        const isMarketLike = isKc || isTcmb || isGaranti || isYk;

        const initials = isTcmb
          ? "MB"
          : isGaranti
            ? "GB"
            : isYk
              ? "YK"
              : isMalitur
                ? "ML"
                : item.name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();

        const cardCls = isKc ? "is-kc" : isTcmb ? "is-tcmb" : isGaranti ? "is-garanti" : isYk ? "is-yapikredi" : isMalitur ? "is-malitur" : "";
        const badgeHtml = isKc
          ? '<span class="badge badge-gold">PİYASA</span>'
          : isTcmb
            ? '<span class="badge badge-tcmb">RESMİ</span>'
            : isGaranti
              ? '<span class="badge badge-garanti">BANKA</span>'
              : isYk
                ? '<span class="badge badge-yapikredi">FX</span>'
                : isMalitur
                  ? '<span class="badge badge-malitur">BİZİM KUR</span>'
                  : "";

        const usdDiff = isKc ? null : fmtDiff(item.usd, ctx.refUsd);
        const eurDiff = isKc ? null : fmtDiff(item.eur, ctx.refEur);

        const usdPill = !isMarketLike && !isMalitur && ctx.minUsd && item.key === ctx.minUsd.key && ctx.validUsdAgencies.length > 1
          ? '<span class="pill-extreme pill-min">Min</span>'
          : !isMarketLike && !isMalitur && ctx.maxUsd && item.key === ctx.maxUsd.key && ctx.validUsdAgencies.length > 1
            ? '<span class="pill-extreme pill-max">Max</span>'
            : "";

        const eurPill = !isMarketLike && !isMalitur && ctx.minEur && item.key === ctx.minEur.key && ctx.validEurAgencies.length > 1
          ? '<span class="pill-extreme pill-min">Min</span>'
          : !isMarketLike && !isMalitur && ctx.maxEur && item.key === ctx.maxEur.key && ctx.validEurAgencies.length > 1
            ? '<span class="pill-extreme pill-max">Max</span>'
            : "";

        const usdBottom = isMarketLike && item.usd_buy
          ? `<span class="muted mono">Alış: ${fmtRate(item.usd_buy)}</span>`
          : isKc
            ? '<span class="muted">Referans</span>'
            : usdDiff
              ? `<span class="${usdDiff.cls} mono">${usdDiff.text} (${usdDiff.pctText})</span>`
              : '<span class="muted">—</span>';

        const eurBottom = isMarketLike && item.eur_buy
          ? `<span class="muted mono">Alış: ${fmtRate(item.eur_buy)}</span>`
          : isKc
            ? '<span class="muted">Referans</span>'
            : eurDiff
              ? `<span class="${eurDiff.cls} mono">${eurDiff.text} (${eurDiff.pctText})</span>`
              : '<span class="muted">—</span>';

        const actionBtns = isMalitur
          ? `<button class="icon-btn" data-action="focus-malitur" title="Düzenle">✎</button>`
          : `<button class="icon-btn" data-action="refresh-one" data-key="${item.key}" title="Yenile" ${ctx.isHistory ? "disabled" : ""}>↻</button>
             <button class="icon-btn" data-action="manual" data-key="${item.key}" title="Manuel" ${ctx.isHistory ? "disabled" : ""}>✎</button>`;

        return `
          <article class="mrate-card ${cardCls}">
            <div class="mrate-head">
              <div class="mrate-firm">
                <div class="firm-avatar">${initials}</div>
                <div>
                  <div class="mrate-firm-title"><span class="firm-name-text">${escapeHtml(item.key === "tcmb" ? "Merkez Bankası" : item.name)}</span> ${badgeHtml}</div>
                  <div class="mrate-firm-note">${escapeHtml(item.note || "")}</div>
                </div>
              </div>
              <div class="row-actions">${actionBtns}</div>
            </div>
            <div class="mrate-cols">
              <div class="mrate-box">
                <div class="mrate-box-lbl"><span>USD ($)</span>${usdPill}</div>
                <div class="mrate-box-val mono">${fmtRate(item.usd)}</div>
                <div class="mrate-box-diff">${usdBottom}</div>
              </div>
              <div class="mrate-box">
                <div class="mrate-box-lbl"><span>EUR (€)</span>${eurPill}</div>
                <div class="mrate-box-val mono">${fmtRate(item.eur)}</div>
                <div class="mrate-box-diff">${eurBottom}</div>
              </div>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function setMobileTab(mtab) {
    document.body.setAttribute("data-mobile-tab", mtab);
    if (els.mobileBottomNav) {
      els.mobileBottomNav.querySelectorAll(".mnav-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.mtab === mtab);
      });
    }
    if (mtab === "hesapla") {
      activateLowerTab("calculator");
    } else if (mtab === "ortalama") {
      activateLowerTab("ortalama");
    } else if (mtab === "ayarlar") {
      activateLowerTab("settings");
    }
    window.scrollTo(0, 0);
  }

  function activateLowerTab(tabName) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-content").forEach((c) => {
      c.classList.toggle("active", c.id === `tab-${tabName}`);
    });
  }

  function renderRecommended() {
    const snap = activeSnapshot();
    if (!snap || !snap.rates) {
      els.recUsdVal.textContent = "—";
      els.recEurVal.textContent = "—";
      els.recSourceCount.textContent = "—";
      return;
    }
    const rates = snap.rates;
    const market = rates.find((r) => r.key === "kapalicarsi");
    const rec = computeLocalRecommended(rates);

    els.recSourceCount.textContent = `(${rec.usdCount} USD · ${rec.eurCount} EUR kaynağı)`;
    els.recUsdVal.textContent = rec.usd != null ? `${fmtRate(rec.usd)} ₺` : "—";
    els.recEurVal.textContent = rec.eur != null ? `${fmtRate(rec.eur)} ₺` : "—";
    els.recAgencyOnlyHint.textContent =
      rec.agUsd != null && rec.agEur != null
        ? `Sadece acenteler ort.: ${fmtRate(rec.agUsd)} $ · ${fmtRate(rec.agEur)} €`
        : "Sadece acenteler: —";

    const uDiff = fmtDiff(rec.usd, market ? market.usd : null);
    const eDiff = fmtDiff(rec.eur, market ? market.eur : null);
    els.recUsdDiff.textContent = uDiff ? `K.Çarşı: ${uDiff.text} (${uDiff.pctText})` : "K.Çarşı fark: —";
    els.recEurDiff.textContent = eDiff ? `K.Çarşı: ${eDiff.text} (${eDiff.pctText})` : "K.Çarşı fark: —";
  }

  function buildMaliturCurrencyCard(title, sym, currKey, ourVal, rates, rec) {
    if (ourVal == null) {
      return `
        <div class="malitur-card">
          <div class="malitur-card-head">
            <strong>${title}</strong>
            <span class="muted">Girilmedi</span>
          </div>
          <p class="muted">Bu para birimi için Malitur kuru girildiğinde detaylı rakip ve marj analizi görünür.</p>
        </div>
      `;
    }

    const kc = rates.find((r) => r.key === "kapalicarsi");
    const tcmb = rates.find((r) => r.key === "tcmb");
    const kcVal = kc ? kc[currKey] : null;
    const tcmbVal = tcmb ? tcmb[currKey] : null;
    const recVal = rec[currKey];
    const agAvg = currKey === "usd" ? rec.agUsd : rec.agEur;

    const agencies = rates
      .filter((r) => !MARKET_KEYS.has(r.key) && r.key !== "malitur" && r[currKey] != null)
      .sort((a, b) => a[currKey] - b[currKey]);

    const allVals = [...agencies.map((a) => a[currKey]), ourVal].sort((a, b) => a - b);
    const rank = allVals.indexOf(ourVal) + 1;
    const total = allVals.length;

    let verdictCls = "neutral";
    let verdictLbl = "Kayıtlı";
    let verdictDetail = "";
    if (kcVal != null && ourVal < kcVal) {
      verdictCls = "danger";
      verdictLbl = "⚠ Maliyet Altı Riski";
      verdictDetail = `K.Çarşı'nın ${fmtRate(kcVal - ourVal)} TL altında`;
    } else if (agAvg != null && ourVal <= agAvg + 0.15) {
      verdictCls = "optimal";
      verdictLbl = "✓ Rekabetçi & Kârlı";
      verdictDetail = "K.Çarşı üstü, piyasa ile uyumlu";
    } else if (agAvg != null) {
      verdictCls = "high";
      verdictLbl = "▲ Piyasa Ortalaması Üstü";
      verdictDetail = `Acente ort. +${fmtRate(ourVal - agAvg)} TL`;
    }

    const dKc = fmtDiff(ourVal, kcVal);
    const dTcmb = fmtDiff(ourVal, tcmbVal);
    const dRec = fmtDiff(ourVal, recVal);
    const dAg = fmtDiff(ourVal, agAvg);

    const metricHtml = (label, dObj, showPer1000 = false) => {
      if (!dObj) {
        return `<div class="m-metric"><span class="m-metric-lbl">${label}</span><span class="m-metric-val muted">—</span></div>`;
      }
      const per1k = showPer1000 ? ` · 1.000 ${sym}: ${fmtSignedMoney(dObj.diff * 1000)}` : "";
      return `
        <div class="m-metric">
          <span class="m-metric-lbl">${label}</span>
          <span class="m-metric-val mono ${dObj.cls}">${dObj.text} (${dObj.pctText})</span>
          <span class="m-metric-sub mono">${per1k ? per1k.slice(3) : `1.000 ${sym}: ${fmtSignedMoney(dObj.diff * 1000)}`}</span>
        </div>
      `;
    };

    const chipsHtml = agencies.length
      ? agencies
          .map((ag) => {
            const diff = ourVal - ag[currKey];
            const sign = diff > 0 ? "+" : "";
            const isCheaper = diff < -0.0001;
            const isPricier = diff > 0.0001;
            const chipCls = isCheaper ? "cheaper" : isPricier ? "pricier" : "";
            const valCls = isCheaper ? "diff-neg" : isPricier ? "diff-pos" : "diff-zero";
            const hint = isCheaper ? "ucuz" : isPricier ? "pahalı" : "eşit";
            return `
              <span class="comp-chip ${chipCls}" title="1.000 ${sym} farkı: ${fmtSignedMoney(diff * 1000)}">
                <strong>${escapeHtml(ag.name)}</strong>
                <span class="mono ${valCls}">${sign}${fmtRate(diff, 2)} (${hint})</span>
              </span>
            `;
          })
          .join("")
      : '<span class="muted">Rakip verisi yok.</span>';

    return `
      <div class="malitur-card">
        <div class="malitur-card-head">
          <div>
            <span class="muted">${title}</span>
            <div class="malitur-card-rate mono">${fmtRate(ourVal)} ₺</div>
          </div>
          <span class="malitur-rank-pill">${total} acente içinde <strong>${rank}. en uygun</strong></span>
        </div>

        <div class="malitur-verdict ${verdictCls}">
          <strong>${verdictLbl}</strong>
          <span class="mono">${verdictDetail}</span>
        </div>

        <div class="malitur-metrics">
          ${metricHtml("Kapalı Çarşı Marjı", dKc, true)}
          ${metricHtml("TCMB Farkı", dTcmb)}
          ${metricHtml("Önerilen Kur Farkı", dRec)}
          ${metricHtml("Acente Ort. Farkı", dAg)}
        </div>

        <div>
          <div class="m-metric-lbl" style="margin-bottom:6px;">Rakiplere Göre Malitur Konumu</div>
          <div class="comp-chips">${chipsHtml}</div>
        </div>
      </div>
    `;
  }

  function renderMaliturAnalysis(rates) {
    const u = state.settings.malitur_usd;
    const e = state.settings.malitur_eur;

    if (state.settings.malitur_updated_at && (u != null || e != null)) {
      els.maliturUpdatedHint.textContent = `Son güncelleme: ${state.settings.malitur_updated_at} · 👥 Ekip senkronizasyonu aktif (değişiklik herkese anında yansır)`;
    } else {
      els.maliturUpdatedHint.textContent = "Kendi USD / EUR kurunuzu girin; Kapalı Çarşı, TCMB, Garanti ve tüm rakiplerle kıyaslayın · 👥 Ekip senkronizasyonu aktif.";
    }

    if (u == null && e == null) {
      els.maliturAnalysisGrid.innerHTML = `
        <div class="malitur-empty">
          Analizi görmek için yukarıdan <strong>Malitur USD</strong> ve <strong>EUR</strong> kurunuzu girip <em>Kaydet &amp; Analiz Et</em> butonuna tıklayın (veya <em>✨ Önerileni Uygula</em> ile hızlıca deneyin).
        </div>
      `;
      return;
    }

    const rec = computeLocalRecommended(rates || []);
    els.maliturAnalysisGrid.innerHTML =
      buildMaliturCurrencyCard("Malitur USD ($) Analizi", "$", "usd", u != null ? Number(u) : null, rates || [], rec) +
      buildMaliturCurrencyCard("Malitur EUR (€) Analizi", "€", "eur", e != null ? Number(e) : null, rates || [], rec);
  }

  async function saveMaliturFromForm(usd, eur) {
    if (usd === null && eur === null) {
      toast("En az bir geçerli Malitur kuru girin.", "error");
      return;
    }
    try {
      const res = await api.call("save_malitur_rate", usd, eur);
      if (res && res.settings) {
        state.settings = { ...state.settings, ...res.settings };
        renderAll();
        toast("Malitur kuru kaydedildi ve analiz güncellendi.", "success");
      }
    } catch (err) {
      toast(`Kayıt hatası: ${err.message || err}`, "error");
    }
  }

  async function openRecommendedPopout() {
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.open_recommended_window === "function") {
      const res = await api.call("open_recommended_window");
      if (!res || !res.ok) {
        toast(`Pencere açılamadı: ${(res && res.error) || "bilinmeyen hata"}`, "error");
      }
    } else {
      window.open("recommended.html", "OnerilenKur", "width=460,height=540,resizable=yes");
    }
  }

  async function copyRecommendedRate() {
    const snap = activeSnapshot();
    if (!snap || !snap.rates) {
      toast("Kopyalanacak kur yok.", "error");
      return;
    }
    const rec = computeLocalRecommended(snap.rates);
    const text = `✨ Önerilen Kur (Ortalama - ${snap.fetched_at})\nUSD: ${fmtRate(rec.usd)} ₺\nEUR: ${fmtRate(rec.eur)} ₺`;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast("Önerilen kur panoya kopyalandı!", "success");
  }

  function renderCalculator() {
    const snap = activeSnapshot();
    if (!snap || !snap.rates) {
      els.calcResultsGrid.innerHTML = "";
      return;
    }
    const amount = parseFloat(els.calcAmount.value) || 0;
    const curr = state.calcCurrency;
    const market = snap.rates.find((r) => r.key === "kapalicarsi");
    const refRate = market ? market[curr] : null;
    const refTotal = refRate ? amount * refRate : null;

    const maliturRow = getMaliturRow();
    const combined = maliturRow ? [...snap.rates, maliturRow] : [...snap.rates];

    const valid = combined
      .filter((r) => r[curr] != null)
      .sort((a, b) => {
        if (a.key === "kapalicarsi") return -1;
        if (b.key === "kapalicarsi") return 1;
        if (a.key === "tcmb") return -1;
        if (b.key === "tcmb") return 1;
        if (a.key === "garanti") return -1;
        if (b.key === "garanti") return 1;
        if (a.key === "yapikredi") return -1;
        if (b.key === "yapikredi") return 1;
        return a[curr] - b[curr];
      });

    els.calcResultsGrid.innerHTML = valid
      .map((item) => {
        const isKc = item.key === "kapalicarsi";
        const isTcmb = item.key === "tcmb";
        const isGaranti = item.key === "garanti";
        const isYk = item.key === "yapikredi";
        const isMalitur = item.key === "malitur";
        const totalTl = amount * item[curr];
        let diffHtml = '<span class="muted">Referans maliyet</span>';
        if (!isKc && refTotal != null) {
          const diffTl = totalTl - refTotal;
          const sign = diffTl > 0 ? "+" : "";
          const cls = Math.abs(diffTl) < 0.01 ? "diff-zero" : diffTl > 0 ? "diff-pos" : "diff-neg";
          diffHtml = `<span class="${cls} mono">${sign}${fmtMoney(diffTl)} TL fark</span>`;
        }
        const extraCls = isKc ? "is-market" : isTcmb ? "is-tcmb" : isGaranti ? "is-garanti" : isYk ? "is-yapikredi" : isMalitur ? "is-malitur" : "";
        return `
          <div class="calc-card ${extraCls}">
            <div class="calc-card-top">
              <span>${escapeHtml(item.name)}${isMalitur ? " ★" : ""}</span>
              <span class="muted mono">${fmtRate(item[curr])}</span>
            </div>
            <div class="calc-card-tl mono">${fmtMoney(totalTl)} TL</div>
            <div class="calc-card-diff">${diffHtml}</div>
          </div>
        `;
      })
      .join("");
  }

  function renderHistory() {
    if (!state.history || state.history.length === 0) {
      els.historyList.innerHTML = '<p class="muted">Henüz geçmiş kayıt yok.</p>';
      return;
    }
    els.historyList.innerHTML = state.history
      .map((h) => {
        const kc = h.rates.find((r) => r.key === "kapalicarsi");
        const okCount = h.rates.filter((r) => r.status === "ok" || r.status === "manual").length;
        const summary = kc && kc.usd && kc.eur
          ? `Kapalı Çarşı: ${fmtRate(kc.usd)} $ / ${fmtRate(kc.eur)} € · ${okCount}/${h.rates.length} kaynak`
          : `${okCount}/${h.rates.length} kaynak`;
        return `
          <div class="history-row" data-snap-id="${h.snapshot_id}">
            <div>
              <strong class="mono">${escapeHtml(h.fetched_at)}</strong>
              <div class="history-summary mono">${summary}</div>
            </div>
            <span class="btn btn-sm btn-secondary">İncele</span>
          </div>
        `;
      })
      .join("");
  }

  async function refreshAllRates(isAuto = false) {
    if (state.isRefreshing) return;
    state.isRefreshing = true;
    state.viewingHistorySnapshot = null;
    els.btnRefreshAll.disabled = true;
    els.refreshAllIcon.classList.add("spin");
    els.statusDot.className = "status-dot loading";
    els.lastUpdated.textContent = "Canlı kurlar çekiliyor...";

    try {
      const res = await api.call("refresh_all");
      state.snapshot = res.snapshot;
      state.previous = res.previous || {};
      state.history = res.history || [];
      renderAll();
      toast(isAuto ? "Kurlar otomatik güncellendi." : "Tüm kurlar güncellendi.", "success");
    } catch (err) {
      toast(`Yenileme hatası: ${err.message || err}`, "error");
    } finally {
      state.isRefreshing = false;
      els.btnRefreshAll.disabled = false;
      els.refreshAllIcon.classList.remove("spin");
      els.statusDot.className = "status-dot live";
      startCountdown();
    }
  }

  async function refreshOneFirm(key, btnEl) {
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.classList.add("spin");
    }
    try {
      const res = await api.call("refresh_one", key);
      state.snapshot = res.snapshot;
      state.previous = res.previous || state.previous;
      state.history = res.history || state.history;
      renderAll();
      const updated = res.updated;
      if (updated && updated.status === "ok") {
        toast(`${updated.name} güncellendi.`, "success");
      } else {
        toast(`${updated ? updated.name : key}: ${updated ? updated.note : "Veri alınamadı"}`, "error");
      }
    } catch (err) {
      toast(`Tekil yenileme hatası: ${err.message || err}`, "error");
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.classList.remove("spin");
      }
    }
  }

  function openManualModal(key) {
    const snap = activeSnapshot();
    const item = snap && snap.rates ? snap.rates.find((r) => r.key === key) : null;
    if (!item) return;
    els.manualKey.value = key;
    els.manualModalTitle.textContent = `${item.name} — Manuel Kur`;
    els.manualUsd.value = item.usd != null ? String(item.usd).replace(".", ",") : "";
    els.manualEur.value = item.eur != null ? String(item.eur).replace(".", ",") : "";
    els.manualModal.classList.remove("hidden");
    els.manualUsd.focus();
  }

  function closeManualModal() {
    els.manualModal.classList.add("hidden");
  }

  function showPinLock() {
    if (els.pinLockModal) {
      els.pinLockModal.classList.remove("hidden");
      els.pinUnlockInput.focus();
    }
  }

  function hidePinLock() {
    if (els.pinLockModal) {
      els.pinLockModal.classList.add("hidden");
    }
  }

  async function copyPlainText(text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast(okMsg, "success");
  }

  function renderRemoteStatus(st) {
    if (!st) return;
    els.remoteLanUrl.value = st.lan_url || "—";

    const active = Boolean(st.tunnel_active && st.tunnel_url);
    els.remoteTunnelBadge.textContent = active ? "Aktif" : "Kapalı";
    els.remoteTunnelBadge.className = active ? "badge badge-ok" : "badge badge-neutral";
    els.remoteTunnelSub.textContent = active
      ? `Aktif bağlantı (${st.tunnel_provider || "HTTPS Tünel"}). Bilgisayar açık kaldığı sürece 4G/5G ile her yerden erişilebilir.`
      : st.tunnel_error || "Tek tıkla güvenli HTTPS adres oluşturun ve iPhone kamerasıyla QR kodu okutun.";

    els.remoteTunnelUrlRow.classList.toggle("hidden", !active);
    els.remoteQrWrap.classList.toggle("hidden", !active);
    els.btnStopTunnel.classList.toggle("hidden", !active);
    els.btnStartTunnel.textContent = active ? "🔄 Bağlantıyı Yenile" : "🚀 Dışarıdan Erişimi Başlat";

    if (active) {
      els.remoteTunnelUrl.value = st.tunnel_url;
      els.remoteQrImg.src = `https://api.qrserver.com/v1/create-qr-code/?size=220x220&margin=8&data=${encodeURIComponent(st.tunnel_url)}`;
    }

    els.remotePinBadge.textContent = st.has_pin ? "PIN Korumalı" : "Şifresiz";
    els.remotePinBadge.className = st.has_pin ? "badge badge-ok" : "badge badge-neutral";
  }

  async function openRemoteModal() {
    els.remoteModal.classList.remove("hidden");
    try {
      const st = await api.call("get_remote_status");
      renderRemoteStatus(st);
    } catch (err) {
      toast(`Uzaktan erişim bilgisi alınamadı: ${err.message || err}`, "error");
    }
  }

  function closeRemoteModal() {
    els.remoteModal.classList.add("hidden");
  }

  async function copyWhatsappSummary() {
    const snap = activeSnapshot();
    if (!snap || !snap.rates) {
      toast("Kopyalanacak kur verisi yok.", "error");
      return;
    }
    const lines = [`📊 Güncel Kurlar (${snap.fetched_at})`];
    for (const r of snap.rates) {
      const u = r.usd != null ? fmtRate(r.usd) : "—";
      const e = r.eur != null ? fmtRate(r.eur) : "—";
      lines.push(`${r.name}: ${u} $ - ${e} €`);
    }
    const mRow = getMaliturRow();
    if (mRow) {
      lines.push(`🏢 Malitur (Bizim Kur): ${fmtRate(mRow.usd)} $ - ${fmtRate(mRow.eur)} €`);
    }
    const rec = computeLocalRecommended(snap.rates);
    if (rec.usd != null && rec.eur != null) {
      lines.push(`✨ Önerilen Kur (Ort.): ${fmtRate(rec.usd)} $ - ${fmtRate(rec.eur)} €`);
    }
    const text = lines.join("\n");
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast("Kur listesi panoya kopyalandı!", "success");
  }

  async function exportCsv() {
    try {
      const res = await api.call("export_csv");
      if (res && res.ok) {
        toast(`CSV kaydedildi: ${res.filename}`, "success");
      } else {
        toast(res.error || "CSV dışa aktarılamadı.", "error");
      }
    } catch (err) {
      toast(`CSV hatası: ${err.message || err}`, "error");
    }
  }

  function bindEvents() {
    els.btnRefreshAll.addEventListener("click", () => refreshAllRates(false));
    els.btnOpenRecommended.addEventListener("click", openRecommendedPopout);
    if (els.btnRemoteAccess) els.btnRemoteAccess.addEventListener("click", openRemoteModal);
    els.btnRecPopout.addEventListener("click", openRecommendedPopout);
    els.btnRecCopy.addEventListener("click", copyRecommendedRate);
    els.btnCopyWhatsapp.addEventListener("click", copyWhatsappSummary);
    els.btnExportCsv.addEventListener("click", exportCsv);

    // Remote / iPhone Modal events
    els.btnCloseRemoteModal.addEventListener("click", closeRemoteModal);
    els.remoteModal.addEventListener("click", (e) => {
      if (e.target === els.remoteModal) closeRemoteModal();
    });
    els.btnCopyLanUrl.addEventListener("click", () => {
      if (els.remoteLanUrl.value && els.remoteLanUrl.value !== "—") {
        copyPlainText(els.remoteLanUrl.value, "Wi-Fi adresi kopyalandı!");
      }
    });
    if (els.btnToggleLanQr) {
      els.btnToggleLanQr.addEventListener("click", () => {
        const u = els.remoteLanUrl.value;
        if (!u || u === "—") return;
        const hidden = els.remoteLanQrWrap.classList.contains("hidden");
        if (hidden) {
          els.remoteLanQrImg.src = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&margin=8&data=${encodeURIComponent(u)}`;
          els.remoteLanQrWrap.classList.remove("hidden");
        } else {
          els.remoteLanQrWrap.classList.add("hidden");
        }
      });
    }
    els.btnCopyTunnelUrl.addEventListener("click", () => {
      if (els.remoteTunnelUrl.value) {
        copyPlainText(els.remoteTunnelUrl.value, "Dışarıdan erişim HTTPS linki kopyalandı!");
      }
    });
    els.btnStartTunnel.addEventListener("click", async () => {
      els.btnStartTunnel.disabled = true;
      els.btnStartTunnel.textContent = "Tünel açılıyor (5-10 sn)...";
      try {
        const res = await api.call("start_remote_tunnel");
        renderRemoteStatus(res);
        if (res && res.ok) {
          toast("Dışarıdan erişim HTTPS tüneli açıldı!", "success");
        } else {
          toast((res && res.error) || "Tünel başlatılamadı.", "error");
        }
      } catch (err) {
        toast(`Tünel hatası: ${err.message || err}`, "error");
      } finally {
        els.btnStartTunnel.disabled = false;
      }
    });
    els.btnStopTunnel.addEventListener("click", async () => {
      const res = await api.call("stop_remote_tunnel");
      renderRemoteStatus(res);
      toast("Dışarıdan erişim tüneli kapatıldı.", "info");
    });
    els.btnSaveRemotePin.addEventListener("click", async () => {
      const pin = els.remotePinInput.value.trim();
      const res = await api.call("set_remote_pin", pin);
      renderRemoteStatus(res);
      els.remotePinInput.value = "";
      toast(pin ? "Uzaktan erişim PIN şifresi kaydedildi." : "PIN şifresi kaldırıldı.", "success");
    });

    // PIN unlock form for remote mobile browsers
    els.pinUnlockForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const entered = els.pinUnlockInput.value.trim();
      localStorage.setItem("kur_saptama_pin", entered);
      try {
        const check = await api.call("check_auth");
        if (check && check.authorized) {
          hidePinLock();
          els.pinUnlockInput.value = "";
          await loadInitialAndRefresh();
        } else {
          toast("Hatalı PIN şifresi.", "error");
        }
      } catch {
        toast("Giriş doğrulanamadı.", "error");
      }
    });

    els.chkIncludeMarketAvg.addEventListener("change", async () => {
      state.settings.include_market_in_avg = els.chkIncludeMarketAvg.checked;
      renderRecommended();
      const snap = activeSnapshot();
      renderMaliturAnalysis(snap ? snap.rates : []);
      try {
        await api.call("save_settings", { include_market_in_avg: state.settings.include_market_in_avg });
      } catch {}
    });

    // Malitur form
    els.maliturForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const usd = parseInputRate(els.maliturUsdInput.value);
      const eur = parseInputRate(els.maliturEurInput.value);
      await saveMaliturFromForm(usd, eur);
    });

    els.btnApplyRecommendedToMalitur.addEventListener("click", async () => {
      const snap = activeSnapshot();
      if (!snap || !snap.rates) {
        toast("Önce kurların yüklenmesini bekleyin.", "error");
        return;
      }
      const rec = computeLocalRecommended(snap.rates);
      if (rec.usd == null && rec.eur == null) {
        toast("Önerilen kur henüz hesaplanamadı.", "error");
        return;
      }
      const u = rec.usd != null ? Number(rec.usd.toFixed(4)) : null;
      const e = rec.eur != null ? Number(rec.eur.toFixed(4)) : null;
      els.maliturUsdInput.value = u != null ? fmtRate(u) : "";
      els.maliturEurInput.value = e != null ? fmtRate(e) : "";
      await saveMaliturFromForm(u, e);
    });

    els.btnThemeToggle.addEventListener("click", async () => {
      const next = state.settings.theme === "dark" ? "light" : "dark";
      state.settings.theme = next;
      applyTheme(next);
      try {
        await api.call("save_settings", { theme: next });
      } catch {}
    });

    els.btnBackToLive.addEventListener("click", () => {
      state.viewingHistorySnapshot = null;
      renderAll();
    });

    // Sortable headers
    document.querySelectorAll(".rate-table th.sortable").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (state.sortBy === key) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortBy = key;
          state.sortDir = "asc";
        }
        renderAll();
      });
    });

    // Row actions delegation
    els.tbody.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-action]");
      if (!btn) return;
      const action = btn.dataset.action;
      if (action === "refresh-one") {
        refreshOneFirm(btn.dataset.key, btn);
      } else if (action === "manual") {
        openManualModal(btn.dataset.key);
      } else if (action === "open-url") {
        api.call("open_url", btn.dataset.url);
      } else if (action === "focus-malitur") {
        els.maliturUsdInput.scrollIntoView({ behavior: "smooth", block: "center" });
        els.maliturUsdInput.focus();
      }
    });

    // Mobile card actions delegation
    if (els.mobileRateCards) {
      els.mobileRateCards.addEventListener("click", (e) => {
        const btn = e.target.closest("button[data-action]");
        if (!btn) return;
        const action = btn.dataset.action;
        if (action === "refresh-one") {
          refreshOneFirm(btn.dataset.key, btn);
        } else if (action === "manual") {
          openManualModal(btn.dataset.key);
        } else if (action === "focus-malitur") {
          setMobileTab("malitur");
          setTimeout(() => els.maliturUsdInput.focus(), 150);
        }
      });
    }

    // Mobile sort pills
    if (els.mobileSortBar) {
      els.mobileSortBar.addEventListener("click", (e) => {
        const pill = e.target.closest(".msort-pill");
        if (!pill) return;
        els.mobileSortBar.querySelectorAll(".msort-pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        state.sortBy = pill.dataset.sort;
        state.sortDir = "asc";
        renderAll();
      });
    }

    // Re-render cleanly if window crosses desktop/mobile breakpoint
    let lastNarrow = window.innerWidth <= 768;
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        const nowNarrow = window.innerWidth <= 768;
        if (nowNarrow !== lastNarrow) {
          lastNarrow = nowNarrow;
          renderAll();
        }
      }, 150);
    });

    // Mobile bottom navigation
    if (els.mobileBottomNav) {
      els.mobileBottomNav.addEventListener("click", (e) => {
        const btn = e.target.closest(".mnav-btn");
        if (!btn) return;
        setMobileTab(btn.dataset.mtab);
      });
    }

    // Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        activateLowerTab(btn.dataset.tab);
      });
    });

    // Calculator
    els.calcAmount.addEventListener("input", renderCalculator);
    document.querySelectorAll(".toggle-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".toggle-opt").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.calcCurrency = btn.dataset.curr;
        renderCalculator();
      });
    });
    document.querySelectorAll(".quick-amounts .chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.calcAmount.value = btn.dataset.amt;
        renderCalculator();
      });
    });

    // History row click
    els.historyList.addEventListener("click", (e) => {
      const row = e.target.closest(".history-row");
      if (!row) return;
      const id = Number(row.dataset.snapId);
      const found = state.history.find((h) => h.snapshot_id === id);
      if (found) {
        state.viewingHistorySnapshot = found;
        renderAll();
        if (window.innerWidth <= 768) {
          setMobileTab("kurlar");
        }
      }
    });

    // Settings
    els.settingAutoRefresh.addEventListener("change", async () => {
      const val = Number(els.settingAutoRefresh.value);
      state.settings.auto_refresh_minutes = val;
      await api.call("save_settings", { auto_refresh_minutes: val });
      startCountdown();
      toast("Otomatik yenileme aralığı kaydedildi.", "success");
    });

    els.settingKcSource.addEventListener("change", async () => {
      const val = els.settingKcSource.value;
      state.settings.kapalicarsi_source = val;
      await api.call("save_settings", { kapalicarsi_source: val });
      toast("Kapalı Çarşı kaynağı güncellendi, kur yenileniyor...", "info");
      refreshOneFirm("kapalicarsi", null);
    });

    els.settingTcmbType.addEventListener("change", async () => {
      const val = els.settingTcmbType.value;
      state.settings.tcmb_rate_type = val;
      await api.call("save_settings", { tcmb_rate_type: val });
      toast("TCMB kur türü güncellendi, yenileniyor...", "info");
      refreshOneFirm("tcmb", null);
    });

    els.settingDecimals.addEventListener("change", async () => {
      const val = Number(els.settingDecimals.value);
      state.settings.decimal_places = val;
      await api.call("save_settings", { decimal_places: val });
      renderAll();
    });

    els.btnClearHistory.addEventListener("click", async () => {
      await api.call("clear_history");
      state.history = [];
      state.snapshot = null;
      state.viewingHistorySnapshot = null;
      renderAll();
      toast("Geçmiş kayıtlar temizlendi.", "info");
    });

    // Manual modal
    els.btnCloseModal.addEventListener("click", closeManualModal);
    els.btnCancelModal.addEventListener("click", closeManualModal);
    els.manualModal.addEventListener("click", (e) => {
      if (e.target === els.manualModal) closeManualModal();
    });
    els.manualRateForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const key = els.manualKey.value;
      const usd = parseInputRate(els.manualUsd.value);
      const eur = parseInputRate(els.manualEur.value);
      if (usd === null && eur === null) {
        toast("En az bir geçerli kur değeri girin.", "error");
        return;
      }
      const res = await api.call("set_manual_rate", key, usd, eur);
      if (res && res.snapshot) {
        state.snapshot = res.snapshot;
        state.history = res.history || state.history;
        closeManualModal();
        renderAll();
        toast("Manuel kur kaydedildi.", "success");
      }
    });
  }

  let liveSyncTimer = null;
  let liveSyncInFlight = false;

  async function pollLiveTeamSync() {
    if (liveSyncInFlight || document.hidden || state.isRefreshing) return;
    liveSyncInFlight = true;
    try {
      const curSnapId = state.snapshot ? state.snapshot.snapshot_id : null;
      const sync = await api.call("get_live_sync", curSnapId);
      if (!sync || typeof sync !== "object") return;

      const prevU = state.settings.malitur_usd;
      const prevE = state.settings.malitur_eur;
      const prevTs = state.settings.malitur_updated_at || "";

      const newU = sync.malitur_usd != null ? Number(sync.malitur_usd) : null;
      const newE = sync.malitur_eur != null ? Number(sync.malitur_eur) : null;
      const newTs = sync.malitur_updated_at || "";

      const maliturChanged =
        (newU !== prevU || newE !== prevE || (newTs && newTs !== prevTs)) &&
        (newU != null || newE != null);

      const snapshotChanged = Boolean(
        sync.snapshot &&
        sync.snapshot.rates &&
        !state.viewingHistorySnapshot &&
        (!state.snapshot || sync.snapshot.snapshot_id !== state.snapshot.snapshot_id)
      );

      if (maliturChanged) {
        state.settings.malitur_usd = newU;
        state.settings.malitur_eur = newE;
        state.settings.malitur_updated_at = newTs || state.settings.malitur_updated_at;

        if (document.activeElement !== els.maliturUsdInput && newU != null) {
          els.maliturUsdInput.value = fmtRate(newU);
        }
        if (document.activeElement !== els.maliturEurInput && newE != null) {
          els.maliturEurInput.value = fmtRate(newE);
        }
      }

      if (snapshotChanged) {
        state.snapshot = sync.snapshot;
        if (sync.previous) state.previous = sync.previous;
      }

      if (maliturChanged || snapshotChanged) {
        renderAll();
        if (maliturChanged) {
          const parts = [];
          if (newU != null) parts.push(`${fmtRate(newU)} $`);
          if (newE != null) parts.push(`${fmtRate(newE)} €`);
          toast(`🔄 Malitur kuru güncellendi: ${parts.join(" · ")}`, "info");
        }
      }
    } catch (_) {
      // Silent retry on next interval
    } finally {
      liveSyncInFlight = false;
    }
  }

  function startLiveTeamSync() {
    if (liveSyncTimer) clearInterval(liveSyncTimer);
    liveSyncTimer = setInterval(pollLiveTeamSync, 5000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) pollLiveTeamSync();
    });
    window.addEventListener("focus", () => {
      pollLiveTeamSync();
    });
  }

  async function loadInitialAndRefresh(preloaded) {
    const initial = preloaded || (await api.call("get_initial_state"));
    state.settings = { ...state.settings, ...(initial.settings || {}) };
    state.snapshot = initial.snapshot;
    state.previous = initial.previous || {};
    state.history = initial.history || [];

    applyTheme(state.settings.theme || "dark");
    els.settingAutoRefresh.value = String(state.settings.auto_refresh_minutes ?? 15);
    els.settingKcSource.value = String(state.settings.kapalicarsi_source || "altinkaynak");
    els.settingTcmbType.value = String(state.settings.tcmb_rate_type || "forex");
    els.settingDecimals.value = String(state.settings.decimal_places ?? 4);
    els.chkIncludeMarketAvg.checked = Boolean(state.settings.include_market_in_avg ?? true);
    els.settingDataDir.textContent = initial.data_dir || "—";

    if (state.settings.malitur_usd != null) {
      els.maliturUsdInput.value = fmtRate(state.settings.malitur_usd);
    }
    if (state.settings.malitur_eur != null) {
      els.maliturEurInput.value = fmtRate(state.settings.malitur_eur);
    }

    renderAll();
    startCountdown();
    startLiveTeamSync();

    // Instant startup: only auto-fetch on open if snapshot is missing or older than 3 minutes
    let needsRefresh = true;
    if (state.snapshot && state.snapshot.fetched_at) {
      const parsed = new Date(state.snapshot.fetched_at.replace(" ", "T"));
      if (!Number.isNaN(parsed.getTime()) && Date.now() - parsed.getTime() < 180000) {
        needsRefresh = false;
      }
    }
    if (needsRefresh) {
      refreshAllRates(true);
    }
  }

  async function init() {
    document.body.setAttribute("data-mobile-tab", "kurlar");
    const isMobileParam = new URLSearchParams(window.location.search).get("mobile") === "1";
    if (!isDesktopWebview() || isMobileParam) {
      document.body.classList.add("is-mobile-web");
    }
    bindEvents();
    try {
      // If server pre-embedded initial state (single-request mobile bundle), render instantly!
      if (!isDesktopWebview() && window.__INITIAL_STATE__) {
        const pre = window.__INITIAL_STATE__;
        window.__INITIAL_STATE__ = null;
        await loadInitialAndRefresh(pre);
        return;
      }
      if (!isDesktopWebview()) {
        const auth = await api.call("check_auth");
        if (auth && auth.required && !auth.authorized) {
          showPinLock();
          return;
        }
      }
      await loadInitialAndRefresh();
    } catch (err) {
      if (!String(err && err.message).includes("PIN")) {
        toast(`Başlatma hatası: ${err.message || err}`, "error");
      }
    }
  }

  if (window.pywebview) {
    init();
  } else {
    window.addEventListener("pywebviewready", init, { once: true });
    setTimeout(() => {
      if (!window.pywebview) init();
    }, 350);
  }
})();
