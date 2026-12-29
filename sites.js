/*
 * Shared between the content script and the popup.
 * Decides whether a hostname belongs to the built-in AI-site list.
 */
(function (global) {
  "use strict";

  // A hostname matches a domain if it is the domain itself or any subdomain of it.
  const AI_DOMAINS = Object.freeze([
    // Assistants & chat
    "chatgpt.com",
    "chat.com",
    "openai.com",
    "claude.ai",
    "anthropic.com",
    "gemini.google.com",
    "aistudio.google.com",
    "ai.google.dev",
    "makersuite.google.com",
    "notebooklm.google.com",
    "copilot.microsoft.com",
    "copilot.cloud.microsoft",
    "perplexity.ai",
    "grok.com",
    "x.ai",
    "deepseek.com",
    "mistral.ai",
    "poe.com",
    "character.ai",
    "meta.ai",
    "pi.ai",
    "you.com",
    "phind.com",
    "manus.im",
    "sider.ai",
    "monica.im",
    "blackbox.ai",

    // Chinese & international AI chat services
    "kimi.com",
    "kimi.moonshot.cn",
    "moonshot.cn",
    "qwen.ai",
    "qwenlm.ai",
    "tongyi.aliyun.com",
    "chatglm.cn",
    "z.ai",
    "doubao.com",
    "ernie.baidu.com",
    "yiyan.baidu.com",
    "minimax.io",
    "minimax.chat",
    "hailuoai.com",

    // Model hubs, APIs & developer platforms
    "huggingface.co",
    "hf.co",
    "openrouter.ai",
    "together.ai",
    "together.xyz",
    "fireworks.ai",
    "groq.com",
    "replicate.com",
    "cohere.com",
    "cohere.ai",
    "stability.ai",
    "cerebras.ai",
    "sambanova.ai",
    "build.nvidia.com",
    "ollama.com",
    "openwebui.com",
    "lmstudio.ai",
    "jan.ai",
    "chatboxai.app",
    "midjourney.com",
    "suno.com",
    "suno.ai",
    "udio.com",
    "runwayml.com",
    "elevenlabs.io",
    "leonardo.ai",
    "ideogram.ai",
    "civitai.com",

    // AI coding & app builders
    "cursor.com",
    "cursor.sh",
    "windsurf.com",
    "codeium.com",
    "v0.dev",
    "v0.app",
    "lovable.dev",
    "bolt.new",
    "replit.com"
  ]);

  // Local AI UIs (Open WebUI, Ollama, LM Studio, text-generation-webui, ...)
  // usually run on loopback. These count as AI sites by default.
  const LOCAL_AI_HOSTS = Object.freeze(["localhost", "127.0.0.1", "::1", "0.0.0.0"]);

  const LOCAL_AI_SET = new Set(LOCAL_AI_HOSTS);

  function normalizeHostname(hostname) {
    return String(hostname || "")
      .trim()
      .toLowerCase()
      .replace(/\.+$/, "")
      .replace(/^\[|\]$/g, "");
  }

  function isAiSite(hostname) {
    const host = normalizeHostname(hostname);
    if (!host) return false;
    if (LOCAL_AI_SET.has(host)) return true;
    return AI_DOMAINS.some((domain) => host === domain || host.endsWith("." + domain));
  }

  const api = Object.freeze({
    AI_DOMAINS,
    LOCAL_AI_HOSTS,
    isAiSite,
    normalizeHostname
  });

  global.DabloonSites = api;

  // Allows the same file to be required by a plain-JS test runner.
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
