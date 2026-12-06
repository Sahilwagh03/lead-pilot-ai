"""Unit tests for Website SSRF protection and HTML text extraction."""

import pytest

from app.core.exceptions import BadRequestException
from app.services.knowledge.website_import import HTMLTextExtractor, WebsiteImportService


def test_html_text_extractor():
    sample_html = """
    <html>
      <head><title>Test Page</title></head>
      <body>
        <nav><a href="/">Home</a><a href="/pricing">Pricing</a></nav>
        <header><h1>Header Banner</h1></header>
        <main>
          <h2>Welcome to Acme Dental</h2>
          <p>We provide painless smile treatments and laser whitening.</p>
          <script>console.log("analytics");</script>
          <style>.hero { color: red; }</style>
        </main>
        <footer>Copyright 2026 Acme</footer>
      </body>
    </html>
    """
    extractor = HTMLTextExtractor()
    extractor.feed(sample_html)
    clean_text = extractor.get_text()

    assert "Welcome to Acme Dental" in clean_text
    assert "painless smile treatments" in clean_text
    # Ensure script, style, header, footer, and nav were cleanly stripped
    assert "analytics" not in clean_text
    assert "color: red" not in clean_text
    assert "Header Banner" not in clean_text
    assert "Copyright" not in clean_text


def test_ssrf_protection_blocks_local_and_private_ips():
    # Loopback
    with pytest.raises(BadRequestException) as exc:
        WebsiteImportService.validate_public_url("http://localhost:8000/internal")
    assert "local" in str(exc.value).lower() or "private" in str(exc.value).lower()

    # 127.0.0.1
    with pytest.raises(BadRequestException):
        WebsiteImportService.validate_public_url("http://127.0.0.1:5432/admin")

    # Invalid scheme (e.g. file://, ftp://)
    with pytest.raises(BadRequestException):
        WebsiteImportService.validate_public_url("file:///etc/passwd")

    # Valid public URL passes
    valid = WebsiteImportService.validate_public_url("https://example.com")
    assert valid == "https://example.com"
