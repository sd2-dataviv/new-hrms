"""
Large JSON answers without FastAPI's jsonable_encoder (go-live load test, Stage 2).

An endpoint that returns a plain dict / list has it walked value by value by
jsonable_encoder before it is rendered; for the big screens (the attendance day
view of 5,000 people: 6 MB, ~640k values) that walk took longer than building
the answer itself. fast_json(content) renders it with json.dumps straight away,
exactly as FastAPI's JSONResponse would (same separators, UTF-8, no NaN). If the
content holds anything json.dumps can't take (a date, a Decimal, a set, a model),
it falls back to jsonable_encoder first, so the bytes are always the ones the
endpoint gave before.
"""
import functools
import json
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response


class FastJSONResponse(JSONResponse):
    def render(self, content: Any) -> bytes:
        try:
            return json.dumps(content, ensure_ascii=False, allow_nan=False, indent=None,
                              separators=(",", ":")).encode("utf-8")
        except TypeError:          # not plain JSON types: as FastAPI would encode them
            return super().render(jsonable_encoder(content))


def fast_json(content: Any, status_code: int = 200) -> FastJSONResponse:
    return FastJSONResponse(content, status_code=status_code)


def fast_get(router, path: str, **kwargs):
    """@router.get(path, ...) whose answer is rendered by fast_json.

    The decorated function itself is returned unchanged (it still returns its dict, so code and
    tests that call it directly see no difference); only the route registered with FastAPI goes
    through a wrapper with the same signature (functools.wraps) that hands the dict to fast_json.
    A Response the function returns itself is passed through as it is."""
    def deco(fn):
        @functools.wraps(fn)
        def endpoint(*args, **kw):
            out = fn(*args, **kw)
            return out if isinstance(out, Response) else fast_json(out)
        router.get(path, **kwargs)(endpoint)
        return fn
    return deco
