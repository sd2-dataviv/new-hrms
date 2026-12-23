"""
Which AI server and model the HRMS uses (services/ai_model.py).

  GET  /ai/settings?refresh=      Auto or the pinned model, the model in use; the server's address
                                  and key only for the root (roadmap 57)          (HR Head)
  PUT  /ai/settings               HR's own choices (the features below); the server, key and models
                                  are the root's (System Console -> Settings: save() is shared)
  POST /ai/test                   a tiny prompt: does the model answer, how fast (HR Head)
  GET  /ai/model                  may this person use the AI, and what is on    (anyone signed in)
                                  the model's name, or why it is down: only for people with ai.query
  "ocr" in the view / ocr_model in the PUT: the vision model that reads photos (roadmap 30 A; "" = Auto)
  "features" in both and in /ai/model (51): saved chats, files in a chat, voice typing; each can be switched off
  "everyone" among them, and "allowed" in /ai/model (plan G): the assistant for employees and managers too

Changes apply at once (saved in app_settings) and are audited.
"""
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.services import ai_chat, ai_model, central_settings
from app.services.central_settings import Actor

router = APIRouter(prefix="/ai", tags=["AI settings"])


SERVER_FIELDS = ("url", "api_key", "model", "ocr_model")


def _view(db: Session, refresh: bool = False, root: bool = False) -> dict:
    cfg = ai_model.get_config(db)
    key = cfg["api_key"]
    out = {
        "url": cfg["url"],
        "env_url": settings.OLLAMA_URL,
        "api_key_set": bool(key),
        "api_key_hint": f"…{key[-4:]}" if len(key) >= 8 else ("set" if key else ""),
        "pinned_model": cfg["model"],          # "" = Auto
        "env_model": cfg["env_model"],         # OLLAMA_MODEL: used when nothing is pinned
        "active": None,
        "warning": None,
        "error": None,
        "models": [],
    }
    try:
        choice = ai_model.choose(db, force=refresh)
        out.update(active={"model": choice.model, "auto": choice.auto, "thinking": choice.thinking,
                           "source": choice.source},
                   warning=choice.warning, models=choice.models)
    except ai_model.AIUnavailable as err:
        out["error"] = str(err)
    out["ocr"] = _ocr_view(db)
    out["features"] = ai_chat.features(db)
    out["chat_days"] = settings.AI_CHAT_DAYS
    if not root:                       # roadmap 57: HR sees the state; the address and key stay with the root
        for k in ("url", "env_url", "api_key_hint", "models"):
            out.pop(k)
        out["ocr"].pop("models")
        out["managed"] = True
    return out


def _ocr_view(db: Session) -> dict:
    from app.services import ai_ocr
    view = {"pinned_model": ai_ocr.pinned(db), "active": None, "warning": None, "error": None, "models": []}
    try:
        view["models"] = [{"name": m["name"], "parameter_size": m["parameter_size"]} for m in ai_ocr.vision_models(db)]
        model, view["warning"] = ai_ocr.choose(db)
        view["active"] = model["name"]
    except (ai_model.AIUnavailable, ai_ocr.OcrUnavailable, ai_ocr.OcrNoModel) as err:
        view["error"] = str(err)
    return view


@router.get("/settings")
def get_settings(refresh: bool = False, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _view(db, refresh)


class AISettingsIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=300)      # "" = back to OLLAMA_URL in .env
    api_key: Optional[str] = Field(default=None, max_length=300)  # omit to keep; "" = none
    model: Optional[str] = Field(default=None, max_length=200)    # "" = Auto
    ocr_model: Optional[str] = Field(default=None, max_length=200)  # "" = Auto
    history: Optional[bool] = None    # 51: chats are saved
    files: Optional[bool] = None      # files and photos can be attached
    voice: Optional[bool] = None      # voice typing (the browser's speech service)
    everyone: Optional[bool] = None   # plan G: employees and managers too (off: HR only)


