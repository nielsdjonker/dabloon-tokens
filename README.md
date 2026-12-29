# Dabloon Tokens

A small Firefox add-on that turns **token** into **Dabloon** (and **tokens** into **Dabloons**) on AI websites — and, if you flip a switch, on every other website and in every word.

| Before | After |
| --- | --- |
| `The token budget` | `The Dabloon budget` |
| `1,000 tokens` | `1,000 Dabloons` |
| `Token limit` | `Dabloon limit` |
| `TOKEN` | `DABLOON` |
| `token's` | `Dabloon's` |
| `tokens'` | `Dabloons'` |

Matching is whole-word (Unicode-aware) and case-insensitive, so `tokenizer`, `tokenization`, `tokené`, `token数`, and `max_tokens` are left alone. Script tags and page JavaScript state are never modified — only the text rendered on the page.

## What it does

- **AI sites only by default.** Works on ChatGPT, Claude, Gemini, Copilot, Perplexity, Grok, DeepSeek, Mistral, Poe, Hugging Face, OpenRouter, Cursor, local AI UIs on `localhost`, and many more. The full list lives in [`sites.js`](sites.js).
- **Live updates.** Streaming chat replies and single-page-app navigation are picked up automatically with a `MutationObserver`.
- **All websites toggle.** Flip it on in the popup to replace on sites that aren't on the AI list.
- **Every-word chaos mode.** An optional toggle that turns *every word* on the page into `Dabloon` while keeping punctuation. `Hello, world!` becomes `Dabloon, Dabloon!`
- **Instant, reversible.** Settings apply to open tabs immediately. Turning replacement off (or changing mode) restores the original text, as long as the website hasn't overwritten it in the meantime.
- **Safe with editors.** Skips `<input>`, `<textarea>`, `contenteditable` areas, `<script>`, `<style>`, `<noscript>`, and `<template>`, so chat boxes and web apps keep working.

## Install

Requires **Firefox 140 or newer**.

### Try it right now (temporary install)

1. Open `about:debugging#/runtime/this-firefox` in Firefox.
2. Click **Load Temporary Add-on…**.
3. Select `manifest.json` in this folder (or the built zip in `dist/`).
4. Pin the gold coin icon to the toolbar and open it on any AI site.

Temporary add-ons are removed when Firefox closes.

### Make it permanent

Unsigned add-ons cannot be permanently installed in regular Firefox releases. To install permanently:

1. Run `python3 build.py` to create `dist/dabloon-tokens-1.0.0.zip`.
2. Submit that zip at [addons.mozilla.org](https://addons.mozilla.org/developers/) for signing (a free account is required).
3. Install the signed `.xpi` from AMO.

On Firefox Developer Edition, Nightly, or ESR you can instead set `xpinstall.signatures.required` to `false` in `about:config` and install the unsigned zip/`.xpi` directly.

## Using the popup

- The status card tells you whether the current tab is an AI site and whether replacement is active there.
- **Replacement on** — master switch for the whole add-on.
- **All websites** — also replace on non-AI sites. Useful for an AI site missing from the built-in list.
- **Every-word chaos mode** — replace every word, not just `token`/`tokens`. All-caps words become `DABLOON`; everything else becomes `Dabloon`.

Settings are stored with `browser.storage.local` and apply immediately to every open tab.

## AI site list

AI sites are matched by hostname (including subdomains). Highlights:

- **Assistants:** `chatgpt.com`, `openai.com`, `claude.ai`, `anthropic.com`, `gemini.google.com`, `aistudio.google.com`, `copilot.microsoft.com`, `perplexity.ai`, `grok.com`, `x.ai`, `deepseek.com`, `mistral.ai`, `poe.com`, `character.ai`, `meta.ai`, `pi.ai`, `you.com`, `phind.com`, `manus.im`
- **More chat services:** Kimi, Qwen, ChatGLM / Z.ai, Doubao, ERNIE, MiniMax, Sider, Monica, Blackbox
- **Model hubs & APIs:** `huggingface.co`, `openrouter.ai`, `together.ai`, `fireworks.ai`, `groq.com`, `replicate.com`, `cohere.com`, `stability.ai`, `cerebras.ai`, `sambanova.ai`, `ollama.com`, `openwebui.com`, `lmstudio.ai`, `jan.ai`, `midjourney.com`, `suno.com`, `elevenlabs.io`, `runwayml.com`, `civitai.com`
- **AI coding & app builders:** `cursor.com`, `windsurf.com`, `codeium.com`, `v0.dev`, `lovable.dev`, `bolt.new`, `replit.com`
- **Local AI UIs:** `localhost`, `127.0.0.1`, `::1`, `0.0.0.0` are treated as AI sites by default.

To add a site, append its domain to `AI_DOMAINS` in [`sites.js`](sites.js). Subdomains are included automatically. To keep a specific part of a page untouched, add `data-dabloon-ignore` to that element.

## Permissions and privacy

- **`storage`** — saves the three popup settings.
- **Content script on `<all_urls>`** — Firefox needs this so the add-on can run on AI sites and on any site when **All websites** is turned on. On pages outside the AI list the script does nothing unless that toggle is enabled.

The add-on makes no network requests, collects no data, and sends nothing anywhere. All replacement happens locally in the page's text nodes. See `browser_specific_settings.gecko.data_collection_permissions` in `manifest.json`.

## Project layout

```
manifest.json      Firefox MV3 manifest
sites.js           AI hostname list + matcher (shared by content script and popup)
content.js         text replacement, MutationObserver, restore logic, messaging
popup.html/css/js  toolbar popup UI and settings
icons/             coin icon (SVG source + PNG sizes)
build.py           packages the add-on into dist/
tests/             headless Firefox smoke test
```

## Development

```bash
python3 build.py            # build dist/dabloon-tokens-1.0.0.zip
GECKODRIVER=/path/to/geckodriver python3 tests/smoke_test.py
```

The smoke test needs Firefox and [geckodriver](https://github.com/mozilla/geckodriver/releases); if `geckodriver` is already on your `PATH`, the environment variable can be omitted. It starts a local web server, launches headless Firefox through geckodriver, installs the add-on temporarily, and checks static replacement, streaming/dynamic text, skipped fields, live toggling, restoration, all-sites mode, every-word mode, popup controls, status messaging, and the hostname matcher.

## Known limitations

- Only rendered text is replaced. Input values, placeholders, attributes, CSS `content`, canvas-drawn text, shadow DOM, and text split across separate elements are untouched.
- Text inside cross-origin iframes and PDFs is not modified.
- Firefox does not run content scripts on restricted pages such as `about:` pages and `addons.mozilla.org`.
- Whole-word matching means `tokenizer`, `tokenization`, `tokené`, `token数`, and `max_tokens` are not changed. Use every-word chaos mode if you want no survivors.
- Turning replacement off restores nodes the add-on changed, unless the page has since overwritten them.
