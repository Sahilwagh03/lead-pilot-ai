"""AI Onboarding Assistant: Extracts structured Playbook configuration from natural language business descriptions."""

import asyncio
import json
import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.logging import logger
from app.schemas.knowledge_import import PlainLanguageExtractResponse
from app.schemas.playbook import PlaybookDraftUpdate, ServicePricingItem


class _VerifiedServicesResult(BaseModel):
    services_and_pricing: list[ServicePricingItem] = Field(default_factory=list)
    target_customers: str | None = None


class OnboardingAssistantService:
    """Uses Gemini AI to transform conversational business descriptions into structured playbook drafts."""

    @classmethod
    async def extract_playbook_draft(cls, description: str, mock_mode: bool = False) -> PlainLanguageExtractResponse:
        """Convert natural language description into structured PlaybookDraftUpdate for client review."""
        if mock_mode or settings.GEMINI_API_KEY == "mock_gemini_api_key":
            draft = PlaybookDraftUpdate(
                company_profile={
                    "business_name": "Extracted Business",
                    "industry": "Professional Services",
                    "description": description[:100],
                },
                services_and_pricing=[
                    {"name": "Standard Consultation", "starting_price": 1000, "currency": "INR"}
                ],
                qualification_config={
                    "target_fields": [
                        {"name": "service", "type": "TEXT", "required": True},
                        {"name": "budget", "type": "CURRENCY", "required": True},
                    ],
                    "max_questions_per_message": 1,
                },
                additional_knowledge=description,
            )
            return PlainLanguageExtractResponse(
                raw_input=description,
                suggested_draft=draft,
                confidence=0.85,
                notes=["Draft automatically generated from description. Review before publishing."],
            )

        prompt = f"""You are the LeadFlow AI Onboarding Specialist.
A business owner has described their business in natural language:

=== BUSINESS DESCRIPTION ===
{description}
============================

Extract this into a structured Playbook configuration:
1. company_profile: business_name, industry, description, operating_hours, locations, target_customers.
2. services_and_pricing: list of services with name, description, starting_price (number), currency, conditions.
3. communication_config: assistant_name, tone, language_preferences.
4. qualification_config: target_fields (list of fields the AI should ask for: name, type, prompt) and max_questions_per_message (1-3).
5. business_policies: list of common policies or terms (topic, policy).
6. handoff_config: triggers (when human should intervene) and handoff_message.
7. additional_knowledge: any remaining unclassified details.

CRITICAL RULES:
- Never invent pricing or policies not mentioned or clearly implied in the text.
- If a field is unknown, leave it null or empty.
"""

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            resp = await client.aio.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=PlaybookDraftUpdate,
                    temperature=0.2,
                    max_output_tokens=1500,
                ),
            )

            raw_text = resp.text or "{}"
            draft = PlaybookDraftUpdate.model_validate_json(raw_text)

            return PlainLanguageExtractResponse(
                raw_input=description,
                suggested_draft=draft,
                confidence=0.90,
                notes=["AI successfully parsed your business profile. Please review the services and pricing before publishing."],
            )

        except Exception as exc:
            logger.error("Failed to extract playbook from description: %s", exc)
            # Fallback to saving raw text in additional_knowledge
            fallback_draft = PlaybookDraftUpdate(
                company_profile={"business_name": "My Business", "description": description[:120]},
                additional_knowledge=description,
            )
            return PlainLanguageExtractResponse(
                raw_input=description,
                suggested_draft=fallback_draft,
                confidence=0.50,
                notes=[f"Automatic extraction encountered an issue: {str(exc)}. Saved raw text in additional knowledge."],
            )

    @classmethod
    async def extract_playbook_from_website_markdown(
        cls,
        compiled_md: str,
        website_url: str,
        root_title: str,
        mock_mode: bool = False,
    ) -> tuple[PlaybookDraftUpdate | None, list[str]]:
        """Extract structured Playbook sections (company, services, FAQs/policies, qualification) from crawled website Markdown."""
        if mock_mode or settings.GEMINI_API_KEY == "mock_gemini_api_key":
            draft = PlaybookDraftUpdate(
                company_profile={
                    "business_name": root_title[:120] or "Website Business",
                    "website": website_url,
                    "description": f"Imported from {website_url}",
                },
                services_and_pricing=[
                    {
                        "name": "Core Service",
                        "description": f"Service extracted from {website_url}",
                        "currency": "INR",
                    }
                ],
                business_policies=[
                    {
                        "topic": "General Inquiry",
                        "policy": f"Details imported from {website_url}.",
                    }
                ],
            )
            return draft, ["Mock extraction completed from crawled website Markdown."]

        # Split compiled markdown into page sections and batch (~20k chars each) so NO page or FAQ is truncated
        raw_sections = [s.strip() for s in compiled_md.split("\n---\n") if s.strip()]
        # Skip the top metadata summary block if followed by numbered page sections
        if len(raw_sections) > 1 and "**Pages Crawled:**" in raw_sections[0]:
            raw_sections = raw_sections[1:]
        if not raw_sections:
            raw_sections = [compiled_md]

        batches: list[str] = []
        current_batch: list[str] = []
        current_len = 0
        for sec in raw_sections:
            if current_batch and current_len + len(sec) > 20000:
                batches.append("\n\n---\n\n".join(current_batch))
                current_batch = [sec]
                current_len = len(sec)
            else:
                current_batch.append(sec)
                current_len += len(sec)
        if current_batch:
            batches.append("\n\n---\n\n".join(current_batch))

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            sem = asyncio.Semaphore(4)

            async def _extract_batch(batch_idx: int, batch_md: str) -> PlaybookDraftUpdate | None:
                prompt = f"""You are the LeadFlow AI Playbook Architect.
Extract EVERY service, FAQ, policy, and business detail from this crawled website batch (Batch {batch_idx + 1}/{len(batches)}).

Website URL: {website_url}
Website Title: {root_title}

=== CRAWLED WEBSITE PAGES ===
{batch_md}
=============================

Extract and structure into the exact Playbook schema:
1. company_profile:
   - business_name: official brand/company name (required, min 2 chars)
   - industry, description, website ("{website_url}"), operating_hours, locations, target_customers
2. services_and_pricing:
   - Extract ONLY distinct CORE services/offerings mentioned in these pages.
   - DO NOT create separate services for pricing tiers/plans (e.g., "Starter", "Basic", "Pro", "Growth", "Scale", "Single Location", "Multi-Location", "Map Pack Growth", "Pod", "Package") — instead, roll all tier prices & deliverables into their parent core service (`starting_price` = lowest tier price, `pricing_conditions` = tier breakdown).
   - name (min 2 chars), description, starting_price (number ONLY if explicitly stated, else null), currency (default "INR"), pricing_conditions, included_features, exclusions, additional_notes.
3. business_policies:
   - CRITICAL: Extract ALL FAQs (every Q&A pair — use the exact FAQ question as `topic` and the full answer as `policy`) AND all business/service policies found in these pages. Do NOT skip or summarize away any FAQ!
4. qualification_config:
   - target_fields (3-5 relevant lead qualification fields with name, type, required, prompt, options) and max_questions_per_message (1).
5. handoff_config:
   - triggers and handoff_message if relevant.
6. additional_knowledge:
   - Keep empty string "".

CRITICAL: Never invent prices or claims not in the text. Extract ALL FAQs from every page in this batch."""

                async with sem:
                    for attempt in range(2):
                        try:
                            resp = await client.aio.models.generate_content(
                                model=settings.GEMINI_MODEL,
                                contents=prompt,
                                config=types.GenerateContentConfig(
                                    response_mime_type="application/json",
                                    response_schema=PlaybookDraftUpdate,
                                    temperature=0.1,
                                    max_output_tokens=8192,
                                ),
                            )
                            raw_text = resp.text or "{}"
                            return PlaybookDraftUpdate.model_validate_json(raw_text)
                        except Exception as batch_exc:
                            if attempt == 0 and ("503" in str(batch_exc) or "429" in str(batch_exc) or "UNAVAILABLE" in str(batch_exc)):
                                await asyncio.sleep(1.5)
                                continue
                            logger.warning(
                                "Batch %d/%d extraction failed for %s: %s",
                                batch_idx + 1,
                                len(batches),
                                website_url,
                                batch_exc,
                            )
                            return None

            batch_results = await asyncio.gather(
                *[_extract_batch(i, b) for i, b in enumerate(batches)]
            )

            valid_results = [r for r in batch_results if r is not None]
            if not valid_results:
                return None, ["Structured AI extraction failed for all crawled page batches."]

            # Merge all batch results into one complete PlaybookDraftUpdate
            merged_cp: dict[str, Any] = {}
            merged_locs: list[str] = []
            seen_locs: set[str] = set()
            merged_services = []
            seen_services: set[str] = set()
            merged_policies = []
            seen_policies: set[str] = set()
            merged_qfields = []
            seen_qfields: set[str] = set()
            merged_triggers: list[str] = []
            seen_triggers: set[str] = set()
            handoff_msg: str | None = None

            for res in valid_results:
                if res.company_profile:
                    cp_dict = res.company_profile.model_dump(exclude_none=True)
                    for k in ("business_name", "industry", "description", "website", "operating_hours", "target_customers"):
                        if cp_dict.get(k) and not merged_cp.get(k):
                            merged_cp[k] = cp_dict[k]
                    for loc in cp_dict.get("locations") or []:
                        lc = str(loc).strip()
                        if lc and lc.lower() not in seen_locs:
                            seen_locs.add(lc.lower())
                            merged_locs.append(lc)

                for svc in res.services_and_pricing or []:
                    key = svc.name.strip().lower()
                    if key and key not in seen_services:
                        seen_services.add(key)
                        merged_services.append(svc)

                for pol in res.business_policies or []:
                    key = pol.topic.strip().lower()
                    if key and pol.policy.strip() and key not in seen_policies:
                        seen_policies.add(key)
                        merged_policies.append(pol)

                if res.qualification_config:
                    for qf in res.qualification_config.target_fields or []:
                        qkey = qf.name.strip().lower()
                        if qkey and qkey not in seen_qfields and len(merged_qfields) < 6:
                            seen_qfields.add(qkey)
                            merged_qfields.append(qf)

                if res.handoff_config:
                    for trig in res.handoff_config.triggers or []:
                        tc = trig.strip()
                        if tc and tc.lower() not in seen_triggers:
                            seen_triggers.add(tc.lower())
                            merged_triggers.append(tc)
                    if res.handoff_config.handoff_message and not handoff_msg:
                        handoff_msg = res.handoff_config.handoff_message

            if merged_locs:
                merged_cp["locations"] = merged_locs
            if "business_name" not in merged_cp or len(str(merged_cp["business_name"]).strip()) < 2:
                merged_cp["business_name"] = root_title[:120] or "My Business"

            # Stage 2: Consolidate & verify core services against crawled page structure
            page_urls = re.findall(r"\*\*Source URL:\*\*\s*(\S+)", compiled_md)
            if merged_services:
                verified_services, verified_target_customers = await cls._consolidate_and_verify_services(
                    client=client,
                    raw_services=merged_services,
                    page_urls=page_urls,
                    website_url=website_url,
                    root_title=root_title,
                )
                if verified_services:
                    merged_services = verified_services
                if verified_target_customers and not merged_cp.get("target_customers"):
                    merged_cp["target_customers"] = verified_target_customers

            combined = PlaybookDraftUpdate(
                company_profile=merged_cp,
                services_and_pricing=merged_services,
                business_policies=merged_policies,
                qualification_config=(
                    {"target_fields": merged_qfields, "max_questions_per_message": 1}
                    if merged_qfields
                    else None
                ),
                handoff_config=(
                    {
                        "triggers": merged_triggers,
                        "handoff_message": handoff_msg or "I will connect you with a specialist from our team right away.",
                    }
                    if merged_triggers
                    else None
                ),
                additional_knowledge="",
            )
            return combined, [
                f"Processed {len(valid_results)}/{len(batches)} page batch(es): verified {len(merged_services)} core service(s) and {len(merged_policies)} FAQ/policy item(s)."
            ]
        except Exception as exc:
            logger.error("Failed to extract playbook from website markdown (%s): %s", website_url, exc)
            return None, [f"Structured AI extraction failed: {str(exc)}"]

    @classmethod
    async def _consolidate_and_verify_services(
        cls,
        client: Any,
        raw_services: list[ServicePricingItem],
        page_urls: list[str],
        website_url: str,
        root_title: str,
    ) -> tuple[list[ServicePricingItem], str | None]:
        """Stage 2 verification: consolidate duplicates, roll pricing tiers/sub-features into parent services, and drop industry verticals."""
        from google.genai import types

        raw_json = json.dumps([s.model_dump() for s in raw_services], ensure_ascii=False)
        prompt = f"""You are auditing a raw list of {len(raw_services)} services extracted from {website_url} ({root_title}).
Crawled URLs: {json.dumps(page_urls)}

=== RAW EXTRACTED SERVICES ({len(raw_services)} items) ===
{raw_json}
====================================================

Your job is to verify and consolidate this list down to ONLY the genuine CORE SERVICES offered by the business:
1. MERGE DUPLICATES & NAMING VARIANTS:
   - e.g., "GMB and Local SEO" and "GMB & Local SEO" -> one service "GMB & Local SEO".
   - e.g., "Branding and Design" and "Branding & Design" -> one service "Branding & Design".
2. ROLL PRICING TIERS & PACKAGES INTO THEIR PARENT CORE SERVICE:
   - NEVER output pricing tiers, plans, pods, sprints, or packages as separate services (e.g., "Starter", "Growth Engine", "Scale Engine", "Market Leader", "Single Location Starter", "Map Pack Growth", "Multi-Location", "Growth Pod", "Scale Studio Pod", "Per-Asset Packs", "KOB Strategy & Shoot Sprint", "AI Creative Factory", "Hybrid Performance Engine", "Creator UGC Batch", "Growth Landing", "Multi-Page Growth Website", "Custom Web App").
   - Instead, roll them into their parent core service (e.g., "GMB & Local SEO", "Social Media Marketing", "Video Editing", "Content Strategy", "AI UGC", "Website Development"):
     * Set `starting_price` to the LOWEST numeric package price (if stated).
     * Summarize all tiers & prices in `pricing_conditions` or `additional_notes` (e.g. "Tiers: Starter ₹15,000/mo, Map Pack Growth ₹28,000/mo, Multi-Location custom").
     * Merge key deliverables into `included_features`.
3. ROLL SUB-FEATURES / CHANNELS INTO THEIR PARENT SERVICE:
   - NEVER output ad channels or sub-capabilities (e.g., "Search Advertising", "Display Advertising", "Social Media Advertising", "Remarketing & Retargeting", "Shopping & Performance Max", "Mobile Advertising", "Video Advertising") as separate services when they belong under "Meta & Google Ads" or "Performance Marketing". Put them inside `included_features` of the parent service.
4. REMOVE INDUSTRY VERTICALS / NICHES:
   - NEVER output target industries or case-study verticals (e.g., "Real Estate Marketing", "Fashion & Couture", "Food, Beverage & Cafe Marketing", "Restaurant & Hospitality Media") as services. Summarize those in `target_customers` instead.
5. VERIFY AGAINST THE CRAWLED `/services/*` PAGES:
   - Every item in `services_and_pricing` MUST be a genuine, non-overlapping core service (e.g. matching the main service offerings / `/services/*` pages), NEVER a pricing tier or plan name ("Single Location", "Map Pack Growth", "Multi-Location", "Starter", "Basic", "Pro", "Growth", "Scale", "Enterprise", "Pod", "Sprint", "Package").
   - Double-check before returning: if ANY item is a tier/plan/sub-feature of another service, merge it into its parent service and remove the standalone tier item."""

        try:
            resp = await client.aio.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_VerifiedServicesResult,
                    temperature=0.0,
                    max_output_tokens=8192,
                ),
            )
            verified = _VerifiedServicesResult.model_validate_json(resp.text or "{}")
            return verified.services_and_pricing, verified.target_customers
        except Exception as exc:
            logger.warning("Service verification pass failed for %s: %s", website_url, exc)
            return raw_services, None