@router.put("/settings")
def put_settings(payload: AISettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    # 2026-12-08 sweep: every question and answer goes to this server: full Group HR only
    from app.core.dependencies import ensure_may_manage_hr_access
    ensure_may_manage_hr_access(current_user, db, request, reason="ai_settings")
    central_settings.root_only([f for f in SERVER_FIELDS if getattr(payload, f) is not None])
    save(db, payload, Actor(current_user), request)
    return _view(db)


def save(db: Session, payload: AISettingsIn, actor: Actor, request: Request | None = None) -> bool:
    """The server, key, models and features; True when the server or key changed."""
    url = payload.url.strip().rstrip("/") if payload.url is not None else None
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, "The AI server address must start with http:// or https://")
    old_url = ai_model.get_config(db)["url"]
    new_url = (url or settings.OLLAMA_URL or "").strip().rstrip("/") if url is not None else old_url
    api_key = payload.api_key
    if new_url != old_url and api_key is None:
        api_key = ""                       # the saved key never goes to a new address: typed again if needed
    actor.not_own({"AI server's API key": api_key})
    if payload.model:
        # The model must be one the (new) server offers and can use tools.
        cfg = ai_model.get_config(db)
        target = url if url is not None else cfg["url"]
        target = target or settings.OLLAMA_URL
        key = api_key if api_key is not None else cfg["api_key"]
        try:
            models = ai_model.list_models(target.rstrip("/"), key, force=True)
        except ai_model.AIUnavailable as err:
            raise HTTPException(400, str(err))
        found = next((m for m in models if m["name"] == payload.model), None)
        if found is None:
            raise HTTPException(400, f"{payload.model} is not on the AI server")
        if not found["usable"]:
            raise HTTPException(400, f"{payload.model} can't chat with tools (the AI Assistant needs that)")
    if payload.ocr_model:
        from app.services import ai_ocr
        try:                               # the list the dialog just showed; asked again only if it is not there
            names = [m["name"] for m in ai_ocr.vision_models(db)]
            if payload.ocr_model not in names:
                names = [m["name"] for m in ai_ocr.vision_models(db, force=True)]
        except ai_model.AIUnavailable as err:
            raise HTTPException(400, str(err))
        if payload.ocr_model not in names:
            raise HTTPException(400, f"{payload.ocr_model} can't read images (or is not on the AI server)")
    if payload.ocr_model is not None:
        from app.services import ai_ocr
        ai_ocr.save_pinned(db, payload.ocr_model)
    ai_model.save_config(db, url=url, api_key=api_key, model=payload.model)
    features = ai_chat.save_features(db, history=payload.history, files=payload.files, voice=payload.voice,
                                     everyone=payload.everyone)
    actor.audit(db, "ai_settings_updated",
                {"url": url, "old_url": old_url, "new_url": new_url, "model": payload.model,
                 "ocr_model": payload.ocr_model, "api_key_changed": api_key is not None,
                 "api_key_cleared": api_key == "" and payload.api_key is None, "features": features},
                request=request, resource_type="settings", resource_id="ai_model")
    return url is not None or api_key is not None


@router.post("/test")
def test_model(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    started = time.monotonic()
    try:
        choice = ai_model.choose(db, force=True)
        resp = ai_model.client_for(choice).chat.completions.create(
            **ai_model.model_kwargs(choice), max_tokens=20,
            messages=[{"role": "user", "content": "Reply with just the word OK."}])
        reply = (resp.choices[0].message.content or "").strip()
    except Exception as err:  # noqa: BLE001 - reported, not raised
        return {"ok": False, "error": ai_model.describe_error(err), "seconds": round(time.monotonic() - started, 1)}
    return {"ok": bool(reply), "model": choice.model, "auto": choice.auto, "reply": reply[:200],
            "seconds": round(time.monotonic() - started, 1)}


@router.get("/model")
def current_model(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    chat = {"features": ai_chat.features(db), "attach": ai_chat.limits(), "allowed": ai_chat.allowed(db, user)}
    hr = ai_chat.is_hr(user)            # plan G: everyone's top bar asks this; the server's address stays with HR
    from app.services import org_scope
    try:
        choice = ai_model.choose(db, entity=org_scope.entity_of(db, user))      # 60: the company's own server
    except ai_model.AIUnavailable as err:
        return {"available": False, **({"error": str(err)} if hr else {}), **chat}
    return {"available": True, **({"model": choice.model, "auto": choice.auto} if hr else {}), **chat}
