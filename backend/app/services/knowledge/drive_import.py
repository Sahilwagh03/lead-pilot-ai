"""Google Drive & Portfolio Link Import Service with per-item video/file link extraction."""

import html
import json
import re
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import logger
from app.schemas.playbook import PortfolioSampleItem, PortfolioWorkItem
from app.services.knowledge.website_import import HTMLTextExtractor, WebsiteImportService


class DriveImportService:
    """Fetches public Google Drive folders, Google Docs/Sheets, or portfolio URLs and extracts each video/file link & info."""

    _FOLDER_RE = re.compile(r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|folderview\?id=)([a-zA-Z0-9_-]+)")
    _FILE_RE = re.compile(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)")
    _DOC_RE = re.compile(r"docs\.google\.com/document/d/([a-zA-Z0-9_-]+)")
    _SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)")

    @staticmethod
    def _infer_item_type(name: str, href: str, context_html: str = "") -> str:
        lower_name = name.lower()
        lower_ctx = context_html.lower()
        if "/folders/" in href or "folder" in lower_ctx and "video" not in lower_name:
            if any(ext in lower_name for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm", "reel", "video", "ugc", "ad")):
                return "video"
            return "folder"
        if any(ext in lower_name for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")) or "video" in lower_ctx:
            return "video"
        if any(ext in lower_name for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif")) or "image" in lower_ctx:
            return "image"
        if any(ext in lower_name for ext in (".pdf", ".doc", ".docx", ".ppt", ".pptx")) or "docs.google.com" in href:
            return "document"
        return "file"

    @classmethod
    def _parse_embedded_folder_html(cls, body: str) -> tuple[str, list[PortfolioSampleItem]]:
        """Parse Google Drive embeddedfolderview HTML into (folder_title, list[PortfolioSampleItem])."""
        title_match = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
        folder_title = ""
        if title_match:
            folder_title = html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip()

        items: list[PortfolioSampleItem] = []
        seen_urls: set[str] = set()

        # Primary pattern: flip-entry blocks (contains both link + flip-entry-title + icon)
        entry_blocks = re.findall(
            r'(<div[^>]+class="[^"]*flip-entry[^"]*"[^>]*>.*?</div>\s*</div>)',
            body,
            re.IGNORECASE | re.DOTALL,
        )
        for block in entry_blocks:
            href_m = re.search(r'href="(https://(?:drive|docs)\.google\.com/[^"]+)"', block, re.IGNORECASE)
            title_m = re.search(r'class="flip-entry-title"[^>]*>(.*?)</div>', block, re.IGNORECASE | re.DOTALL)
            if not href_m:
                # Try entry-<ID> fallback
                id_m = re.search(r'id="entry-([a-zA-Z0-9_-]+)"', block)
                href = f"https://drive.google.com/file/d/{id_m.group(1)}/view" if id_m else ""
            else:
                href = html.unescape(href_m.group(1)).split("?usp=")[0].strip()

            name = html.unescape(re.sub(r"<[^>]+>", "", title_m.group(1))).strip() if title_m else ""
            if href and name and href not in seen_urls:
                seen_urls.add(href)
                items.append(
                    PortfolioSampleItem(
                        name=name[:255],
                        url=href[:1000],
                        item_type=cls._infer_item_type(name, href, block),
                    )
                )

        # Fallback pattern: anchor tags pointing to Google Drive files/folders
        if not items:
            for href_raw, inner in re.findall(
                r'<a[^>]+href="(https://(?:drive|docs)\.google\.com/[^"]+)"[^>]*>(.*?)</a>',
                body,
                re.IGNORECASE | re.DOTALL,
            ):
                href = html.unescape(href_raw).split("?usp=")[0].strip()
                name = html.unescape(re.sub(r"<[^>]+>", "", inner)).strip()
                if href and name and len(name) > 1 and href not in seen_urls:
                    seen_urls.add(href)
                    items.append(
                        PortfolioSampleItem(
                            name=name[:255],
                            url=href[:1000],
                            item_type=cls._infer_item_type(name, href),
                        )
                    )

        return folder_title, items

    @classmethod
    async def process_portfolio_link(
        cls,
        url: str,
        title: str | None = None,
        service_name: str | None = None,
        notes: str | None = None,
    ) -> tuple[PortfolioWorkItem, str, dict[str, Any]]:
        """Inspect a Google Drive or portfolio URL, extract each video/file link & info, and return (PortfolioWorkItem, markdown, meta)."""
        valid_url = WebsiteImportService.validate_public_url(url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

        discovered_title = title or ""
        discovered_samples: list[PortfolioSampleItem] = []
        raw_text = ""
        kind = "portfolio_link"

        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, max_redirects=4, headers=headers) as client:
                folder_match = cls._FOLDER_RE.search(valid_url)
                doc_match = cls._DOC_RE.search(valid_url)
                sheet_match = cls._SHEET_RE.search(valid_url)
                file_match = cls._FILE_RE.search(valid_url)

                if folder_match:
                    kind = "google_drive_folder"
                    folder_id = folder_match.group(1)
                    embed_url = f"https://drive.google.com/embeddedfolderview?id={folder_id}#list"
                    res = await client.get(embed_url)
                    if res.status_code == 200:
                        f_title, top_items = cls._parse_embedded_folder_html(res.text)
                        if f_title and not discovered_title:
                            discovered_title = f_title
                        discovered_samples.extend(top_items)

                        # Shallow 1-level scan of up to 3 subfolders to pull nested videos/files
                        subfolders = [it for it in top_items if it.item_type == "folder"][:3]
                        seen_urls = {it.url for it in discovered_samples}
                        for sf in subfolders:
                            sf_match = cls._FOLDER_RE.search(sf.url)
                            if not sf_match:
                                continue
                            sf_res = await client.get(
                                f"https://drive.google.com/embeddedfolderview?id={sf_match.group(1)}#list"
                            )
                            if sf_res.status_code == 200:
                                _, child_items = cls._parse_embedded_folder_html(sf_res.text)
                                for ch in child_items:
                                    if ch.url not in seen_urls:
                                        seen_urls.add(ch.url)
                                        ch.notes = f"In folder: {sf.name}"
                                        discovered_samples.append(ch)

                        raw_text = "\n".join(
                            f"- [{it.item_type or 'file'}] {it.name} -> {it.url}"
                            + (f" ({it.notes})" if it.notes else "")
                            for it in discovered_samples[:40]
                        )

                    if not raw_text:
                        res_main = await client.get(valid_url)
                        if res_main.status_code == 200:
                            t_match = re.search(r"<title[^>]*>(.*?)</title>", res_main.text, re.IGNORECASE | re.DOTALL)
                            if t_match and not discovered_title:
                                discovered_title = html.unescape(re.sub(r"\s+", " ", t_match.group(1))).replace(" - Google Drive", "").strip()
                elif doc_match:
                    kind = "google_doc"
                    doc_id = doc_match.group(1)
                    exp_res = await client.get(f"https://docs.google.com/document/d/{doc_id}/export?format=txt")
                    if exp_res.status_code == 200 and "html" not in exp_res.headers.get("content-type", "").lower():
                        raw_text = exp_res.text.strip()[:15000]
                elif sheet_match:
                    kind = "google_sheet"
                    sheet_id = sheet_match.group(1)
                    exp_res = await client.get(f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv")
                    if exp_res.status_code == 200 and "html" not in exp_res.headers.get("content-type", "").lower():
                        raw_text = exp_res.text.strip()[:15000]
                else:
                    if file_match:
                        kind = "google_drive_file"
                    res = await client.get(valid_url)
                    if res.status_code == 200 and "html" in res.headers.get("content-type", "").lower():
                        t_match = re.search(r"<title[^>]*>(.*?)</title>", res.text, re.IGNORECASE | re.DOTALL)
                        if t_match and not discovered_title:
                            discovered_title = html.unescape(re.sub(r"\s+", " ", t_match.group(1))).replace(" - Google Drive", "").strip()
                        extractor = HTMLTextExtractor()
                        extractor.feed(res.text)
                        raw_text = extractor.get_text()[:15000]
                        discovered_samples.append(
                            PortfolioSampleItem(
                                name=discovered_title or "Work Sample",
                                url=valid_url,
                                item_type=cls._infer_item_type(discovered_title, valid_url),
                            )
                        )
        except Exception as exc:
            logger.warning("Could not fetch portfolio URL %s directly: %s", valid_url, exc)

        resolved_title = (title or discovered_title or service_name or "Portfolio & Past Work").strip()[:255]
        if len(resolved_title) < 2:
            resolved_title = "Portfolio & Past Work"

        summary_text = (notes or "").strip()
        sample_items = discovered_samples[:30]
        highlights = [it.name for it in sample_items[:15]]

        if (raw_text or notes) and settings.GEMINI_API_KEY != "mock_gemini_api_key":
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=settings.GEMINI_API_KEY)
                items_json = json.dumps([it.model_dump() for it in sample_items], ensure_ascii=False)
                prompt = f"""Organize this business portfolio / Google Drive showcase into a structured PortfolioWorkItem so a WhatsApp AI assistant can share the overall folder OR individual video/file links when a customer asks to see work samples.

Title hint: {resolved_title}
Related Service: {service_name or "General"}
Main Drive/Portfolio URL: {valid_url}
Owner notes: {notes or "None"}

=== DISCOVERED DRIVE ITEMS (keep exact URLs!) ===
{items_json}
==================================================

=== RAW EXTRACTED CONTENT ===
{raw_text[:10000] or "Use discovered Drive items and notes."}
=============================

Instructions:
- title: clean portfolio title
- service_name: matching service category if clear
- drive_url: "{valid_url}"
- summary: 1-2 sentence client-facing summary of the work samples
- highlights: up to 10 key sample names
- items: preserve EVERY discovered item with its EXACT `url`, clean `name`, `item_type` ("video" | "image" | "document" | "folder" | "file"), and a concise 3-8 word client-facing `notes` description inferred from its filename/folder."""

                resp = await client.aio.models.generate_content(
                    model=settings.GEMINI_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=PortfolioWorkItem,
                        temperature=0.1,
                        max_output_tokens=4096,
                    ),
                )
                item = PortfolioWorkItem.model_validate_json(resp.text or "{}")
                item.drive_url = valid_url
                if title:
                    item.title = title.strip()[:255]
                if service_name and not item.service_name:
                    item.service_name = service_name.strip()
                if not item.items and sample_items:
                    item.items = sample_items
                if not item.highlights and highlights:
                    item.highlights = highlights
            except Exception as exc:
                logger.warning("Gemini summary failed for portfolio URL %s: %s", valid_url, exc)
                item = PortfolioWorkItem(
                    title=resolved_title,
                    service_name=service_name,
                    drive_url=valid_url,
                    summary=summary_text or f"Work samples & portfolio available at {valid_url}.",
                    highlights=highlights,
                    items=sample_items,
                )
        else:
            item = PortfolioWorkItem(
                title=resolved_title,
                service_name=service_name,
                drive_url=valid_url,
                summary=summary_text or f"Work samples & portfolio available at {valid_url}.",
                highlights=highlights,
                items=sample_items,
            )

        compiled_md = "\n".join(
            [
                f"# {item.title}",
                f"- **Main Link:** {item.drive_url}",
                f"- **Service:** {item.service_name or 'General'}",
                f"- **Summary:** {item.summary or ''}",
                "",
                "## Discovered Videos & Files",
                *(
                    f"- [{s.item_type or 'file'}] **{s.name}**: {s.url}"
                    + (f" — {s.notes}" if s.notes else "")
                    for s in item.items
                ),
            ]
        ).strip()

        meta = {
            "kind": kind,
            "items_count": len(item.items),
            "drive_url": valid_url,
        }
        return item, compiled_md, meta
