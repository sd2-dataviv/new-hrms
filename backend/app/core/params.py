"""Bounded query parameters shared by routers."""
from typing import Annotated

from fastapi import Query

Year = Annotated[int, Query(ge=2000, le=2100)]
Month = Annotated[int, Query(ge=1, le=12)]
