"""Website Import Service with strict SSRF protection, multi-page crawling, and Markdown export."""

import asyncio
import html.parser
import ipaddress
import os
import re
import socket
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse

import httpx

from app.core.exceptions import BadRequestException
from app.core.logging import logger

UPLOAD_ROOT = os.path.abspath(os.path.join(os.getcwd(), "uploads"))

HIGH_PRIORITY_KEYWORDS = (
    "service",
    "pricing",
    "price",
    "package",
    "plan",
    "solution",
    "product",
    "treatment",
    "course",
    "feature",
    "about",
    "faq",
    "contact",
    "offer",
    "portfolio",
)

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".rar",
    ".css", ".js", ".json", ".xml", ".woff", ".woff2", ".mp4", ".mp3",
)

SKIP_PATH_KEYWORDS = (
    "/wp-login", "/wp-admin", "/cart", "/checkout", "/my-account",
    "/privacy-policy", "/terms-of-service", "/terms-and-conditions",
    "/cookie-policy", "/feed", "/tag/", "/author/",
)


@dataclass
class CrawledPage:
    url: str
    title: str
    markdown: str


class HTMLTextExtractor(html.parser.HTMLParser):
    """Clean text extractor that ignores scripts, styles, forms, and headers/footers."""

    def __init__(self) -> None:
        super().__init__()
        self._pieces: list[str] = []
        self._ignore = False
        self._ignore_tags = {"script", "style", "noscript", "svg", "header", "footer", "nav", "aside"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self._ignore_tags:
            self._ignore = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._ignore_tags:
            self._ignore = False

    def handle_data(self, data: str) -> None:
        if not self._ignore:
            text = data.strip()
            if text:
                self._pieces.append(text)

    def get_text(self) -> str:
        raw = " ".join(self._pieces)
        return re.sub(r"\s+", " ", raw).strip()


class HTMLMarkdownAndLinkExtractor(html.parser.HTMLParser):
    """Extracts clean structured Markdown AND discovers internal links across the entire page."""

    def __init__(self) -> None:
        super().__init__()
        self._lines: list[str] = []
        self._current_line: list[str] = []
        self._ignore_depth = 0
        self._ignore_tags = {"script", "style", "noscript", "svg", "footer", "form"}
        self._heading_prefix: str | None = None
        self._in_li = False
        self.links: list[str] = []

    def _flush_line(self) -> None:
        text = re.sub(r"\s+", " ", " ".join(self._current_line)).strip()
        if text:
            if self._heading_prefix:
                self._lines.append(f"\n{self._heading_prefix} {text}")
            elif self._in_li:
                self._lines.append(f"- {text}")
            else:
                self._lines.append(text)
        self._current_line = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "a":
            for k, v in attrs:
                if k.lower() == "href" and v:
                    self.links.append(v.strip())

        if t in self._ignore_tags:
            self._ignore_depth += 1
            return

        if self._ignore_depth > 0:
            return

        if t in ("h1", "h2", "h3", "h4"):
            self._flush_line()
            level = {"h1": "#", "h2": "##", "h3": "###", "h4": "####"}[t]
            self._heading_prefix = level
        elif t == "li":
            self._flush_line()
            self._in_li = True
        elif t in ("p", "div", "section", "article", "tr", "br"):
            self._flush_line()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._ignore_tags:
            if self._ignore_depth > 0:
                self._ignore_depth -= 1
            return

        if self._ignore_depth > 0:
            return

        if t in ("h1", "h2", "h3", "h4"):
            self._flush_line()
            self._heading_prefix = None
        elif t == "li":
            self._flush_line()
            self._in_li = False
        elif t in ("p", "section", "article", "tr"):
            self._flush_line()

    def handle_data(self, data: str) -> None:
        if self._ignore_depth == 0:
            cleaned = data.strip()
            if cleaned:
                self._current_line.append(cleaned)

    def get_markdown(self) -> str:
        self._flush_line()
        # Deduplicate consecutive identical lines and collapse excessive blank lines
        deduped: list[str] = []
        for line in self._lines:
            if not deduped or deduped[-1] != line:
                deduped.append(line)
        return re.sub(r"\n{3,}", "\n\n", "\n".join(deduped)).strip()


class WebsiteImportService:
    """Safely crawls public customer websites and compiles structured Markdown knowledge."""

    @classmethod
    def validate_public_url(cls, url: str) -> str:
        """Validate that the URL is public HTTP/HTTPS and protect against SSRF."""
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            raise BadRequestException("Only http:// and https:// URLs are supported.")

        hostname = parsed.hostname
        if not hostname:
            raise BadRequestException("Invalid URL: missing hostname.")

        if hostname.lower() in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            raise BadRequestException("Cannot import local or loopback addresses.")

        try:
            addr_info = socket.getaddrinfo(hostname, None)
            for item in addr_info:
                ip_str = item[4][0]
                ip_obj = ipaddress.ip_address(ip_str)
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                    raise BadRequestException(f"Access to private IP address '{ip_str}' is forbidden.")
        except socket.gaierror:
            raise BadRequestException(f"Could not resolve hostname '{hostname}'.")

        return url.strip()

    @staticmethod
    def _normalize_internal_url(base_url: str, href: str, root_host: str) -> str | None:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            return None
        joined = urljoin(base_url, href)
        parsed = urlparse(joined)
        if parsed.scheme not in ("http", "https"):
            return None

        host = (parsed.hostname or "").lower()
        clean_root = root_host.lower().removeprefix("www.")
        clean_host = host.removeprefix("www.")
        if clean_host != clean_root:
            return None

        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
            return None
        if any(skip in path_lower for skip in SKIP_PATH_KEYWORDS):
            return None

        normalized = f"{parsed.scheme}://{parsed.netloc}{parsed.path or '/'}"
        if normalized.endswith("/") and len(parsed.path) > 1:
            normalized = normalized.rstrip("/")
        return normalized

    @staticmethod
    def _link_priority(url: str) -> int:
        lower = url.lower()
        for idx, kw in enumerate(HIGH_PRIORITY_KEYWORDS):
            if kw in lower:
                return idx
        return 100 + len(url)

    @classmethod
    async def fetch_and_extract(cls, url: str) -> tuple[str, str]:
        """Single-page fetch & clean text extraction (kept for compatibility)."""
        valid_url = cls.validate_public_url(url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 LeadFlowAI-Bot/1.0"
        }

        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, max_redirects=3) as client:
                res = await client.get(valid_url, headers=headers)
                if res.status_code != 200:
                    raise BadRequestException(f"Website returned HTTP {res.status_code}.")

                if len(res.content) > 2 * 1024 * 1024:
                    raise BadRequestException("Website content exceeds maximum 2MB limit.")

                html_content = res.text

            title_match = re.search(r"<title[^>]*>(.*?)</title>", html_content, re.IGNORECASE | re.DOTALL)
            title = title_match.group(1).strip() if title_match else valid_url

            extractor = HTMLTextExtractor()
            extractor.feed(html_content)
            clean_text = extractor.get_text()

            if len(clean_text) > 25000:
                clean_text = clean_text[:25000] + "\n...[truncated]"

            return title, clean_text

        except httpx.RequestError as exc:
            logger.error("Failed to fetch website %s: %s", valid_url, exc)
            raise BadRequestException(f"Failed to reach website: {str(exc)}")

    @classmethod
    async def _fetch_page_markdown(
        cls,
        client: httpx.AsyncClient,
        url: str,
        root_host: str,
    ) -> tuple[CrawledPage | None, list[str]]:
        try:
            res = await client.get(url)
            if res.status_code != 200:
                return None, []
            content_type = res.headers.get("content-type", "").lower()
            if "html" not in content_type and "text" not in content_type:
                return None, []
            if len(res.content) > 2 * 1024 * 1024:
                return None, []

            html_content = res.text
            title_match = re.search(r"<title[^>]*>(.*?)</title>", html_content, re.IGNORECASE | re.DOTALL)
            title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else url

            extractor = HTMLMarkdownAndLinkExtractor()
            extractor.feed(html_content)
            md = extractor.get_markdown()
            if len(md) > 12000:
                md = md[:12000] + "\n...[page truncated]"

            discovered: list[str] = []
            for href in extractor.links:
                norm = cls._normalize_internal_url(str(res.url), href, root_host)
                if norm and norm not in discovered:
                    discovered.append(norm)

            return CrawledPage(url=url, title=title, markdown=md), discovered
        except Exception as exc:
            logger.debug("Skipping page %s during crawl: %s", url, exc)
            return None, []

    @classmethod
    async def crawl_and_compile_markdown(
        cls,
        url: str,
        organization_id: uuid.UUID,
        max_pages: int = 10,
        max_depth: int = 2,
    ) -> tuple[str, str, list[CrawledPage], str, str]:
        """Crawl root URL + discovered internal pages (services, pricing, detail pages) and compile a .md file.

        Returns:
            (root_title, compiled_markdown, crawled_pages, saved_md_path, md_filename)
        """
        valid_url = cls.validate_public_url(url)
        parsed_root = urlparse(valid_url)
        root_host = parsed_root.hostname or ""
        root_norm = cls._normalize_internal_url(valid_url, valid_url, root_host) or valid_url

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 LeadFlowAI-Bot/1.0"
        }

        visited: set[str] = set()
        queue: list[tuple[str, int]] = [(root_norm, 0)]
        crawled_pages: list[CrawledPage] = []

        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, max_redirects=3, headers=headers) as client:
            while queue and len(crawled_pages) < max_pages:
                # Pick highest-priority URL at shallowest/best score
                queue.sort(key=lambda item: (item[1], cls._link_priority(item[0])))
                current_url, depth = queue.pop(0)
                if current_url in visited:
                    continue
                visited.add(current_url)

                page, discovered_links = await cls._fetch_page_markdown(client, current_url, root_host)
                if page and page.markdown:
                    crawled_pages.append(page)
                elif current_url == root_norm:
                    raise BadRequestException("Could not extract content from the root website URL.")

                if depth < max_depth:
                    for link in discovered_links:
                        if link not in visited and all(q[0] != link for q in queue):
                            queue.append((link, depth + 1))

                # Small polite yield between pages
                await asyncio.sleep(0.05)

        if not crawled_pages:
            raise BadRequestException("No readable content was found on the website.")

        root_title = crawled_pages[0].title or root_host

        # Compile structured Markdown document
        md_sections = [
            f"# {root_title}",
            f"- **Website:** {valid_url}",
            f"- **Pages Crawled:** {len(crawled_pages)}",
            f"- **Generated At:** {datetime.now(UTC).isoformat()}",
            "",
            "---",
            "",
        ]
        for idx, p in enumerate(crawled_pages, start=1):
            md_sections.append(f"## {idx}. {p.title}")
            md_sections.append(f"**Source URL:** {p.url}\n")
            md_sections.append(p.markdown)
            md_sections.append("\n---\n")

        compiled_md = "\n".join(md_sections).strip()
        if len(compiled_md) > 200000:
            compiled_md = compiled_md[:200000] + "\n\n...[compiled markdown truncated]"

        # Save .md file in tenant-scoped uploads/{org_id}/
        org_dir = os.path.join(UPLOAD_ROOT, str(organization_id))
        os.makedirs(org_dir, exist_ok=True)
        safe_host = re.sub(r"[^a-zA-Z0-9_-]", "-", root_host.removeprefix("www.")).strip("-") or "website"
        md_filename = f"{safe_host}-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.md"
        saved_path = os.path.join(org_dir, md_filename)
        with open(saved_path, "w", encoding="utf-8") as f:
            f.write(compiled_md)

        return root_title, compiled_md, crawled_pages, saved_path, md_filename
