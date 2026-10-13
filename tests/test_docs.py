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


def test_the_rule_table_quotes_each_rule_correctly():
    """the ids matching was never enough.

    body_present dropped inapp from its channels when the in-app editor landed,
    and the table went on listing it for six days: the row existed, so the id
    check above was satisfied. severity, determinism and channels are the three
    columns a reader actually acts on, so all three are checked here.

    `all` in the channels column means the rule declares no channel filter.
    """
    doc = _read("documentation", "03-check-pipeline.md")
    rows = re.findall(
        r"^\| \d+ \| `([a-z_]+)` \| \*{0,2}(\w+)\*{0,2} \| \*{0,2}(\w+)\*{0,2} \| ([^|]*)\|",
        doc, re.M)
    by_id = {rule["id"]: rule for rule in _pack()["rules"]}
    assert len(rows) == len(by_id), (
        f"the rule table has {len(rows)} readable rows for {len(by_id)} rules"
    )

    wrong = []
    for rule_id, severity, determinism, channels in rows:
        rule = by_id[rule_id]
        documented = sorted(c.strip() for c in channels.split(",") if c.strip())
        real = sorted((rule.get("applies_to") or {}).get("channels") or []) or ["all"]
        if severity != rule["severity"]:
            wrong.append(f"{rule_id} severity: doc {severity}, pack {rule['severity']}")
        if determinism != rule["determinism"]:
            wrong.append(
                f"{rule_id} determinism: doc {determinism}, pack {rule['determinism']}")
        if documented != real:
            wrong.append(f"{rule_id} channels: doc {documented}, pack {real}")
    assert not wrong, "the rule table in 03-check-pipeline.md is stale:\n  " + \
        "\n  ".join(wrong)


def test_the_docs_name_every_take_the_extraction_implements():
    """`take` operations are a small vocabulary that grows one at a time, and
    the last one to arrive went undocumented."""
    extraction = _read("app", "extraction.py")
    takes = set(re.findall(r'operation == "(\w+)"', extraction))
    takes |= {name for name in re.findall(r'operation\.startswith\("(\w+):"\)', extraction)}
    doc = _read("documentation", "03-check-pipeline.md")
    missing = sorted(name for name in takes if name not in doc)
    assert not missing, (
        f"03-check-pipeline.md documents no `take` called {missing}"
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
    count = len(actual)
    spelled = _spelled(count)
    assert f"{total} tests across {spelled} files" in ops, (
        f"06-operations.md must say {total} tests across {spelled} files"
    )


def test_the_documentation_index_lists_every_document():
    """08-briefs.md was written, linked from three other documents, and left out
    of the index in documentation/README.md for a fortnight. the index is the
    front door; a document missing from it is a document nobody finds."""
    index = _read("documentation", "README.md")
    numbered = sorted(path.name for path in DOCS.glob("[0-9][0-9]-*.md"))
    missing = [name for name in numbered if f"]({name})" not in index]
    assert not missing, (
        f"documentation/README.md does not link {missing}"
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


_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven",
          "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen",
          "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]


def _spelled(count: int) -> str:
    return _WORDS[count] if count < len(_WORDS) else str(count)


def test_module_line_counts_in_the_architecture_doc_are_real():
    """02-architecture.md's module tables quote a line count each. they went
    stale on four modules in a day, because nothing was checking them."""
    doc = _read("documentation", "02-architecture.md")
    quoted = {
        name: int(count)
        for name, count in re.findall(
            r"\[`(\w+\.py)`\]\(\.\./app/\w+\.py\) \| (\d+) \|", doc)
    }
    assert quoted, "the module tables should quote line counts"
    wrong = {}
    for name, count in quoted.items():
        path = ROOT / "app" / name
        real = len(path.read_text(encoding="utf-8").splitlines())
        if real != count:
            wrong[name] = (count, real)
    assert not wrong, (
        "module line counts in 02-architecture.md are stale "
        f"(documented, actual): {wrong}"
    )


def test_every_app_module_has_a_row_in_the_architecture_doc():
    doc = _read("documentation", "02-architecture.md")
    listed = set(re.findall(r"\[`(\w+\.py)`\]\(\.\./app/\w+\.py\) \| \d+ \|", doc))
    modules = {p.name for p in (ROOT / "app").glob("*.py") if p.name != "__init__.py"}
    assert listed == modules, (
        f"module table drift. missing rows: {sorted(modules - listed)}; "
        f"rows for modules that are gone: {sorted(listed - modules)}"
    )


def test_the_route_table_and_the_route_count_match_the_server():
    server = _read("app", "server.py") + "\n" + _read("app", "v1.py")
    # api_route is how /healthz and /readyz also answer HEAD; both are documented as GET
    real = re.findall(r'@app\.(get|post|api_route)\("([^"]+)"[,)]', server)
    doc = _read("documentation", "02-architecture.md")

    documented = set(re.findall(r"^\| (?:GET|POST) \| `([^`]+)` \|", doc, re.M))
    assert documented == {path for _, path in real}, (
        f"route table drift. undocumented: {sorted({p for _, p in real} - documented)}; "
        f"documented but gone: {sorted(documented - {p for _, p in real})}"
    )
    assert f"{_spelled(len(real))} routes" in doc, (
        f"02-architecture.md must say the server has {_spelled(len(real))} routes"
    )


def test_the_table_count_matches_the_store():
    """the schema lives in supabase/migrations/ now, not store.py - store.py's
    docstring says so, and this is the seam the sqlite-era version of this
    test named before the postgres swap happened."""
    migrations = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
    sql = "\n".join(path.read_text(encoding="utf-8") for path in migrations)
    tables = re.findall(r"(?im)^create table (\w+)", sql)
    spelled = _spelled(len(set(tables)))
    for doc in ("02-architecture.md", "06-operations.md"):
        text = _read("documentation", doc)
        if "tables" not in text:
            continue
        # only number words: "the tables" or "these tables" is prose,
        # not a claim about the schema
        stale = [w for w in _WORDS[1:] if (w + " tables") in text]
        assert all(word == spelled for word in stale), (
            f"{doc} says {sorted(set(stale))} tables; the store has {spelled} "
            f"({sorted(set(tables))})"
        )
