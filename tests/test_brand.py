"""
the design's non-negotiables, pinned so a later edit cannot quietly undo them.

the orange identity (30 sep 2026) departs from the designer's mockup in two
deliberate places, both for contrast: white text on the mockup's bright orange
is only 2.8:1 (wcag aa asks 4.5:1 for normal text), and small orange links on
white fail the same way. these tests hold the accessible choices in place and
keep the logo, the auth pages and the shared stylesheet consistent.
"""

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
CSS = (TEMPLATES / "brand.css").read_text(encoding="utf-8")


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _token(name: str) -> str:
    return re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", CSS).group(1)


def _mix(a: str, b: str) -> str:
    pairs = zip((int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5)))
    return "#" + "".join(f"{(x + y) // 2:02x}" for x, y in pairs)


def test_small_orange_text_passes_wcag_aa_on_white():
    """links, 'forgot password?', active nav: all small text in the accent."""
    assert _contrast(_token("accent"), "#ffffff") >= 4.5
    assert _contrast(_token("accent"), _token("accent-soft")) >= 4.5


def test_large_orange_text_passes_the_large_text_bar():
    """the 'back' in 'welcome back' and the hero emphasis are 40px and up."""
    assert _contrast(_token("accent-strong"), "#ffffff") >= 3.0


def test_the_button_label_area_passes_wcag_aa():
    """the mockup's light-orange button is 2.8:1 under white text. the label sits
    in the middle of the gradient, so the middle is what has to pass, and no
    part of the button may drop below 3:1."""
    stops = re.search(r"--btn-gradient:\s*linear-gradient\(90deg,\s*(#[0-9a-f]{6}),\s*(#[0-9a-f]{6})\)", CSS)
    light, dark = stops.group(1), stops.group(2)
    assert _contrast("#ffffff", _mix(light, dark)) >= 4.5
    assert _contrast("#ffffff", light) >= 3.0


def test_the_bright_orange_is_only_used_for_fills_never_small_text():
    """--accent-bright is the logo and the big planes. as small text it is 2.8:1."""
    text_uses = re.findall(r"(?<![-\w])color:\s*var\(--accent-bright\)", CSS)
    assert text_uses == []


def test_the_stylesheet_is_safe_to_include_through_jinja():
    """it is pulled into every page by {% include %}, so it must not contain
    template delimiters."""
    for delimiter in ("{{", "{%", "{#"):
        assert delimiter not in CSS, delimiter


def test_every_page_gets_the_logo_from_one_place():
    """the wordmark is the mark plus the word, in one include, so a rename or a
    redraw is one file. no page carries its own copy of the old 'affled' trick."""
    for name in ("base.html", "login.html", "invite.html", "recovery.html",
                 "onboarding.html", "auth_callback.html"):
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        assert 'include "brand-logo.html"' in text, name
        assert '<span aria-hidden="true">affled</span>' not in text, name
    assert "Waffled" in (TEMPLATES / "brand-logo.html").read_text(encoding="utf-8")


def test_the_logo_and_favicon_use_the_same_three_piece_mark():
    mark = (TEMPLATES / "brand-mark.html").read_text(encoding="utf-8")
    assert mark.count("<polygon") == 3
    assert "#f97316" in mark
    # flat fill, no gradient ids: the mark appears twice on the home page
    # (header and hero) and duplicate ids are invalid html.
    assert "id=" not in mark
    assert "svg+xml" in (TEMPLATES / "brand-head.html").read_text(encoding="utf-8")


def test_the_sign_in_page_is_labelled_and_never_builds_markup_from_strings():
    page = (TEMPLATES / "login.html").read_text(encoding="utf-8")
    # visible labels tied to their inputs, and a named control for the eye.
    assert 'for="email"' in page and 'for="password"' in page
    assert 'aria-label="show password"' in page
    assert 'role="alert"' in page
    # this codebase has already shipped one xss through innerHTML.
    assert not re.search(r"innerHTML\s*=", page)
    # what the auth tests rely on stays: one script, google, password grant.
    assert page.count("<script") == 1
    assert "continue with google" in page and "grant_type=password" in page


def test_the_sign_in_layout_has_one_tagline_and_the_planes_come_from_the_shared_css():
    page = (TEMPLATES / "login.html").read_text(encoding="utf-8")
    assert page.count('class="auth-tagline"') == 1
    assert ".auth-page::before" in CSS and "data:image/svg+xml" in CSS


def test_the_hero_glow_is_hidden_on_narrow_screens():
    """a 330px logo beside the headline would crowd a phone."""
    assert re.search(r"@media\(max-width:900px\)\s*\{[^}]*\.hero-mark\s*\{\s*display:none", CSS)
