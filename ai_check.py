"""Run AI Visibility prompts on Claude with web search, and check which brands each answer mentions."""
import re

MODELS = {"claude-opus-5-5": "Claude Opus 5.5 (closest to what claude.ai users see)",
          "claude-sonnet-5-5": "Claude Sonnet 5.5 (faster, cheaper)",
          "claude-haiku-5-5": "Claude Haiku 5.5 (cheapest)"}
FALLBACK_OK = {"claude-opus-5-5", "claude-sonnet-5-5"}  # models that accept server-side refusal fallbacks
WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 5}


def mentions(brand: str, text: str, sources: list[str]) -> bool:
    """True when the answer names the brand (whole words, any case), or cites its domain if the brand
    was entered as a domain (e.g. acme.com)."""
    b = brand.strip()
    if not b:
        return False
    if re.search(r"(?<![\w])" + re.escape(b) + r"(?![\w])", text, re.I):
        return True
    squashed = re.sub(r"\s+", "", b)
    if squashed.lower() != b.lower() and re.search(r"(?<![\w])" + re.escape(squashed) + r"(?![\w])", text, re.I):
        return True
    if "." in b:
        dom = b.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
        return any(dom in s.lower() for s in sources)
    return False


def ask(client, model: str, prompt: str) -> dict:
    """Ask Claude the prompt as a customer would, with web search on. Returns the answer text, the URLs it
    cited (sources), every search result it saw (searched) and the stop reason.
    Raises the SDK's exceptions on API errors."""
    messages = [{"role": "user", "content": prompt}]
    kwargs = dict(model=model, max_tokens=4000, tools=[WEB_SEARCH], messages=messages)
    blocks = []
    for _ in range(4):  # a long search turn can pause; send it back to continue
        if model in FALLBACK_OK:
            resp = client.beta.messages.create(**kwargs, betas=["server-side-fallback-2026-07-01"],
                                               fallbacks="default")
        else:
            resp = client.messages.create(**kwargs)
        blocks += resp.content
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    text, cited, searched = [], [], []
    for block in blocks:
        if block.type == "text":
            text.append(block.text)
            cited += [c.url for c in (getattr(block, "citations", None) or []) if getattr(c, "url", None)]
        elif block.type == "web_search_tool_result":
            searched += [r.url for r in (getattr(block, "content", None) or []) if getattr(r, "url", None)]
    return {"text": "\n".join(text).strip(), "sources": list(dict.fromkeys(cited)),
            "searched": list(dict.fromkeys(searched)), "stop_reason": resp.stop_reason}
