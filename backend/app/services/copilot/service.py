"""Copilot service: LLM turn, proposal management, apply, undo."""

import copy
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.core.logging import logger
from app.models.audit_log import AuditLog
from app.models.business_playbook import BusinessPlaybookVersion, PlaybookVersionStatus
from app.models.copilot import CopilotProposal, CopilotSession, ProposalStatus
from app.models.base import utc_now
from app.repositories.playbook_repository import PlaybookRepository
from app.schemas.copilot import CopilotOp, CopilotTurn
from app.services.copilot.guardrails import check_safety, check_visibility
from app.services.copilot.patch_engine import apply_ops, is_no_op, validate_allow_list
from app.services.playbook.compiler import PromptCompilerService


MAX_SESSION_MESSAGES = 30
PREVIEW_RATE_LIMIT = 20  # per hour per org (not enforced in-process, relies on caller)


class CopilotService:
    """Manages copilot sessions, LLM turns, proposals, and playbook application."""

    def __init__(self, session: AsyncSession) -> None:
        self.db = session
        self.pb_repo = PlaybookRepository(session)

    # ── Sessions ─────────────────────────────────────────────────────────────

    async def create_session(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> CopilotSession:
        sess = CopilotSession(
            organization_id=organization_id,
            user_id=user_id,
            messages=[],
        )
        self.db.add(sess)
        await self.db.flush()
        return sess

    async def get_session(
        self,
        session_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> CopilotSession:
        result = await self.db.execute(
            select(CopilotSession).where(
                CopilotSession.id == session_id,
                CopilotSession.organization_id == organization_id,
            )
        )
        sess = result.scalar_one_or_none()
        if not sess:
            raise NotFoundException("Copilot session not found")
        return sess

    # ── Draft-block guard ────────────────────────────────────────────────────

    async def _check_no_draft(self, playbook_id: uuid.UUID) -> None:
        """Block Copilot changes (not questions) when a draft exists."""
        draft = await self.pb_repo.get_draft_version(playbook_id)
        if draft:
            raise BadRequestException(
                "You have unpublished changes in a draft (e.g. imported website knowledge). "
                "Review & publish or discard the draft to continue with Copilot edits."
            )

    # ── Active version snapshot ──────────────────────────────────────────────

    async def _get_active_snapshot(
        self,
        organization_id: uuid.UUID,
    ) -> tuple[BusinessPlaybookVersion, dict]:
        """Return (version, snapshot_dict). Raises if no active version."""
        pb = await self.pb_repo.get_or_create_playbook(organization_id)
        version = await self.pb_repo.get_active_version(pb.id)
        if not version:
            raise BadRequestException(
                "No published playbook found. Publish your playbook at least once before using the Copilot."
            )
        snapshot = {
            "company_profile": copy.deepcopy(version.company_profile),
            "services_and_pricing": copy.deepcopy(version.services_and_pricing),
            "portfolio_items": copy.deepcopy(version.portfolio_items),
            "communication_config": copy.deepcopy(version.communication_config),
            "qualification_config": copy.deepcopy(version.qualification_config),
            "business_policies": copy.deepcopy(version.business_policies),
            "handoff_config": copy.deepcopy(version.handoff_config),
            "additional_knowledge": version.additional_knowledge or "",
        }
        return version, snapshot

    # ── Section index for LLM context ───────────────────────────────────────

    @staticmethod
    def _build_section_index(additional_knowledge: str, has_structured: bool) -> list[dict]:
        """Build a compact index of sections in additional_knowledge."""
        import re
        limit = 3000 if has_structured else 6000
        sections = []
        for m in re.finditer(
            r"(?:<!-- source:([^>]+) -->\s*)?##? (.+?)(?=\n##?|\Z)",
            additional_knowledge,
            re.DOTALL,
        ):
            source_id = m.group(1)
            heading = m.group(2).strip().split("\n")[0]
            start = m.start()
            end = m.end()
            content_preview = m.group(0)[:200]
            sections.append({
                "source_id": source_id,
                "heading": heading,
                "size_chars": end - start,
                "visible": start < limit,
                "preview": content_preview,
            })
        return sections

    # ── LLM turn ─────────────────────────────────────────────────────────────

    async def chat_turn(
        self,
        session_id: uuid.UUID,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        user_message: str,
    ) -> tuple[CopilotTurn, CopilotProposal | None]:
        """Process one user message and return a CopilotTurn (and optionally a new proposal)."""
        sess = await self.get_session(session_id, organization_id)
        pb = await self.pb_repo.get_or_create_playbook(organization_id)
        active_version, snapshot = await self._get_active_snapshot(organization_id)
        has_structured = bool(snapshot.get("services_and_pricing")) or bool(snapshot.get("business_policies"))
        section_index = self._build_section_index(snapshot.get("additional_knowledge", ""), has_structured)

        # Build context for LLM
        context_summary = {
            "company_name": (snapshot.get("company_profile") or {}).get("business_name", ""),
            "services_count": len(snapshot.get("services_and_pricing") or []),
            "policies_count": len(snapshot.get("business_policies") or []),
            "section_index": section_index,
        }

        messages = list(sess.messages or [])
        messages.append({"role": "user", "content": user_message})

        turn = await self._call_llm(
            messages=messages,
            snapshot=snapshot,
            context_summary=context_summary,
        )

        # Append assistant reply
        messages.append({"role": "assistant", "content": turn.message})
        # Keep last 30 messages
        sess.messages = messages[-MAX_SESSION_MESSAGES:]
        sess.updated_at = utc_now()

        proposal: CopilotProposal | None = None

        if turn.kind == "proposal" and turn.ops:
            # Validate allow-list
            ops_dicts = [op.model_dump() for op in turn.ops]
            try:
                validate_allow_list(ops_dicts)
            except BadRequestException as exc:
                turn = CopilotTurn(
                    kind="answer",
                    message=f"I cannot make that change: {exc.detail}",
                )
                await self.db.commit()
                return turn, None

            # Safety check
            safety_violations = check_safety(ops_dicts)
            if safety_violations:
                turn = CopilotTurn(
                    kind="answer",
                    message="I cannot apply that change as it conflicts with safety guidelines.",
                )
                await self.db.commit()
                return turn, None

            # Draft block (only for proposals, not questions)
            try:
                await self._check_no_draft(pb.id)
            except BadRequestException as exc:
                turn = CopilotTurn(kind="answer", message=str(exc.detail))
                await self.db.commit()
                return turn, None

            # Apply ops to build after snapshot
            try:
                after_snapshot = apply_ops(snapshot, ops_dicts)
            except BadRequestException as exc:
                turn = CopilotTurn(kind="answer", message=f"Could not apply changes: {exc.detail}")
                await self.db.commit()
                return turn, None

            # No-op check
            if is_no_op(snapshot, after_snapshot):
                turn = CopilotTurn(kind="answer", message="That's already configured — no changes needed.")
                await self.db.commit()
                return turn, None

            # Visibility warnings
            warnings = check_visibility(
                ops_dicts,
                snapshot.get("additional_knowledge", ""),
                has_structured=has_structured,
            )

            # Supersede other pending proposals in this session
            await self.db.execute(
                update(CopilotProposal)
                .where(
                    CopilotProposal.session_id == session_id,
                    CopilotProposal.status == ProposalStatus.PENDING,
                )
                .values(status=ProposalStatus.SUPERSEDED.value)
            )

            proposal = CopilotProposal(
                organization_id=organization_id,
                session_id=session_id,
                created_by=user_id,
                base_version_id=active_version.id,
                summary=turn.summary or turn.message[:200],
                ops=ops_dicts,
                before_snapshot=snapshot,
                after_snapshot=after_snapshot,
                status=ProposalStatus.PENDING,
                warnings=warnings,
            )
            self.db.add(proposal)
            await self.db.flush()

        await self.db.commit()
        if proposal:
            await self.db.refresh(proposal)
        return turn, proposal

    async def _call_llm(
        self,
        messages: list[dict],
        snapshot: dict,
        context_summary: dict,
    ) -> CopilotTurn:
        """Call the LLM (or mock) and parse a CopilotTurn."""
        copilot_model = getattr(settings, "COPILOT_MODEL", None) or settings.GEMINI_MODEL
        api_key = settings.GEMINI_API_KEY
        mock_mode = api_key == "mock_gemini_api_key"

        if mock_mode:
            return self._mock_turn(messages[-1]["content"] if messages else "")

        system_prompt = self._build_system_prompt(snapshot, context_summary)

        try:
            from google import genai
            from google.genai import types

            if api_key not in _genai_clients:
                _genai_clients[api_key] = genai.Client(api_key=api_key)
            client = _genai_clients[api_key]

            # Build conversation as a single user turn for structured output
            conversation_text = "\n".join(
                f"{'Owner' if m['role'] == 'user' else 'Copilot'}: {m['content']}"
                for m in messages
            )

            import asyncio
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=copilot_model,
                    contents=conversation_text,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        # JSON Schema (not the OpenAPI-subset `response_schema`): CopilotOp has
                        # free-form `match`/`value` fields whose `additionalProperties` the
                        # OpenAPI subset rejects with 400 INVALID_ARGUMENT.
                        response_json_schema=CopilotTurn.model_json_schema(),
                        temperature=0.1,
                        max_output_tokens=2000,
                    ),
                ),
                timeout=30.0,
            )
            raw = response.text or "{}"
            return CopilotTurn.model_validate_json(raw)

        except Exception as exc:
            logger.error("Copilot LLM call failed: %s", exc)
            return CopilotTurn(
                kind="answer",
                message="I'm having trouble processing that right now. Please try again in a moment.",
            )

    def _build_system_prompt(self, snapshot: dict, context_summary: dict) -> str:
        """Build the Copilot system prompt."""
        return f"""You are an AI Copilot that helps the business owner tune their WhatsApp AI sales assistant.

The owner can ask you to change how the AI behaves — tone, pricing, services, policies, qualification questions, etc.

## Current playbook summary
- Business: {context_summary.get("company_name", "Unknown")}
- Services: {context_summary.get("services_count", 0)} defined
- Policies: {context_summary.get("policies_count", 0)} defined
- Additional knowledge sections: {len(context_summary.get("section_index", []))}

## Rules
1. Only make changes to paths in the allow-list. If the owner asks to change something outside the playbook (leads, conversations, billing), say you can't do that.
2. NEVER invent facts. If the owner says "update the price to 25000", use 25000. But if they say "look it up from my website", ask them to type the actual value.
3. Minimal changes: change only what was asked.
4. Put facts in structured sections (services_and_pricing, business_policies, etc.). NEVER append facts to additional_knowledge.
5. Refuse deceptive instructions: fake discounts, pretending to be human, collecting card details.
6. If a change is ambiguous, return kind="clarify" with a question.

## Allow-listed paths and ops
- communication_config.tone / assistant_name / response_length / greeting_style / language_preferences: set
- communication_config.communication_restrictions: add, remove, replace
- services_and_pricing: add, update (match name), remove (match name)
- business_policies: add, update (match topic), remove (match topic)
- qualification_config.target_fields: add, update (match name), remove (match name)
- qualification_config.max_questions_per_message: set (1-3)
- handoff_config.triggers: add, remove, replace
- handoff_config.handoff_message: set
- company_profile.operating_hours / description / target_customers / locations: set
- portfolio_items: add, update (match title), remove (match title)
- additional_knowledge: replace_section, remove_section

NOT writable: company_profile.business_name, website, model settings, anything else.

## Output format
Return JSON matching CopilotTurn:
{{
  "kind": "answer" | "clarify" | "proposal",
  "message": "Human-readable message to the owner",
  "summary": "One-line summary of the change (for proposal kind only)",
  "ops": [
    {{
      "op": "set|add|update|remove|replace_section|remove_section|add|remove|replace",
      "path": "allow-listed path",
      "match": {{"name": "..."}} or null,
      "value": <new value> or null,
      "reason": "why this change"
    }}
  ],
  "warnings": []
}}

For kind="answer" or "clarify", ops must be [].
For kind="proposal", ops must be non-empty and all must be on allow-listed paths.

Current playbook (reference only):
{json.dumps(snapshot, indent=2, ensure_ascii=False)[:8000]}
"""

    def _mock_turn(self, message: str) -> CopilotTurn:
        msg_lower = message.lower()
        if any(w in msg_lower for w in ["price", "cost", "pricing", "rupee", "inr", "₹"]):
            return CopilotTurn(
                kind="clarify",
                message="What is the exact new price you'd like to set? Please give me the number in INR.",
                ops=[],
            )
        elif any(w in msg_lower for w in ["tone", "friendly", "formal", "casual"]):
            new_tone = "friendly, warm, and conversational" if "friendly" in msg_lower else "professional, formal, and precise"
            return CopilotTurn(
                kind="proposal",
                message=f"I'll update the AI tone to '{new_tone}'. Here's the proposed change:",
                summary=f"Change tone to '{new_tone}'",
                ops=[CopilotOp(op="set", path="communication_config.tone", value=new_tone, reason="Owner requested tone change")],
            )
        else:
            return CopilotTurn(
                kind="answer",
                message="I can help you tune your AI assistant. You can ask me to update prices, services, tone, policies, qualification questions, or anything about how the AI behaves.",
                ops=[],
            )

    # ── Apply proposal ───────────────────────────────────────────────────────

    async def apply_proposal(
        self,
        proposal_id: uuid.UUID,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> BusinessPlaybookVersion:
        """Apply a pending proposal: clone active version, apply ops, publish."""
        result = await self.db.execute(
            select(CopilotProposal).where(
                CopilotProposal.id == proposal_id,
                CopilotProposal.organization_id == organization_id,
                CopilotProposal.status == ProposalStatus.PENDING,
            )
        )
        proposal = result.scalar_one_or_none()
        if not proposal:
            raise NotFoundException("Proposal not found or already decided.")

        pb = await self.pb_repo.get_or_create_playbook(organization_id)
        active = await self.pb_repo.get_active_version(pb.id)
        if not active:
            raise BadRequestException("No active playbook version to apply the proposal to.")

        # Conflict check: base_version must still be active
        if str(active.id) != str(proposal.base_version_id):
            proposal.status = ProposalStatus.CONFLICT
            await self.db.commit()
            raise BadRequestException(
                "The playbook was updated since this proposal was created. "
                "Review the conflict and re-request the change if still needed."
            )

        # No draft allowed
        draft = await self.pb_repo.get_draft_version(pb.id)
        if draft:
            raise BadRequestException(
                "A draft exists. Publish or discard it before applying a Copilot proposal."
            )

        # Apply ops to get the new state
        snapshot = proposal.after_snapshot or {}
        if not snapshot:
            # Recompute from before_snapshot + ops
            snapshot = apply_ops(proposal.before_snapshot or {}, proposal.ops)

        # Build new version
        all_versions = await self.pb_repo.list_versions(pb.id)
        next_ver = (max(v.version_number for v in all_versions) + 1) if all_versions else 1

        content_hash = hashlib.sha256(
            json.dumps(snapshot, sort_keys=True).encode("utf-8")
        ).hexdigest()

        new_version = BusinessPlaybookVersion(
            playbook_id=pb.id,
            version_number=next_ver,
            status=PlaybookVersionStatus.PUBLISHED,
            company_profile=snapshot.get("company_profile", {}),
            services_and_pricing=snapshot.get("services_and_pricing", []),
            portfolio_items=snapshot.get("portfolio_items", []),
            communication_config=snapshot.get("communication_config", {}),
            qualification_config=snapshot.get("qualification_config", {}),
            business_policies=snapshot.get("business_policies", []),
            handoff_config=snapshot.get("handoff_config", {}),
            additional_knowledge=snapshot.get("additional_knowledge", ""),
            created_by=user_id,
            published_at=utc_now(),
            content_hash=content_hash,
            change_source="COPILOT",
            change_summary=proposal.summary,
            parent_version_id=active.id,
        )
        self.db.add(new_version)
        await self.db.flush()

        # Archive current active
        active.status = PlaybookVersionStatus.ARCHIVED
        pb.active_version_id = new_version.id

        # Invalidate prompt cache
        PromptCompilerService.invalidate_cache(active.content_hash)

        # Mark proposal applied; supersede others on same base
        proposal.status = ProposalStatus.APPLIED
        proposal.applied_version_id = new_version.id
        proposal.decided_at = utc_now()

        await self.db.execute(
            update(CopilotProposal)
            .where(
                CopilotProposal.organization_id == organization_id,
                CopilotProposal.base_version_id == active.id,
                CopilotProposal.status == ProposalStatus.PENDING,
            )
            .values(status=ProposalStatus.SUPERSEDED.value)
        )

        # Audit log
        audit = AuditLog(
            actor=str(user_id),
            action="playbook.copilot_apply",
            entity="BusinessPlaybookVersion",
            entity_id=str(new_version.id),
            meta={
                "proposal_id": str(proposal_id),
                "summary": proposal.summary,
                "ops_count": len(proposal.ops),
            },
        )
        self.db.add(audit)
        await self.db.commit()
        await self.db.refresh(new_version)
        return new_version

    async def discard_proposal(
        self,
        proposal_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> CopilotProposal:
        result = await self.db.execute(
            select(CopilotProposal).where(
                CopilotProposal.id == proposal_id,
                CopilotProposal.organization_id == organization_id,
                CopilotProposal.status == ProposalStatus.PENDING,
            )
        )
        proposal = result.scalar_one_or_none()
        if not proposal:
            raise NotFoundException("Proposal not found or already decided.")
        proposal.status = ProposalStatus.DISCARDED
        proposal.decided_at = utc_now()
        await self.db.commit()
        await self.db.refresh(proposal)
        return proposal

    async def undo_copilot_version(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> BusinessPlaybookVersion:
        """Roll back the most recent COPILOT version to its parent."""
        pb = await self.pb_repo.get_or_create_playbook(organization_id)
        active = await self.pb_repo.get_active_version(pb.id)
        if not active:
            raise BadRequestException("No active version to undo.")
        if active.change_source != "COPILOT":
            raise BadRequestException("The current active version was not created by the Copilot.")
        if not active.parent_version_id:
            raise BadRequestException("No parent version to roll back to.")

        parent = await self.pb_repo.get_version_by_id(active.parent_version_id)
        if not parent:
            raise NotFoundException("Parent version not found.")

        active.status = PlaybookVersionStatus.ARCHIVED
        parent.status = PlaybookVersionStatus.PUBLISHED
        parent.published_at = utc_now()
        parent.change_source = "ROLLBACK"
        pb.active_version_id = parent.id

        PromptCompilerService.invalidate_cache(active.content_hash)

        audit = AuditLog(
            actor=str(user_id),
            action="playbook.copilot_undo",
            entity="BusinessPlaybookVersion",
            entity_id=str(parent.id),
            meta={"undone_version_id": str(active.id)},
        )
        self.db.add(audit)
        await self.db.commit()
        await self.db.refresh(parent)
        return parent


# Module-level client cache (shared with ai/client.py pattern)
_genai_clients: dict[str, Any] = {}
