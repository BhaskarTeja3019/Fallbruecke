"""
Plans for lawyers. People never pay.

Prices are flat monthly fees. Nothing is ever charged per client, per case or per contact, because
fees for referring clients are not allowed for lawyers in Germany (§49b(3) BRAO; BGH IX ZR 89/23).
A plan never changes where a lawyer appears in the published ranking.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.conf import settings

# Features a plan can switch on. Only features that exist in the product are listed.
FEATURES = {
    "profile": "Verified profile people can find",
    "matching": "Matching by the published ranking",
    "inbox": "Case inbox with prepared case files",
    "messages": "Secure messages with clients",
    "deadlines": "Calculated deadlines in every file",
    "ai_brief": "AI case brief: summary, open questions, documents to request",
    "draft_message": "Draft first message to the client (you edit and send)",
    "team": "Shared plan for the lawyers of your firm",
}


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    price_eur: int
    tagline: str
    features: frozenset = field(default_factory=frozenset)
    seats: int = 1

    @property
    def is_paid(self) -> bool:
        return self.price_eur > 0

    @property
    def feature_list(self) -> list[str]:
        return [label for key, label in FEATURES.items() if key in self.features]

    @property
    def stripe_price(self) -> str:
        return {"pro": settings.STRIPE_PRICE_PRO, "kanzlei": settings.STRIPE_PRICE_KANZLEI}.get(self.code, "")


_FREE = frozenset({"profile", "matching", "inbox", "messages", "deadlines"})
PLANS: dict[str, Plan] = {
    "free": Plan("free", "Free", 0, "Everything you need to receive prepared cases.", _FREE),
    "pro": Plan("pro", "Lawyer Pro", 79, "Start every case in minutes with the AI brief.", _FREE | {"ai_brief", "draft_message"}),
    "kanzlei": Plan("kanzlei", "Kanzlei", 199, "Pro for the whole firm, one invoice.",
                    _FREE | {"ai_brief", "draft_message", "team"}, seats=settings.KANZLEI_SEATS),
}
ORDER = ["free", "pro", "kanzlei"]


def get(code: str) -> Plan:
    return PLANS.get(code, PLANS["free"])


def by_stripe_price(price_id: str) -> Plan | None:
    return next((p for p in PLANS.values() if p.stripe_price and p.stripe_price == price_id), None)
