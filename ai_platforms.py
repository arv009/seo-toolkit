"""Ask ChatGPT, Perplexity and Gemini (with web search), and check Google AI Overviews (SerpApi), for AI Visibility.

Each user adds their own keys in Settings → AI platforms & data. Every `ask_*` returns
{"text", "sources" (cited URLs), "error"} so the AI Visibility page can treat them all the same way.
"""
import time

import requests

from seo_utils import _secret

# Cheapest models that can search the web: these only check whether answers mention your brand.
DEFAULT_MODELS = {"ChatGPT": "gpt-6-luna", "Perplexity": "sonar", "Gemini": "gemini-3.1-flash-lite"}
KEYS = {"ChatGPT": "OPENAI_API_KEY", "Perplexity": "PERPLEXITY_API_KEY", "Gemini": "GEMINI_API_KEY",
        "Google AI Overview": "SERPAPI_API_KEY"}
MODEL_SETTINGS = {"ChatGPT": "OPENAI_MODEL", "Perplexity": "PERPLEXITY_MODEL", "Gemini": "GEMINI_MODEL"}
TIMEOUT = 120


def model(platform: str) -> str:
    return (_secret(MODEL_SETTINGS.get(platform, "")) or DEFAULT_MODELS.get(platform, "")).strip()


def connected(platform: str) -> bool:
    return bool(_secret(KEYS[platform]))


def _fail(r: requests.Response, name: str) -> dict:
    if r.status_code in (401, 403):
        msg = f"{name} rejected the API key. Check it in Settings."
    elif r.status_code == 429:
        msg = f"{name} rate limit or quota reached. Try again later or check your billing."
    elif r.status_code == 404:
        msg = f"{name} doesn't recognise the model. Change the model name in Settings."
    else:
        msg = f"{name} returned an error ({r.status_code})."
    return {"text": "", "sources": [], "error": msg}


def ask_chatgpt(prompt: str) -> dict:
    r = requests.post("https://api.openai.com/v1/responses", timeout=TIMEOUT,
                      headers={"Authorization": f"Bearer {_secret('OPENAI_API_KEY')}"},
                      json={"model": model("ChatGPT"), "input": prompt, "tools": [{"type": "web_search"}]})
    if r.status_code != 200:
        return _fail(r, "OpenAI")
    text, sources = [], []
    for item in r.json().get("output", []):
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") == "output_text":
                text.append(part.get("text", ""))
                sources += [a.get("url") for a in part.get("annotations", []) if a.get("url")]
    return {"text": "\n".join(text).strip(), "sources": list(dict.fromkeys(sources)), "error": None}


def ask_perplexity(prompt: str) -> dict:
    r = requests.post("https://api.perplexity.ai/chat/completions", timeout=TIMEOUT,
                      headers={"Authorization": f"Bearer {_secret('PERPLEXITY_API_KEY')}"},
                      json={"model": model("Perplexity"), "messages": [{"role": "user", "content": prompt}]})
    if r.status_code != 200:
        return _fail(r, "Perplexity")
    data = r.json()
    text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
    sources = [s.get("url") for s in data.get("search_results") or [] if s.get("url")] or list(data.get("citations") or [])
    return {"text": text.strip(), "sources": list(dict.fromkeys(sources)), "error": None}


def ask_gemini(prompt: str) -> dict:
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model('Gemini')}:generateContent",
                      timeout=TIMEOUT, headers={"x-goog-api-key": _secret("GEMINI_API_KEY")},
                      json={"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]})
    if r.status_code != 200:
        return _fail(r, "Gemini")
    cand = (r.json().get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
    chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
    # Gemini cites through redirect links; the title holds the source's domain.
    sources = [c["web"].get("title") or c["web"].get("uri") for c in chunks if c.get("web")]
    return {"text": text.strip(), "sources": list(dict.fromkeys(s for s in sources if s)), "error": None}


def ai_overview(query: str, gl: str = "us", hl: str = "en") -> dict:
    """Google's AI Overview for a search (SerpApi). Adds "shown": whether Google showed one at all."""
    key = _secret("SERPAPI_API_KEY")
    r = requests.get("https://serpapi.com/search.json", timeout=TIMEOUT,
                     params={"engine": "google", "q": query, "gl": gl, "hl": hl, "api_key": key, "no_cache": "true"})
    if r.status_code != 200:
        return {**_fail(r, "SerpApi"), "shown": False}
    aio = r.json().get("ai_overview") or {}
    if aio.get("page_token") and not aio.get("text_blocks"):
        # Google loads some AI Overviews separately; the token expires within a minute, so fetch it now.
        r2 = requests.get("https://serpapi.com/search", timeout=TIMEOUT,
                          params={"engine": "google_ai_overview", "page_token": aio["page_token"], "api_key": key})
        if r2.status_code == 200:
            aio = r2.json().get("ai_overview") or aio
    if not aio or aio.get("error"):
        return {"text": "", "sources": [], "error": None, "shown": False}

    def block_text(b) -> str:
        parts = [b.get("snippet", "")]
        for item in b.get("list") or []:
            parts.append(" ".join(x for x in (item.get("title", ""), item.get("snippet", "")) if x))
            parts += [block_text(x) for x in item.get("list") or []]
        return "\n".join(p for p in parts if p)

    text = "\n".join(block_text(b) for b in aio.get("text_blocks") or [])
    sources = [ref.get("link") for ref in aio.get("references") or [] if ref.get("link")]
    return {"text": text.strip(), "sources": list(dict.fromkeys(sources)), "error": None, "shown": bool(text)}


ASK = {"ChatGPT": ask_chatgpt, "Perplexity": ask_perplexity, "Gemini": ask_gemini,
       "Google AI Overview": lambda p: ai_overview(p)}


def ask(platform: str, prompt: str) -> dict:
    """Safe wrapper: never raises; network problems come back as an error message."""
    for attempt in range(2):
        try:
            return ASK[platform](prompt)
        except requests.RequestException:
            if attempt:
                return {"text": "", "sources": [], "error": f"Couldn't reach {platform}. Try again."}
            time.sleep(2)
