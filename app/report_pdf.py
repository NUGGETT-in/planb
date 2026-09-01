"""
turns report.py's self-contained html into an actual pdf file, for the
"download pdf" button on /audit-report.

headless chromium (via playwright) renders the same engine a browser's own
print-to-pdf would, so the flexbox card row and severity badges come out
exactly as they look on screen - a pure-python html-to-pdf renderer would
have to reinterpret that css itself and typically cannot.

nothing here is on any check path: this is presentation of an already-
assembled audit, produced after the fact from what render_report returns.
"""

from playwright.sync_api import sync_playwright


def html_to_pdf(html: str) -> bytes:
    """one self-contained html document -> pdf bytes.

    prefer_css_page_size honours the @page { size: A4; margin: 18mm } rule
    already in report.py's stylesheet, so the paper size and margins are
    defined once, in the css, not duplicated here."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            return page.pdf(print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()
