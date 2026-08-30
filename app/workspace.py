"""
where this instance keeps its state.

plan B is delivered one customer at a time: an audit is run by hand, and the
report it renders is built from everything in the store. with one store shared
between engagements, a customer's deliverable would carry whatever else happened
to be on the machine - our own test runs, and worse, another customer's
campaigns. that is not untidiness, it is one client's data inside another
client's document.

so the store is named. `PLANB_STORE=acme` puts the database and every raw
archive under `data/acme/`, and nothing in that engagement can see anything from
another. unset, the paths are exactly what they have always been, so an existing
machine keeps its history without a migration.

this is the small version of tenancy, sized for hand-delivered audits. it is
deliberately not the org and membership model a hosted plan B will need: that
one isolates customers from each other inside one database, and this one gives
them separate databases entirely, which is stronger and costs a directory.
"""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# a store name becomes a directory, so it may only be a plain name. anything
# else - a slash, a drive letter, "..", a null - is refused rather than
# sanitised: quietly writing an engagement's data somewhere the operator did not
# mean is exactly the failure this module exists to prevent.
_SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$", re.I)


def store_name() -> str:
    """the current engagement's name, or "" for the default store."""
    raw = (os.environ.get("PLANB_STORE") or "").strip()
    if not raw:
        return ""
    if not _SAFE_NAME.match(raw) or raw in (".", ".."):
        raise ValueError(
            f"PLANB_STORE={raw!r} is not a usable store name. use letters, digits, "
            "dots, dashes or underscores - it becomes a directory under data/."
        )
    return raw


def store_dir() -> Path:
    """the directory holding this engagement's state."""
    name = store_name()
    return ROOT / "data" / name if name else ROOT


def db_path() -> Path:
    name = store_name()
    return ROOT / "data" / name / "app.db" if name else ROOT / "data" / "app.db"


def raw_dir(kind: str) -> Path:
    """`kind` is one of the archive directory names: raw_uploads, raw_briefs,
    raw_collect. named stores nest them; the default store keeps them at the
    repo root, where they already are."""
    name = store_name()
    return ROOT / "data" / name / kind if name else ROOT / kind


def describe() -> str:
    """what to show an operator so they can never render the wrong customer's
    audit without seeing whose store it came from."""
    return store_name() or "default"
