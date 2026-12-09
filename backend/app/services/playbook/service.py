"""Playbook business logic service handling draft management, validation, and publishing."""

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestException, NotFoundException
from app.models.business_playbook import (
    BusinessPlaybook,
    BusinessPlaybookVersion,
    PlaybookVersionStatus,
)
from app.models.organization import Organization
from app.repositories.playbook_repository import PlaybookRepository
from app.schemas.playbook import (
    BusinessPolicyItem,
    CompanyProfileSchema,
    PlaybookDraftUpdate,
    PortfolioWorkItem,
    QualificationFieldSchema,
    ServicePricingItem,
    ValidationResultResponse,
)


class PlaybookService:
    """Manages business playbook configuration, validation, and versioning."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = PlaybookRepository(session)

    async def get_or_initialize_playbook(self, organization_id: uuid.UUID) -> BusinessPlaybook:
        """Get or create the playbook for the organization."""
        return await self.repo.get_or_create_playbook(organization_id)

    async def get_active_playbook_version(self, organization_id: uuid.UUID) -> BusinessPlaybookVersion | None:
        """Fetch the currently active published playbook version."""
        pb = await self.repo.get_by_org_id(organization_id)
        if not pb:
            return None
        return await self.repo.get_active_version(pb.id)

    async def _sync_organization_from_profile(
        self,
        organization_id: uuid.UUID,
        company_profile: dict[str, Any] | None,
    ) -> None:
        """Keep Organization (name, industry, website) in sync with centralized company_profile."""
        if not company_profile:
            return
        org = await self.session.get(Organization, organization_id)
        if not org:
            return

        bname = str(company_profile.get("business_name") or "").strip()
        if bname and bname != "My Business":
            org.name = bname[:255]
        if "industry" in company_profile:
            ind = str(company_profile.get("industry") or "").strip()
            if ind:
                org.industry = ind[:120]
        if "website" in company_profile:
            web = str(company_profile.get("website") or "").strip()
            if web:
                org.website = web[:255]

    async def save_draft(
        self,
        organization_id: uuid.UUID,
        payload: PlaybookDraftUpdate,
        user_id: uuid.UUID | None = None,
    ) -> BusinessPlaybookVersion:
        """Update or create draft section values without altering live published behavior."""
        pb = await self.get_or_initialize_playbook(organization_id)
        update_dict = payload.model_dump(exclude_unset=True)
        draft = await self.repo.save_or_update_draft(
            playbook_id=pb.id,
            update_data=update_dict,
            user_id=user_id,
        )
        if "company_profile" in update_dict:
            await self._sync_organization_from_profile(organization_id, update_dict["company_profile"])
        await self.session.commit()
        await self.session.refresh(draft)
        return draft

    async def merge_extracted_into_draft(
        self,
        organization_id: uuid.UUID,
        extracted: PlaybookDraftUpdate | None,
        knowledge_section: tuple[str, str] | None = None,
        user_id: uuid.UUID | None = None,
        replace_services: bool = False,
        source_id: uuid.UUID | None = None,
    ) -> tuple[BusinessPlaybookVersion, dict[str, Any]]:
        """Smartly merge AI-extracted structured data & raw knowledge into the Playbook draft without clobbering existing setup."""
        pb = await self.get_or_initialize_playbook(organization_id)
        draft = await self.repo.save_or_update_draft(
            playbook_id=pb.id,
            update_data={},
            user_id=user_id,
        )

        update_data: dict[str, Any] = {}
        services_added = 0
        policies_added = 0
        company_profile_updated = False

        if extracted:
            # 1. Company Profile
            if extracted.company_profile:
                existing_cp = dict(draft.company_profile or {})
                ext_cp = extracted.company_profile.model_dump(exclude_none=True)

                existing_name = str(existing_cp.get("business_name") or "").strip()
                ext_name = str(ext_cp.get("business_name") or "").strip()
                if ext_name and (not existing_name or existing_name == "My Business"):
                    existing_cp["business_name"] = ext_name
                    company_profile_updated = True

                for key in ("industry", "description", "website", "target_customers"):
                    if ext_cp.get(key) and not str(existing_cp.get(key) or "").strip():
                        existing_cp[key] = ext_cp[key]
                        company_profile_updated = True

                if ext_cp.get("operating_hours") and (
                    not existing_cp.get("operating_hours")
                    or existing_cp.get("operating_hours") == "Mon-Sat 10:00 AM - 7:00 PM"
                ):
                    existing_cp["operating_hours"] = ext_cp["operating_hours"]

                existing_locs = [str(l).strip() for l in (existing_cp.get("locations") or []) if str(l).strip()]
                seen_locs = {l.lower() for l in existing_locs}
                for loc in ext_cp.get("locations") or []:
                    loc_clean = str(loc).strip()
                    if loc_clean and loc_clean.lower() not in seen_locs:
                        existing_locs.append(loc_clean)
                        seen_locs.add(loc_clean.lower())
                        company_profile_updated = True
                existing_cp["locations"] = existing_locs

                # Validate against CompanyProfileSchema
                if not existing_cp.get("business_name") or len(str(existing_cp["business_name"]).strip()) < 2:
                    existing_cp["business_name"] = "My Business"
                update_data["company_profile"] = CompanyProfileSchema(**existing_cp).model_dump()

            # 2. Services & Pricing (replace with verified website list or merge & deduplicate by name)
            if extracted.services_and_pricing:
                if replace_services:
                    merged_services = []
                    seen_names: dict[str, int] = {}
                else:
                    merged_services = list(draft.services_and_pricing or [])
                    seen_names = {
                        str(s.get("name") or "").strip().lower(): idx
                        for idx, s in enumerate(merged_services)
                        if isinstance(s, dict) and s.get("name")
                    }
                for item in extracted.services_and_pricing:
                    validated = ServicePricingItem(**item.model_dump()).model_dump()
                    key = validated["name"].strip().lower()
                    if key not in seen_names:
                        seen_names[key] = len(merged_services)
                        merged_services.append(validated)
                        services_added += 1
                update_data["services_and_pricing"] = merged_services

            # 2b. Portfolio & Past Work (merge/update by drive_url)
            if extracted.portfolio_items:
                merged_portfolio = list(draft.portfolio_items or [])
                seen_urls = {
                    str(w.get("drive_url") or "").strip().lower(): idx
                    for idx, w in enumerate(merged_portfolio)
                    if isinstance(w, dict) and w.get("drive_url")
                }
                for item in extracted.portfolio_items:
                    validated_work = PortfolioWorkItem(**item.model_dump()).model_dump()
                    u_key = validated_work["drive_url"].strip().lower()
                    if u_key in seen_urls:
                        merged_portfolio[seen_urls[u_key]] = validated_work
                    else:
                        seen_urls[u_key] = len(merged_portfolio)
                        merged_portfolio.append(validated_work)
                update_data["portfolio_items"] = merged_portfolio

            # 3. FAQs & Business Policies (merge & deduplicate by topic)
            if extracted.business_policies:
                merged_policies = list(draft.business_policies or [])
                seen_topics = {
                    str(p.get("topic") or "").strip().lower()
                    for p in merged_policies
                    if isinstance(p, dict) and p.get("topic")
                }
                for pol in extracted.business_policies:
                    topic_clean = pol.topic.strip()
                    policy_clean = pol.policy.strip()
                    if not topic_clean or not policy_clean:
                        continue
                    key = topic_clean.lower()
                    if key not in seen_topics:
                        seen_topics.add(key)
                        merged_policies.append(
                            BusinessPolicyItem(topic=topic_clean, policy=policy_clean).model_dump()
                        )
                        policies_added += 1
                update_data["business_policies"] = merged_policies

            # 4. Qualification Config (populate if empty or add missing fields)
            if extracted.qualification_config and extracted.qualification_config.target_fields:
                existing_qual = dict(draft.qualification_config or {})
                existing_fields = list(existing_qual.get("target_fields") or [])
                seen_fnames = {
                    str(f.get("name") or "").strip().lower()
                    for f in existing_fields
                    if isinstance(f, dict) and f.get("name")
                }
                for qf in extracted.qualification_config.target_fields:
                    q_dict = QualificationFieldSchema(**qf.model_dump()).model_dump()
                    q_key = q_dict["name"].strip().lower()
                    if q_key and q_key not in seen_fnames and len(existing_fields) < 6:
                        seen_fnames.add(q_key)
                        existing_fields.append(q_dict)
                existing_qual["target_fields"] = existing_fields
                if "max_questions_per_message" not in existing_qual:
                    existing_qual["max_questions_per_message"] = extracted.qualification_config.max_questions_per_message
                update_data["qualification_config"] = existing_qual

            # 5. Handoff Config (append unique triggers)
            if extracted.handoff_config and extracted.handoff_config.triggers:
                existing_handoff = dict(draft.handoff_config or {})
                triggers = list(existing_handoff.get("triggers") or [])
                seen_triggers = {str(t).strip().lower() for t in triggers if str(t).strip()}
                for trig in extracted.handoff_config.triggers:
                    t_clean = trig.strip()
                    if t_clean and t_clean.lower() not in seen_triggers:
                        seen_triggers.add(t_clean.lower())
                        triggers.append(t_clean)
                existing_handoff["triggers"] = triggers
                if not existing_handoff.get("handoff_message"):
                    existing_handoff["handoff_message"] = extracted.handoff_config.handoff_message
                update_data["handoff_config"] = existing_handoff

        # 6. Append/replace compiled Markdown in additional_knowledge if provided
        if knowledge_section:
            sec_title, sec_content = knowledge_section
            if source_id:
                # Wrap in source markers so the Copilot and prompt compiler can target this block
                section_block = (
                    f"<!-- source:{source_id} -->\n"
                    f"## {sec_title}\n{sec_content}\n"
                    f"<!-- /source:{source_id} -->"
                ).strip()
                current_knowledge = (draft.additional_knowledge or "").strip()
                import re as _re
                # Replace existing block for this source_id if present, otherwise append
                pattern = (
                    rf"<!-- source:{source_id} -->.*?<!-- /source:{source_id} -->"
                )
                if _re.search(pattern, current_knowledge, _re.DOTALL):
                    new_knowledge = _re.sub(pattern, section_block, current_knowledge, flags=_re.DOTALL)
                else:
                    new_knowledge = (
                        f"{current_knowledge}\n\n{section_block}".strip()
                        if current_knowledge
                        else section_block
                    )
                update_data["additional_knowledge"] = new_knowledge
            else:
                # Legacy path: no source_id, append by heading (deduplicated)
                section_block = f"## {sec_title}\n{sec_content}".strip()
                current_knowledge = (draft.additional_knowledge or "").strip()
                if section_block and section_block not in current_knowledge:
                    update_data["additional_knowledge"] = (
                        f"{current_knowledge}\n\n{section_block}".strip()
                        if current_knowledge
                        else section_block
                    )

        if update_data:
            draft = await self.repo.save_or_update_draft(
                playbook_id=pb.id,
                update_data=update_data,
                user_id=user_id,
            )
            if "company_profile" in update_data:
                await self._sync_organization_from_profile(organization_id, update_data["company_profile"])

        await self.session.commit()
        await self.session.refresh(draft)

        sync_summary = {
            "status": "completed" if extracted else "knowledge_only",
            "company_profile_updated": company_profile_updated,
            "services_added": services_added,
            "total_services": len(draft.services_and_pricing or []),
            "policies_added": policies_added,
            "total_policies": len(draft.business_policies or []),
        }
        return draft, sync_summary

    def validate_version_data(self, version: BusinessPlaybookVersion) -> ValidationResultResponse:
        """Validate whether a playbook version satisfies publishing requirements."""
        errors: list[str] = []
        warnings: list[str] = []

        # 1. Company Profile checks
        profile = version.company_profile or {}
        bname = profile.get("business_name", "").strip()
        if not bname or len(bname) < 2:
            errors.append("Company Profile: 'business_name' is required (minimum 2 characters).")

        if not profile.get("industry"):
            warnings.append("Company Profile: 'industry' is empty. Defining your industry improves AI accuracy.")

        # 2. Services & Pricing checks
        services = version.services_and_pricing or []
        if not services and not version.additional_knowledge:
            warnings.append("Services & Pricing: No services defined. Consider adding at least one service or raw knowledge text.")

        for idx, s in enumerate(services):
            sname = s.get("name", "").strip()
            if not sname:
                errors.append(f"Services #{idx+1}: Service name cannot be empty.")
            if s.get("starting_price") is not None and s.get("starting_price") < 0:
                errors.append(f"Services '{sname}': Starting price cannot be negative.")

        # 3. Qualification Config checks
        qual = version.qualification_config or {}
        max_q = qual.get("max_questions_per_message", 1)
        if max_q < 1 or max_q > 3:
            errors.append("Qualification Playbook: 'max_questions_per_message' must be between 1 and 3.")

        fields = qual.get("target_fields", [])
        field_names = set()
        for f in fields:
            fname = f.get("name", "").strip()
            if not fname:
                errors.append("Qualification Playbook: Target field name cannot be empty.")
            elif fname in field_names:
                errors.append(f"Qualification Playbook: Duplicate target field name '{fname}'.")
            field_names.add(fname)

        is_valid = len(errors) == 0
        return ValidationResultResponse(is_valid=is_valid, errors=errors, warnings=warnings)

    async def publish_playbook(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
        compiled_prompt: str | None = None,
    ) -> BusinessPlaybookVersion:
        """Validate draft and promote it to active published version."""
        pb = await self.get_or_initialize_playbook(organization_id)
        draft = await self.repo.get_draft_version(pb.id)
        if not draft:
            raise BadRequestException("No draft exists to publish. Make an update to create a draft first.")

        # Run validation
        val_res = self.validate_version_data(draft)
        if not val_res.is_valid:
            raise BadRequestException(f"Cannot publish playbook with errors: {'; '.join(val_res.errors)}")

        content_hash = hashlib.sha256(
            json.dumps({
                "profile": draft.company_profile,
                "services": draft.services_and_pricing,
                "portfolio": draft.portfolio_items,
                "comm": draft.communication_config,
                "qual": draft.qualification_config,
                "policies": draft.business_policies,
                "handoff": draft.handoff_config,
                "knowledge": draft.additional_knowledge,
            }, sort_keys=True).encode("utf-8")
        ).hexdigest()

        published = await self.repo.publish_draft(
            playbook_id=pb.id,
            compiled_prompt=compiled_prompt,
            content_hash=content_hash,
        )
        await self.session.commit()
        await self.session.refresh(published)
        return published

    async def rollback(
        self,
        organization_id: uuid.UUID,
        target_version_id: uuid.UUID,
    ) -> BusinessPlaybookVersion:
        """Roll back active playbook version to a previously published version."""
        pb = await self.repo.get_by_org_id(organization_id)
        if not pb:
            raise NotFoundException("Playbook not found")

        try:
            rolled_back = await self.repo.rollback_to_version(
                playbook_id=pb.id,
                target_version_id=target_version_id,
            )
        except ValueError as exc:
            raise BadRequestException(str(exc))

        await self.session.commit()
        await self.session.refresh(rolled_back)
        return rolled_back
