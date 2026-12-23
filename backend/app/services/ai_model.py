"""
The AI model the HRMS talks to: an Ollama server, chosen at runtime.

Nothing about the model is hard-coded. The server's address (and an optional
API key) start from OLLAMA_URL / OLLAMA_API_KEY in .env and can be changed by
an HR Head on the AI settings window (/api/ai/settings); the saved value wins,
so a change applies at once, without a restart.

The model comes from the server's own list (GET /api/tags, cached for a
minute): only models that can chat and call tools qualify (the AI Assistant
looks HR data up through tools; embedding models are skipped). The choice is
either "auto" (the largest qualifying model, by parameter count) or a model HR
pinned. A pinned model that has left the server falls back to auto, with a
warning on the settings window.

Requests go to the server's OpenAI-compatible endpoint ({url}/v1) through the
`openai` client. Models that "think" get reasoning_effort="none": on this
server that turns a ~25 s reply into ~1 s, and the hidden reasoning would
otherwise eat the answer's token budget.
"""
import re
import time
from dataclasses import dataclass, field

import httpx
from openai import OpenAI
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting

URL_KEY, API_KEY_KEY, MODEL_KEY = "ai_ollama_url", "ai_ollama_api_key", "ai_model"
CACHE_SECONDS = 60
DOWN_SECONDS = 20                  # a server that did not answer is not asked again for this long
LIST_TIMEOUT = 15
CONNECT_TIMEOUT = 5
CHAT_TIMEOUT = 180

_cache: dict[str, tuple[float, list[dict] | str]] = {}      # the models, or why there are none
_clients: dict[tuple[str, str], OpenAI] = {}


class AIUnavailable(Exception):
    """The AI server can't be used right now; the message says why, in words."""


# ─────────────────────────────────────────────────────────────── settings

def _get(db: Session, key: str) -> str:
    row = db.get(AppSetting, key)
    return (row.value or "").strip() if row else ""


def get_config(db: Session, entity=None) -> dict:
    """{"url", "api_key", "model"}: saved values first, then .env; model "" = auto. The .env key goes
    only to the .env address (2026-12-08 sweep: never to an address HR typed). 60: a company with its own
    AI server (System Console -> Companies) uses that one."""
    from app.services import ai_policy
    own = ai_policy.server_of(entity)
    if own is not None:
        return {**own, "env_model": ""}
    env_url = (settings.OLLAMA_URL or "").strip().rstrip("/")
    url = (_get(db, URL_KEY) or env_url).strip().rstrip("/")
    return {
        "url": url,
        "api_key": _get(db, API_KEY_KEY) or ((settings.OLLAMA_API_KEY or "") if url == env_url else ""),
        "model": _get(db, MODEL_KEY),
        "env_model": (settings.OLLAMA_MODEL or "").strip(),
    }


def save_config(db: Session, url: str | None = None, api_key: str | None = None, model: str | None = None) -> None:
    """None = leave as is; "" = clear (url / key fall back to .env, model to auto)."""
    for key, value in ((URL_KEY, url), (API_KEY_KEY, api_key), (MODEL_KEY, model)):
        if value is None:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value.strip()))
        else:
            row.value = value.strip()
    db.commit()
    _cache.clear()


# ─────────────────────────────────────────────────────────────── models

def param_billions(size: str | None) -> float:
    """ "9.0B" -> 9.0, "566.70M" -> 0.5667, unknown -> 0."""
    m = re.match(r"^\s*([\d.]+)\s*([KMBT])", size or "", re.I)
    if not m:
        return 0.0
    return float(m.group(1)) * {"K": 1e-6, "M": 1e-3, "B": 1.0, "T": 1e3}[m.group(2).upper()]


