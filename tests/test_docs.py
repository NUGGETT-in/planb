"""
the drift guard.

the docs went stale on rulepack and ruleset versions twice in two days, because
bumping a number in a yaml file does not remind anyone to update the prose that
quotes it. these tests read the real content files and the real test suite, and
fail when the documentation disagrees.

they check counts and coverage, not meaning. no test can tell whether a rule's
description is accurate; that is still a human reading the prose. what this
stops is the cheap, repeated, embarrassing kind of drift.
"""
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "documentation"


def _read(*parts: str) -> str:
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def _pack() -> dict:
    return yaml.safe_load(_read("rulepacks", "pack_v1.yaml"))


def test_docs_quote_the_real_rulepack_version_and_rule_count():
    pack = _pack()
    version, count = pack["version"], len(pack["rules"])
    check_doc = _read("documentation", "03-check-pipeline.md")
    assert f"`version: {version}` and holds {count}" in check_doc, (
        f"03-check-pipeline.md must say the pack is version {version} with "
        f"{count} rules"
    )
    assert f"version {version}, {count} rules" in _read(
        "documentation", "06-operations.md"
    ), "the content-files table in 06-operations.md is stale"
    assert f"rulepack version {version}, {count} rules" in _read("README.md"), (
        "the readme is stale on the rulepack"
    )


def test_the_rule_table_lists_every_rule_in_the_pack():
    """every rule id has a numbered row, and there are no rows for rules that
    no longer exist."""
    check_doc = _read("documentation", "03-check-pipeline.md")
    table_ids = set(re.findall(r"^\| \d+ \| `([a-z_]+)`", check_doc, re.M))
    pack_ids = {rule["id"] for rule in _pack()["rules"]}
    assert table_ids == pack_ids, (
        f"rule table drift. missing from docs: {sorted(pack_ids - table_ids)}; "
        f"documented but gone: {sorted(table_ids - pack_ids)}"
    )


def test_docs_quote_the_real_ruleset_versions():
    version = json.loads(_read("rulesets", "moengage.json"))["version"]
    assert f"moengage.json`](../rulesets/moengage.json)**, version {version}." in _read(
        "documentation", "03-check-pipeline.md"
    ), f"03-check-pipeline.md must say the moengage ruleset is version {version}"
    assert f"currently version {version}" in _read(
        "documentation", "06-operations.md"
    ), "the content-files table in 06-operations.md is stale on the ruleset"
    assert f"ruleset is at version {version}" in _read("README.md"), (
        "the readme is stale on the ruleset"
    )


def test_operations_doc_counts_the_real_test_suite():
    """the per-file table in 06-operations.md must match what is on disk."""
    ops = _read("documentation", "06-operations.md")
    documented = {
        name: int(count)
        for name, count in re.findall(r"\[`(test_\w+\.py)`\]\([^)]+\) \| (\d+) \|", ops)
    }
    actual = {
        path.name: len(re.findall(r"^def test_", path.read_text(encoding="utf-8"), re.M))
        for path in sorted((ROOT / "tests").glob("test_*.py"))
    }
    assert documented == actual, (
        f"test table drift. documented {documented}, actual {actual}"
    )
    total = sum(actual.values())
    # the prose spells the file count as a word, the way the rest of the docs do
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven",
             "eight", "nine", "ten", "eleven", "twelve"]
    count = len(actual)
    spelled = words[count] if count < len(words) else str(count)
    assert f"{total} tests across {spelled} files" in ops, (
        f"06-operations.md must say {total} tests across {spelled} files"
    )


def test_every_app_module_is_documented_somewhere():
    """the campaign review list shipped undocumented. this is why it cannot
    happen again quietly."""
    modules = {
        path.name
        for path in (ROOT / "app").glob("*.py")
        if path.name != "__init__.py"
    }
    prose = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(DOCS.glob("*.md"))
    )
    # a module named only inside a test's filename is not documentation:
    # "test_acknowledge.py" in the test table would otherwise satisfy
    # "acknowledge.py" and let a whole module ship unwritten-about.
    prose = re.sub(r"\btest_\w+\.py\b", "", prose)
    undocumented = sorted(name for name in modules if name not in prose)
    assert not undocumented, (
        f"these modules are named nowhere in documentation/: {undocumented}"
    )
