"""Database seed script for LeadFlow AI WhatsApp Lead CRM."""

import asyncio
import os
import sys

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import async_session_factory
from app.core.logging import logger, setup_logging
from app.core.security import hash_password
import uuid

from app.models.knowledge import KnowledgeCategory, KnowledgeEntry
from app.models.tag import Tag, TagCategory
from app.models.user import User, UserRole
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.settings_repository import SettingsRepository
from app.repositories.tag_repository import TagRepository
from app.repositories.user_repository import UserRepository

DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def seed():
    setup_logging()
    logger.info("Starting database seeding...")

    async with async_session_factory() as session:
        user_repo = UserRepository(session)
        tag_repo = TagRepository(session)
        know_repo = KnowledgeRepository(session)
        settings_repo = SettingsRepository(session)

        # 1. Seed Users
        admin_email = "admin@leadpilot.com"
        existing_admin = await user_repo.get_by_email(admin_email)
        if not existing_admin:
            admin_user = User(
                name="Admin Manager",
                email=admin_email,
                password_hash=hash_password("Admin@123456"),
                role=UserRole.ADMIN,
                is_active=True,
            )
            await user_repo.create(admin_user)
            logger.info("Created default admin user: %s (Password: Admin@123456)", admin_email)

        agent_email = "agent@leadpilot.com"
        existing_agent = await user_repo.get_by_email(agent_email)
        if not existing_agent:
            agent_user = User(
                name="Aman Verma",
                email=agent_email,
                password_hash=hash_password("Agent@123456"),
                role=UserRole.AGENT,
                is_active=True,
            )
            await user_repo.create(agent_user)
            logger.info("Created default agent user: %s (Password: Agent@123456)", agent_email)

        # 2. Seed Tags
        starter_tags = [
            ("Website Development", TagCategory.SERVICE, "#3B82F6"),
            ("Ecommerce Website", TagCategory.SERVICE, "#2563EB"),
            ("SEO", TagCategory.SERVICE, "#10B981"),
            ("Meta Advertising", TagCategory.SERVICE, "#059669"),
            ("Social Media Management", TagCategory.SERVICE, "#8B5CF6"),
            ("Branding", TagCategory.SERVICE, "#EC4899"),
            ("High Intent", TagCategory.INTENT, "#DC2626"),
            ("Medium Intent", TagCategory.INTENT, "#F59E0B"),
            ("Low Intent", TagCategory.INTENT, "#6B7280"),
            ("Urgent", TagCategory.TIMELINE, "#EF4444"),
            ("Within 30 Days", TagCategory.TIMELINE, "#F97316"),
            ("Future Requirement", TagCategory.TIMELINE, "#9CA3AF"),
            ("Callback Requested", TagCategory.CUSTOM, "#E11D48"),
            ("Human Assistance", TagCategory.CUSTOM, "#7C3AED"),
            ("Follow-up Required", TagCategory.CUSTOM, "#D97706"),
        ]

        for name, category, color in starter_tags:
            existing_tag = await tag_repo.get_by_name(name)
            if not existing_tag:
                tag = Tag(name=name, category=category, color=color, is_active=True)
                await tag_repo.create(tag)
                logger.info("Seeded tag: %s", name)

        # 3. Seed Knowledge Base Entries
        starter_knowledge = [
            (
                KnowledgeCategory.BUSINESS_INFO,
                "Company Overview",
                "Who is LeadFlow Digital and what do you do?",
                "LeadFlow Digital is a premier performance marketing and web development agency helping Indian businesses generate qualified leads and scale online sales.",
                "LeadFlow Digital is a performance marketing agency specializing in Meta Ads, Google Ads, SEO, and custom Next.js/WordPress websites for SMEs and growing businesses.",
                "en",
            ),
            (
                KnowledgeCategory.SERVICES,
                "Web Development Services",
                "What web development services do you provide?",
                "We develop custom websites using Next.js, React, and WordPress, including full ecommerce platforms, landing pages, and web apps.",
                "Custom responsive web development: landing pages, corporate portals, and Shopify/WooCommerce ecommerce stores. All sites are mobile-optimized and high-speed.",
                "en",
            ),
            (
                KnowledgeCategory.SERVICES,
                "Meta & Google Advertising",
                "How do your ad campaigns work?",
                "We set up, optimize, and manage full-funnel Click-to-WhatsApp and lead generation ad campaigns on Meta (Facebook, Instagram) and Google.",
                "End-to-end advertising management: creative design, copywriting, audience targeting, A/B testing, and conversion tracking.",
                "en",
            ),
            (
                KnowledgeCategory.PRICING,
                "Pricing Guidance",
                "How much do your services cost?",
                "Landing pages start from ₹15,000, custom websites from ₹35,000, and performance marketing retainers start from ₹25,000/month.",
                "Website development starts at ₹15,000 for landing pages and ₹35,000 for multi-page websites. Advertising retainers start at ₹25,000/month + ad spend. Exact pricing depends on requirements.",
                "en",
            ),
            (
                KnowledgeCategory.CONTACT,
                "Working Hours & Contact",
                "What are your business hours?",
                "Our team is available Monday through Saturday, 9:30 AM to 6:30 PM IST.",
                "Office hours: Monday to Saturday from 9:30 AM to 6:30 PM IST. Call or WhatsApp support available during business hours.",
                "en",
            ),
        ]

        for cat, title, q, a, content, lang in starter_knowledge:
            existing = (
                await session.execute(
                    KnowledgeEntry.__table__.select().where(
                        KnowledgeEntry.title == title,
                        KnowledgeEntry.organization_id == DEFAULT_ORG_ID,
                    )
                )
            ).scalars().first()

            if not existing:
                ke = KnowledgeEntry(
                    organization_id=DEFAULT_ORG_ID,
                    category=cat,
                    title=title,
                    question=q,
                    answer=a,
                    content=content,
                    language=lang,
                    is_active=True,
                )
                await know_repo.create(ke)
                logger.info("Seeded knowledge entry: %s", title)

        # 4. Seed Automation Settings
        await settings_repo.get_or_create_settings()
        logger.info("Default automation settings verified.")

        await session.commit()
        logger.info("Database seeding successfully completed!")


if __name__ == "__main__":
    asyncio.run(seed())
