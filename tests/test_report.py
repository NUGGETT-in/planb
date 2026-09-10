"""the audit report: totals arithmetic, ranking, honesty section, escaping, and the
no-brand rule."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.report import compute_totals, render_report, rupees, sample_audit  # noqa: E402


def test_rupee_formatting_shows_lakh_above_a_lakh():
    assert rupees(9350000) == "₹93,500"
    assert rupees(11000000) == "₹1.1 lakh"
    assert rupees(0) == "₹0"


def test_totals_add_up():
    totals = compute_totals(sample_audit())
    assert totals["annual_waste_paise"] == 9350000 + 11000000
    assert totals["critical"] == 3
    assert totals["important"] == 2
    assert totals["total"] == 5


def test_findings_are_ranked_by_cost():
    html_out = render_report(sample_audit())
    # the dead-link finding (1.1 lakh/yr) must appear before the opt-out one (93.5k/yr)
    assert html_out.index("a running flow points at a dead page") < html_out.index("whatsapp sends to opted-out users")


def test_report_contains_the_non_negotiable_sections():
    html_out = render_report(sample_audit())
    for marker in (
        "every finding, ranked by cost",
        "what we checked and could not check",
        "nothing silently passed",
        "no-findings-no-fee",
        "read-only",
        "what happens next",
    ):
        assert marker in html_out, marker


def test_cost_math_is_shown_next_to_the_number():
    html_out = render_report(sample_audit())
    assert "4,182 wasted sends per fortnight at ₹0.86" in html_out  # arithmetic, not just a total


def test_untrusted_text_is_escaped():
    audit = sample_audit()
    audit["customer"] = "<script>alert('x')</script>"
    audit["findings"][0]["title"] = "<img src=x onerror=y>"
    html_out = render_report(audit)
    assert "<script>" not in html_out
    assert "<img" not in html_out


def test_no_toolbar_by_default():
    """the sample/preview render calls render_report without back_href - the
    document that gets forwarded stays exactly the audit, nothing else."""
    html_out = render_report(sample_audit())
    assert '<div class="toolbar' not in html_out


def test_the_toolbar_appears_on_screen_and_is_marked_noprint():
    html_out = render_report(sample_audit(), back_href="/")
    assert 'class="toolbar noprint"' in html_out
    assert 'href="/"' in html_out
    assert "@media print" in html_out and ".noprint" in html_out


def test_the_report_never_offers_a_pdf_download():
    """the pdf export is gone: the document is printed by the browser, not
    rendered server-side. no surface may advertise a download that 404s."""
    for html_out in (render_report(sample_audit()),
                     render_report(sample_audit(), back_href="/")):
        assert "download pdf" not in html_out.lower()
        assert ".pdf" not in html_out


def test_naming_rules():
    html_out = render_report(sample_audit())
    assert "nuggett" not in html_out.lower()  # the retired name never appears
    assert "prepared by waffled" in html_out  # the working product name, by default
    # the final name lands as a parameter change, nothing else
    renamed = render_report(sample_audit(), prepared_by="the final name")
    assert "prepared by the final name" in renamed
    assert "waffled" not in renamed
