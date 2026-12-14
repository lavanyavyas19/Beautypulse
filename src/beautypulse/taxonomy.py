"""Single source of truth for labels. The LLM schema, routing and UI all read from here."""
from typing import Literal, get_args

Aspect = Literal[
    "efficacy", "texture", "fragrance", "packaging", "price_value",
    "delivery_service", "skin_reaction", "shade_match", "authenticity",
]
IssueType = Literal[
    "skin_reaction", "ineffective", "texture_feel", "fragrance", "packaging_damage",
    "delivery_service", "authenticity_expiry", "shade_mismatch", "price_value", "other", "none",
]
Sentiment = Literal["positive", "negative", "neutral", "mixed"]
Language = Literal["en", "hinglish", "hi", "other"]
Team = Literal[
    "quality_safety", "product_development", "packaging_supply",
    "marketing_claims", "customer_experience", "no_action",
]

ASPECTS = get_args(Aspect)
ISSUE_TYPES = get_args(IssueType)
SENTIMENTS = get_args(Sentiment)
TEAMS = get_args(Team)

ASPECT_HELP = {
    "efficacy": "does the product work / visible results / time to results",
    "texture": "feel, consistency, stickiness, greasiness, absorption",
    "fragrance": "smell, intensity, longevity of scent",
    "packaging": "bottle, pump, leakage, cap, box, damage",
    "price_value": "price, size for money, offers",
    "delivery_service": "delivery speed, courier, seller or support experience",
    "skin_reaction": "burning, itching, rash, redness, stinging, breakouts after use",
    "shade_match": "colour or shade accuracy (makeup)",
    "authenticity": "fake, expired, used, tampered, wrong item",
}
