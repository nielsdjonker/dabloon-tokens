(() => {
  "use strict";

  const DEFAULT_SETTINGS = Object.freeze({
    enabled: true,
    allSites: false,
    chaosMode: false
  });

  const els = {
    enabled: document.getElementById("enabled"),
    allSites: document.getElementById("allSites"),
    chaosMode: document.getElementById("chaosMode"),
    status: document.getElementById("status"),
    statusText: document.getElementById("status-text"),
    statusDetail: document.getElementById("status-detail"),
    error: document.getElementById("error")
  };

  let settings = { ...DEFAULT_SETTINGS };
  let page = { available: false, isAiSite: false, host: "" };
  let loaded = false;

  function setStatus(tone, text, detail) {
    els.status.dataset.tone = tone;
    els.statusText.textContent = text;
    els.statusDetail.textContent = detail || "";
  }

  function showError(message) {
    if (!message) {
      els.error.hidden = true;
      els.error.textContent = "";
      return;
    }
    els.error.hidden = false;
    els.error.textContent = message;
  }

  function syncControls() {
    els.enabled.checked = settings.enabled;
    els.allSites.checked = settings.allSites;
    els.chaosMode.checked = settings.chaosMode;
  }

  function renderStatus() {
    if (!loaded) {
      setStatus("checking", "Checking this page…", "");
      return;
    }

    if (!page.available) {
      setStatus(
        "unavailable",
        "Not available on this page",
        "Firefox blocks add-ons on browser and add-on pages. Open a regular website tab to see Dabloons."
      );
      return;
    }

    const host = page.host || "this page";

    if (!settings.enabled) {
      setStatus(
        "paused",
        "Paused everywhere",
        "Replacement is switched off. Your original words are back."
      );
      return;
    }

    if (!page.isAiSite && !settings.allSites) {
      setStatus(
        "idle",
        "Not an AI site",
        `${host} isn’t on the AI list. Turn on “All websites” to replace here too.`
      );
      return;
    }

    if (settings.chaosMode) {
      const where = page.isAiSite ? "AI site" : "all-sites mode";
      setStatus(
        "active",
        "Active — every word is Dabloon",
        `${host} · ${where} · chaos mode`
      );
      return;
    }

    if (page.isAiSite) {
      setStatus("active", "Active on this AI site", `${host} · token → Dabloon`);
    } else {
      setStatus("active", "Active on this site", `${host} · all-sites mode`);
    }
  }

  async function detectPage() {
    try {
      const tabs = await browser.tabs.query({ active: true, currentWindow: true });
      const tab = tabs && tabs[0];
      if (!tab || typeof tab.id !== "number") return;

      const response = await browser.tabs.sendMessage(tab.id, { type: "dabloon:status" });
      if (response && response.ok) {
        page = {
          available: true,
          isAiSite: response.isAiSite === true,
          host: response.host || ""
        };
      }
    } catch (error) {
      // No content script here (browser page, add-ons store, PDF viewer, etc.).
      page = { available: false, isAiSite: false, host: "" };
    }
  }

  async function init() {
    renderStatus();

    let stored = { ...DEFAULT_SETTINGS };
    let readFailed = false;

    const [, storedResult] = await Promise.all([
      detectPage(),
      browser.storage.local.get(DEFAULT_SETTINGS).catch(() => {
        readFailed = true;
        return { ...DEFAULT_SETTINGS };
      })
    ]);

    if (storedResult && typeof storedResult === "object" && !readFailed) {
      stored = { ...DEFAULT_SETTINGS, ...storedResult };
    }

    settings = {
      enabled: stored.enabled !== false,
      allSites: stored.allSites === true,
      chaosMode: stored.chaosMode === true
    };
    loaded = true;

    syncControls();
    renderStatus();
    if (readFailed) showError("Couldn’t read saved settings, so defaults are shown.");
  }

  async function updateSetting(key, value) {
    const previous = settings[key];
    settings[key] = value;
    syncControls();
    renderStatus();
    showError("");

    try {
      await browser.storage.local.set({ [key]: value });
    } catch (error) {
      settings[key] = previous;
      syncControls();
      renderStatus();
      showError("Couldn’t save that setting. Please try again.");
    }
  }

  els.enabled.addEventListener("change", () => {
    updateSetting("enabled", els.enabled.checked);
  });

  els.allSites.addEventListener("change", () => {
    updateSetting("allSites", els.allSites.checked);
  });

  els.chaosMode.addEventListener("change", () => {
    updateSetting("chaosMode", els.chaosMode.checked);
  });

  browser.storage.onChanged.addListener((changes, areaName) => {
    if (areaName !== "local") return;

    let changed = false;
    if (changes.enabled) {
      settings.enabled = changes.enabled.newValue !== false;
      changed = true;
    }
    if (changes.allSites) {
      settings.allSites = changes.allSites.newValue === true;
      changed = true;
    }
    if (changes.chaosMode) {
      settings.chaosMode = changes.chaosMode.newValue === true;
      changed = true;
    }

    if (changed) {
      syncControls();
      renderStatus();
    }
  });

  init();
})();
