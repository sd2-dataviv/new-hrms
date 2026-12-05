"""The migrations form one chain (2026-11-24): every revision id is unique and there is exactly one head.

A reused id (two files with revision = "f1a3...") passes every in-process test, which build the tables
with create_all, and only fails when a stack starts ("Cycle is detected in revisions"). This catches it.

    pytest tests/test_migration_graph.py -v
"""
import re
from collections import Counter
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
# `revision = "x"` or `revision: str = 'x'` (both styles are in use)
REV = re.compile(r"""^revision(?:\s*:\s*[^=\n]+)?\s*=\s*["']([0-9a-z_]+)["']""", re.M)
DOWN = re.compile(r"""^down_revision(?:\s*:\s*[^=\n]+)?\s*=\s*(.+)$""", re.M)


def _graph():
    revs, downs = [], {}
    for f in VERSIONS.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        m = REV.search(text)
        if not m:
            continue
        rev = m.group(1)
        revs.append((rev, f.name))
        d = DOWN.search(text)
        downs[rev] = set(re.findall(r"""["']([0-9a-z_]+)["']""", d.group(1))) if d else set()
    return revs, downs


def test_every_revision_id_is_unique():
    revs, _ = _graph()
    twice = {r: [f for rr, f in revs if rr == r] for r, n in Counter(r for r, _ in revs).items() if n > 1}
    assert not twice, f"revision ids used more than once: {twice}"


def test_one_head_and_every_parent_exists():
    revs, downs = _graph()
    ids = {r for r, _ in revs}
    missing = {r: p for r, ps in downs.items() for p in ps if p not in ids}
    assert not missing, f"down_revision points at nothing: {missing}"
    parents = set().union(*downs.values())
    heads = sorted(ids - parents)
    assert len(heads) == 1, f"expected one head, found {heads}"