def _headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def list_models(url: str, api_key: str = "", force: bool = False) -> list[dict]:
    """The server's models with what they can do; `usable` = can chat and call tools."""
    if not url:
        raise AIUnavailable("No AI server is set. An HR Head can add it under AI settings.")
    hit = _cache.get(url)
    if hit and not force and time.monotonic() - hit[0] < (DOWN_SECONDS if isinstance(hit[1], str) else CACHE_SECONDS):
        if isinstance(hit[1], str):
            raise AIUnavailable(hit[1])
        return hit[1]

    def down(why: str, err: Exception | None = None):
        # plan G: every page asks whether the AI is there; a dead server must not hold each of them 15 seconds
        _cache[url] = (time.monotonic(), why)
        raise AIUnavailable(why) from err
    try:
        r = httpx.get(f"{url}/api/tags", headers=_headers(api_key),
                      timeout=httpx.Timeout(LIST_TIMEOUT, connect=CONNECT_TIMEOUT))
    except httpx.HTTPError as err:
        down(f"Can't reach the AI server at {url} ({type(err).__name__}).", err)
    if r.status_code in (401, 403):
        down("The AI server refused the API key. Check it under AI settings.")
    if r.status_code != 200:
        down(f"The AI server at {url} answered {r.status_code}; is it an Ollama server?")
    try:
        raw = r.json().get("models", [])
    except ValueError as err:
        down(f"{url} did not answer like an Ollama server.", err)
    models = []
    for m in raw:
        details = m.get("details") or {}
        caps = m.get("capabilities") or []
        models.append({
            "name": m.get("name") or m.get("model"),
            "parameter_size": details.get("parameter_size"),
            "params_b": round(param_billions(details.get("parameter_size")), 2),
            "context_length": details.get("context_length"),
            "quantization": details.get("quantization_level"),
            "capabilities": caps,
            # Older Ollama versions don't report capabilities: then anything
            # that isn't an embedding model is offered.
            "usable": ("tools" in caps and "completion" in caps) if caps
                      else "embed" not in (m.get("name") or "").lower(),
            "thinking": "thinking" in caps,
        })
    models.sort(key=lambda m: (not m["usable"], -m["params_b"], m["name"] or ""))
    _cache[url] = (time.monotonic(), models)
    return models


@dataclass
class Choice:
    url: str
    api_key: str
    model: str
    auto: bool
    thinking: bool
    warning: str | None = None
    models: list[dict] = field(default_factory=list)
    source: str = "auto"        # "chosen" (AI settings) / "env" (OLLAMA_MODEL) / "auto"


def choose(db: Session, force: bool = False, entity=None) -> Choice:
    from app.services import cloud_plan
    off = cloud_plan.check_ai(db)                 # 34 D: the cloud plan may turn the AI off
    if off:
        raise AIUnavailable(off)
    cfg = get_config(db, entity)
    models = list_models(cfg["url"], cfg["api_key"], force)
    usable = [m for m in models if m["usable"]]
    if not usable:
        raise AIUnavailable(f"The AI server at {cfg['url']} has no model that can chat and use tools.")
    warning = None
    if cfg["model"]:
        pinned = next((m for m in usable if m["name"] == cfg["model"]), None)
        if pinned is not None:
            return Choice(cfg["url"], cfg["api_key"], pinned["name"], False, pinned["thinking"], None, models,
                          source="chosen")
        warning = f"The chosen model {cfg['model']} is no longer on the server; using Auto."
    if cfg["env_model"]:        # OLLAMA_MODEL in .env: the default when HR hasn't chosen one
        default = next((m for m in usable if m["name"] == cfg["env_model"]), None)
        if default is not None:
            return Choice(cfg["url"], cfg["api_key"], default["name"], False, default["thinking"], warning, models,
                          source="env")
        warning = (warning + " " if warning else "") +             f"OLLAMA_MODEL={cfg['env_model']} is not a chat model on the server; using Auto."
    best = max(usable, key=lambda m: (m["params_b"], m["context_length"] or 0))
    return Choice(cfg["url"], cfg["api_key"], best["name"], True, best["thinking"], warning, models)


# ─────────────────────────────────────────────────────────────── calling it

def client_for(choice: Choice) -> OpenAI:
    key = (choice.url, choice.api_key)
    if key not in _clients:
        _clients[key] = OpenAI(base_url=f"{choice.url}/v1", api_key=choice.api_key or "ollama",
                               timeout=CHAT_TIMEOUT, max_retries=1)
    return _clients[key]


def model_kwargs(choice: Choice) -> dict:
    """model= plus per-model extras for chat.completions.create."""
    extra = {"model": choice.model}
    if choice.thinking:
        extra["reasoning_effort"] = "none"
    return extra


def chat(db: Session, **kwargs):
    """chat.completions.create on the current model (stream=True works too)."""
    choice = choose(db)
    return client_for(choice).chat.completions.create(**model_kwargs(choice), **kwargs)


def describe_error(err: Exception) -> str:
    """An exception from the AI call, in words for the person asking."""
    from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError
    if isinstance(err, AIUnavailable):
        return str(err)
    if isinstance(err, APITimeoutError):
        return "The AI model took too long to answer. Please try again."
    if isinstance(err, APIConnectionError):
        return "Can't reach the AI server right now. Please try again in a moment."
    if isinstance(err, RateLimitError):
        return "The AI server is busy. Please wait a minute and try again."
    if isinstance(err, APIStatusError):
        if err.status_code in (401, 403):
            return "The AI server refused the API key. An HR Head can fix it under AI settings."
        if err.status_code == 404:
            return "The AI model isn't available on the server. An HR Head can pick another under AI settings."
        return f"The AI server rejected the request ({err.status_code}). Try rephrasing."
    return f"AI service error: {err}"
