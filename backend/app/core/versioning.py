"""Two tabs: a save made from an older copy of a row is refused (412). The version is updated_at."""
from app.core.errors import AppError


def version_of(row) -> str | None:
    v = getattr(row, "updated_at", None) if row is not None else None
    return v.isoformat() if v else None


def check_version(row, if_match, what: str) -> None:
    given = if_match.strip().strip('"') if isinstance(if_match, str) else ""
    if given and given != version_of(row):
        raise AppError(412, f"{what} was changed by someone else after you opened it. Reload and try again.",
                       code="edit_conflict")
