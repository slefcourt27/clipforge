"""Claude calls that return JSON. Tracks cost so jobs can log cost_usd."""
import base64
import json
import re

from workers.env import need

# USD per million tokens (input, output), first-party API rates as of 2026-11.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}


class Cost:
    def __init__(self):
        self.usd = 0.0

    def add(self, model: str, usage):
        pin, pout = PRICES.get(model, (2.0, 10.0))
        self.usd += usage.input_tokens / 1e6 * pin + usage.output_tokens / 1e6 * pout


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=need("ANTHROPIC_API_KEY"))


def extract_json(text: str):
    """First JSON object or array in the text (models sometimes wrap JSON in prose or fences)."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise ValueError("no JSON in model output")
    return json.JSONDecoder().raw_decode(text[min(starts):])[0]


def json_call(model: str, system: str, user: str, *, images: list[bytes] | None = None,
              max_tokens: int = 2000, cost: Cost | None = None):
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(img).decode()}} for img in images or []]
    content.append({"type": "text", "text": user})
    # shortcut: prompt-described JSON + tolerant parse; switch hot paths to messages.parse() with
    # Pydantic models (structured outputs) once the schemas settle.
    kw = {}
    if "sonnet" in model:  # Sonnet 5.5 can decline; let the API re-run on its recommended fallback.
        kw = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    last_err = None
    for _ in range(2):  # one retry on malformed JSON
        msg = _client().beta.messages.create(model=model, max_tokens=max_tokens, system=system,
                                             messages=[{"role": "user", "content": content}], **kw)
        if cost:
            cost.add(model, msg.usage)
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"model declined: {getattr(msg.stop_details, 'category', None)}")
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            return extract_json(text)
        except ValueError as e:
            last_err = e
    raise last_err
