"""Add ai_agents, business_playbooks, and business_playbook_versions tables

Revision ID: 004_playbook_models
Revises: 003_multi_tenant
Create Date: 2026-11-22 12:30:00.000000

"""
import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "004_playbook_models"
down_revision: str | None = "003_multi_tenant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. ai_agents table
    op.create_table(
        "ai_agents",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(255), default="AI Sales Assistant", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("model_provider", sa.String(64), default="google", nullable=False),
        sa.Column("model_name", sa.String(64), default="gemini-3.5-flash-lite", nullable=False),
        sa.Column("default_language", sa.String(8), default="en", nullable=False),
        sa.Column("supported_languages", sa.JSON(), nullable=False),
        sa.Column("tone", sa.String(100), default="professional, warm, and helpful", nullable=False),
        sa.Column("response_length", sa.String(64), default="concise, 1-3 sentences", nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. business_playbooks table
    op.create_table(
        "business_playbooks",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), unique=True, nullable=False, index=True),
        sa.Column("ai_agent_id", sa.CHAR(36), sa.ForeignKey("ai_agents.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("active_version_id", sa.CHAR(36), nullable=True, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 3. business_playbook_versions table
    op.create_table(
        "business_playbook_versions",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("playbook_id", sa.CHAR(36), sa.ForeignKey("business_playbooks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer(), default=1, nullable=False, index=True),
        sa.Column("status", sa.String(32), default="DRAFT", index=True, nullable=False),
        sa.Column("company_profile", sa.JSON(), nullable=False),
        sa.Column("services_and_pricing", sa.JSON(), nullable=False),
        sa.Column("communication_config", sa.JSON(), nullable=False),
        sa.Column("qualification_config", sa.JSON(), nullable=False),
        sa.Column("business_policies", sa.JSON(), nullable=False),
        sa.Column("handoff_config", sa.JSON(), nullable=False),
        sa.Column("additional_knowledge", sa.Text(), default="", nullable=False),
        sa.Column("compiled_prompt", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("created_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 4. Data Backfill: Seed Default Playbook for LeadPilot Default Organization
    default_org_id = "00000000-0000-0000-0000-000000000001"
    default_agent_id = "00000000-0000-0000-0000-000000000010"
    default_playbook_id = "00000000-0000-0000-0000-000000000020"
    default_version_id = "00000000-0000-0000-0000-000000000030"
    now_iso = "2026-11-20 00:00:00+00"

    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # Default structured payload for agency playbook
    co_profile = json.dumps({
        "business_name": "LeadPilot Digital Marketing Agency",
        "industry": "Performance Marketing & Web Development",
        "description": "Full-service digital growth agency helping businesses scale through paid advertising, SEO, and custom high-converting websites.",
        "website": "https://leadpilot.example.com",
        "operating_hours": "Mon-Sat 10:00 AM - 7:00 PM IST",
        "locations": ["Mumbai", "Bangalore", "Pune"],
        "target_customers": "SMBs, eCommerce brands, healthcare clinics, and B2B companies looking for high ROI customer acquisition.",
    })

    services = json.dumps([
        {
            "name": "Custom Website Development",
            "description": "High-speed modern websites built with Next.js or WordPress, mobile-optimized with lead capture funnels.",
            "starting_price": 35000,
            "currency": "INR",
            "pricing_conditions": "Landing pages start at ₹15,000; multi-page corporate sites start at ₹35,000.",
            "included_features": ["SEO optimization", "WhatsApp integration", "Fast loading CDN hosting", "Mobile responsive design"],
        },
        {
            "name": "Performance Marketing Retainers",
            "description": "End-to-end Meta (Facebook/Instagram) and Google Ads campaign management.",
            "starting_price": 25000,
            "currency": "INR",
            "pricing_conditions": "Monthly management retainer starts at ₹25,000/month. Minimum recommended client ad spend is ₹30,000/month.",
            "included_features": ["Ad creative design", "Audience research", "Weekly reporting", "Conversion tracking"],
        },
        {
            "name": "Search Engine Optimization (SEO)",
            "description": "Organic ranking growth and technical SEO optimization.",
            "starting_price": 20000,
            "currency": "INR",
            "pricing_conditions": "Monthly retainers from ₹20,000/month with 3-6 month minimum commitment for measurable results.",
            "included_features": ["Keyword research", "On-page optimization", "Technical audit", "Monthly keyword tracking"],
        },
    ])

    comm_cfg = json.dumps({
        "assistant_name": "LeadPilot Assistant",
        "tone": "professional, warm, respectful, and concise",
        "language_preferences": ["en", "hi", "hinglish"],
        "response_length": "1 to 3 short sentences",
        "greeting_style": "Friendly, direct, no emoji spam",
        "communication_restrictions": [
            "Never invent discounts or guarantees not approved in pricing",
            "Never quote below starting prices without human specialist approval",
        ],
    })

    qual_cfg = json.dumps({
        "target_fields": [
            {"name": "service", "type": "TEXT", "required": True, "prompt": "What services are you looking for?"},
            {"name": "budget", "type": "CURRENCY", "required": True, "prompt": "What is your estimated budget?"},
            {"name": "timeline", "type": "TEXT", "required": True, "prompt": "When are you looking to launch?"},
        ],
        "max_questions_per_message": 1,
    })

    policies = json.dumps([
        {"topic": "Payment Terms", "policy": "50% advance to initiate website projects, 50% upon deployment approval."},
        {"topic": "Ad Spend Billing", "policy": "Client ad spend is paid directly to Meta/Google; agency fee is management retainer only."},
    ])

    handoff = json.dumps({
        "triggers": [
            "Customer explicitly requests human agent or callback",
            "Customer has custom enterprise scope exceeding ₹2,00,000",
            "Customer has a complaint or billing question",
        ],
        "handoff_message": "A senior digital growth specialist from our team will reach out to you shortly.",
    })

    supp_langs = json.dumps(["en", "hi", "hinglish"])

    if is_postgres:
        # Seed AIAgent
        op.execute(
            f"""
            INSERT INTO ai_agents (id, organization_id, name, description, model_provider, model_name, default_language, supported_languages, tone, response_length, is_active, created_at, updated_at)
            VALUES (
                '{default_agent_id}',
                '{default_org_id}',
                'LeadPilot Sales Assistant',
                'Official WhatsApp AI assistant for LeadPilot Digital Marketing Agency',
                'google',
                'gemini-3.5-flash-lite',
                'en',
                '{supp_langs}'::json,
                'professional, warm, and helpful',
                'concise, 1-3 sentences',
                true,
                '{now_iso}',
                '{now_iso}'
            )
            ON CONFLICT (id) DO NOTHING;
            """
        )

        # Seed BusinessPlaybook
        op.execute(
            f"""
            INSERT INTO business_playbooks (id, organization_id, ai_agent_id, active_version_id, created_at, updated_at)
            VALUES (
                '{default_playbook_id}',
                '{default_org_id}',
                '{default_agent_id}',
                '{default_version_id}',
                '{now_iso}',
                '{now_iso}'
            )
            ON CONFLICT (organization_id) DO NOTHING;
            """
        )

        # Seed BusinessPlaybookVersion
        op.execute(
            f"""
            INSERT INTO business_playbook_versions (
                id, playbook_id, version_number, status, company_profile, services_and_pricing,
                communication_config, qualification_config, business_policies, handoff_config,
                additional_knowledge, created_at, published_at
            )
            VALUES (
                '{default_version_id}',
                '{default_playbook_id}',
                1,
                'PUBLISHED',
                '{co_profile}'::json,
                '{services}'::json,
                '{comm_cfg}'::json,
                '{qual_cfg}'::json,
                '{policies}'::json,
                '{handoff}'::json,
                'Primary agency knowledge base active.',
                '{now_iso}',
                '{now_iso}'
            )
            ON CONFLICT (id) DO NOTHING;
            """
        )


def downgrade() -> None:
    op.drop_table("business_playbook_versions")
    op.drop_table("business_playbooks")
    op.drop_table("ai_agents")
