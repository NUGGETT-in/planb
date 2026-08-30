"""per-customer stores: one engagement's data can never reach another's report.

an audit is delivered by hand, and the report renders everything in the store.
with one store shared between customers, that document would carry whatever else
was on the machine. `PLANB_STORE` gives each engagement its own database and its
own archives, which is why these tests are about isolation rather than plumbing.
"""

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app import workspace  # noqa: E402


def test_the_default_store_keeps_the_paths_it_always_had(monkeypatch):
    """an existing machine must not need a migration to keep its history."""
    monkeypatch.delenv("PLANB_STORE", raising=False)
    assert workspace.db_path() == workspace.ROOT / "data" / "app.db"
    assert workspace.raw_dir("raw_uploads") == workspace.ROOT / "raw_uploads"
    assert workspace.describe() == "default"


def test_a_named_store_moves_everything_under_it(monkeypatch):
    monkeypatch.setenv("PLANB_STORE", "acme")
    assert workspace.db_path() == workspace.ROOT / "data" / "acme" / "app.db"
    for kind in ("raw_uploads", "raw_briefs", "raw_collect"):
        assert workspace.raw_dir(kind) == workspace.ROOT / "data" / "acme" / kind
    assert workspace.describe() == "acme"


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "C:\windows", "", " ", "x" * 80])
def test_a_store_name_that_could_escape_data_is_refused(monkeypatch, bad):
    """a name becomes a directory. writing an engagement's data somewhere the
    operator did not mean is the failure this module exists to prevent, so a
    doubtful name raises rather than being sanitised into something plausible."""
    monkeypatch.setenv("PLANB_STORE", bad)
    if bad.strip() == "":
        assert workspace.store_name() == ""      # blank is simply the default store
    else:
        with pytest.raises(ValueError):
            workspace.db_path()


def test_two_stores_cannot_see_each_other(tmp_path, monkeypatch):
    """the isolation the whole feature exists for, end to end through the store."""
    from app import store

    def use(name):
        monkeypatch.setattr(store, "DB_PATH", tmp_path / name / "app.db")
        store.init_store()

    use("acme")
    capture = store.save_capture("acme.har", "moengage", "raw1", {"matched": True, "fields": {}})
    store.save_check_run(capture, {"verdict": "clean", "rulepack_version": 6, "duration_ms": 1,
                                   "checks_run": 3, "findings": [], "not_verified": []})
    assert len(store.list_runs()) == 1

    use("globex")
    assert store.list_runs() == [], "a second engagement started with another's runs in it"
    assert store.list_history() == []

    use("acme")
    assert len(store.list_runs()) == 1, "the first engagement lost its own history"
