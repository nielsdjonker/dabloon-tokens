(() => {
  "use strict";

  const sites = globalThis.DabloonSites;
  if (!sites) return;

  const DEFAULT_SETTINGS = Object.freeze({
    enabled: true,
    allSites: false,
    chaosMode: false
  });

  // Whole words only: "token", "tokens", "Token", "TOKEN", "token's", "tokens'".
  // Unicode-aware boundaries leave "tokenizer", "tokenization", "tokené",
  // "token数" and "max_tokens" alone.
  const TOKEN_PATTERN = /(?<![\p{L}\p{N}\p{M}_])tokens?(?![\p{L}\p{N}\p{M}_])/giu;

  // Chaos mode: any run of letters (plus internal digits/apostrophes/hyphens).
  const WORD_PATTERN = /\p{L}[\p{L}\p{M}\p{N}]*(?:['’\-]\p{L}[\p{L}\p{M}\p{N}]*)*/gu;
  const HAS_LETTER_PATTERN = /\p{L}/u;

  // Text inside these is never touched: code/scripts/styles, form fields, and
  // anything currently editable or explicitly opted out.
  const SKIP_SELECTOR = [
    "script",
    "style",
    "noscript",
    "template",
    "textarea",
    "[contenteditable]:not([contenteditable='false'])",
    "[data-dabloon-ignore]"
  ].join(",");

  const OBSERVER_OPTIONS = Object.freeze({
    childList: true,
    characterData: true,
    subtree: true
  });

  const pageIsAiSite = sites.isAiSite(location.hostname);

  let settings = { ...DEFAULT_SETTINGS };
  let active = false;
  let observer = null;
  let flushTimer = null;
  let records = new Map();
  let pruneThreshold = 5000;

  const pendingChars = new Set();
  const pendingRoots = new Set();

  function isAllCaps(word) {
    return word === word.toUpperCase() && word !== word.toLowerCase();
  }

  function toDabloon(match) {
    const plural = match.endsWith("s") || match.endsWith("S");
    if (isAllCaps(match)) return plural ? "DABLOONS" : "DABLOON";
    return plural ? "Dabloons" : "Dabloon";
  }

  function toChaosDabloon(match) {
    return isAllCaps(match) ? "DABLOON" : "Dabloon";
  }

  function transform(text) {
    if (!text) return text;
    if (settings.chaosMode) {
      if (!HAS_LETTER_PATTERN.test(text)) return text;
      return text.replace(WORD_PATTERN, toChaosDabloon);
    }
    return text.replace(TOKEN_PATTERN, toDabloon);
  }

  function isSkipped(node) {
    if (document.designMode === "on") return true;
    const parent = node.parentElement;
    if (!parent) return true;
    return parent.closest(SKIP_SELECTOR) !== null;
  }

  function remember(node, original, replaced) {
    records.set(node, { original, replaced });
    if (records.size >= pruneThreshold) {
      for (const key of records.keys()) {
        if (!key.isConnected) records.delete(key);
      }
      pruneThreshold = records.size + 5000;
    }
  }

  function processTextNode(node, fromMutation) {
    if (!node.isConnected) {
      if (fromMutation) records.delete(node);
      return;
    }

    const current = node.nodeValue;
    if (current === null) return;
    if (isSkipped(node)) return;

    const next = transform(current);
    if (next === current) {
      // The page wrote new text that needs no replacement, so this node is no
      // longer ours and must not be reverted if the add-on is switched off.
      if (fromMutation) records.delete(node);
      return;
    }

    node.nodeValue = next;
    remember(node, current, next);
  }

  function scanSubtree(root) {
    if (!root || !root.isConnected) return;

    const type = root.nodeType;
    if (type === Node.TEXT_NODE) {
      processTextNode(root, false);
      return;
    }
    if (
      type !== Node.ELEMENT_NODE &&
      type !== Node.DOCUMENT_FRAGMENT_NODE &&
      type !== Node.DOCUMENT_NODE
    ) {
      return;
    }

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return isSkipped(node) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      }
    });

    let node = walker.nextNode();
    while (node) {
      processTextNode(node, false);
      node = walker.nextNode();
    }
  }

  function onMutations(mutations) {
    if (!active) return;

    for (const mutation of mutations) {
      if (mutation.type === "characterData") {
        pendingChars.add(mutation.target);
        continue;
      }
      if (mutation.type !== "childList") continue;

      for (const node of mutation.addedNodes) {
        if (node.nodeType === Node.TEXT_NODE) {
          pendingChars.add(node);
        } else if (
          node.nodeType === Node.ELEMENT_NODE ||
          node.nodeType === Node.DOCUMENT_FRAGMENT_NODE
        ) {
          pendingRoots.add(node);
        }
      }
    }

    if (flushTimer === null && (pendingChars.size > 0 || pendingRoots.size > 0)) {
      flushTimer = setTimeout(flushPending, 0);
    }
  }

  function flushPending() {
    flushTimer = null;
    if (!active) {
      pendingChars.clear();
      pendingRoots.clear();
      return;
    }

    if (observer) observer.disconnect();

    const chars = Array.from(pendingChars);
    const roots = Array.from(pendingRoots);
    pendingChars.clear();
    pendingRoots.clear();

    try {
      // Character updates first, then newly added subtrees, so a node that is
      // both changed and added is not processed twice as a "page" mutation.
      for (const node of chars) processTextNode(node, true);
      for (const root of roots) scanSubtree(root);
    } finally {
      if (active && observer) observer.observe(document, OBSERVER_OPTIONS);
    }
  }

  function start() {
    if (active) return;
    active = true;
    records = new Map();
    pruneThreshold = 5000;

    scanSubtree(document.documentElement || document);

    observer = new MutationObserver(onMutations);
    observer.observe(document, OBSERVER_OPTIONS);
  }

  function stop() {
    if (!active) return;

    active = false;
    if (flushTimer !== null) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
    pendingChars.clear();
    pendingRoots.clear();

    if (observer) {
      observer.disconnect();
      observer = null;
    }

    // Put every text node we changed back, as long as the page has not
    // overwritten it in the meantime.
    for (const [node, record] of records) {
      if (node.isConnected && node.nodeValue === record.replaced) {
        node.nodeValue = record.original;
      }
    }
    records = new Map();
    pruneThreshold = 5000;
  }

  function shouldRun() {
    return settings.enabled && (pageIsAiSite || settings.allSites);
  }

  function reconcile(restartIfActive) {
    if (shouldRun()) {
      if (active && restartIfActive) stop();
      if (!active) start();
    } else if (active) {
      stop();
    }
  }

  browser.storage.onChanged.addListener((changes, areaName) => {
    if (areaName !== "local") return;

    let changed = false;
    let modeChanged = false;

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
      modeChanged = true;
    }

    if (changed) reconcile(modeChanged);
  });

  browser.runtime.onMessage.addListener((message) => {
    if (!message || message.type !== "dabloon:status") return undefined;
    return Promise.resolve({
      ok: true,
      isAiSite: pageIsAiSite,
      active,
      host: location.hostname,
      settings: { ...settings }
    });
  });

  async function init() {
    try {
      const stored = await browser.storage.local.get(DEFAULT_SETTINGS);
      settings = { ...DEFAULT_SETTINGS, ...stored };
    } catch (error) {
      console.warn("[Dabloon Tokens] Could not read settings; using defaults.", error);
    }
    reconcile(false);
  }

  init();
})();
