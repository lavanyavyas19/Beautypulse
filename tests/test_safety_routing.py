import pytest

from beautypulse import safety
from beautypulse.routing import route


@pytest.mark.parametrize("text,flag", [
    ("Face pe bahut jalan hui", True),
    ("Got a rash on my cheeks", True),
    ("Bilkul jalan nahi hui", False),
    ("no rash at all, lovely", False),
    ("Khujli hone lagi", True),
    ("Loved the lipstick shade", False),
])
def test_lexicon_alert(text, flag):
    assert safety.merge(False, safety.scan(text)).flag is flag


def test_negated_term_goes_to_review_not_alert():
    d = safety.merge(False, safety.scan("no rash at all"))
    assert not d.flag and d.needs_review


def test_weak_term_needs_review_only():
    d = safety.merge(False, safety.scan("few daane aaye"))
    assert not d.flag and d.needs_review


def test_llm_flag_alone_raises_alert():
    d = safety.merge(True, [])
    assert d.flag and d.source == "llm"


def test_both_sources():
    assert safety.merge(True, safety.scan("burning sensation")).source == "both"


@pytest.mark.parametrize("issue,sev,safe,team,rule", [
    ("skin_reaction", 3, True, "quality_safety", "R1_safety"),
    ("none", 0, True, "quality_safety", "R1_safety"),
    ("authenticity_expiry", 3, False, "quality_safety", "R2_authenticity"),
    ("packaging_damage", 2, False, "packaging_supply", "R3_packaging"),
    ("delivery_service", 1, False, "customer_experience", "R4_delivery"),
    ("ineffective", 2, False, "marketing_claims", "R5_ineffective_severe"),
    ("ineffective", 1, False, "product_development", "R6_ineffective"),
    ("fragrance", 1, False, "product_development", "R7_formulation"),
    ("price_value", 1, False, "marketing_claims", "R8_price"),
    ("none", 0, False, "no_action", "R9_none"),
    ("other", 1, False, "customer_experience", "R0_default"),
])
def test_routing_table(issue, sev, safe, team, rule):
    d = route(issue, sev, safe)
    assert (d.team, d.rule_id) == (team, rule)


@pytest.mark.parametrize("text,flag", [
    ("Lagane ke baad chhote daane aaye, pata nahi isse hue ya mausam se.", True),  # cue + uncertainty
    ("After using it I got red patches, not sure if it is the cream", True),
    ("Pimples appeared after using it, maybe it is the weather", True),
    ("Few daane aaye", False),                      # weak term, no use/time cue -> review only
    ("Skin pe halki redness dikhi par chali gayi", False),
    ("After a week my skin feels soft, no breakout at all", False),  # negated weak term
    ("Lagane ke baad bina daane ke skin saaf hai", False),           # negated weak term
])
def test_weak_term_escalation_and_uncertainty(text, flag):
    d = safety.merge(False, safety.scan(text))
    assert d.flag is flag
    assert flag or d.needs_review or not safety.scan(text)


def test_escalated_hit_is_marked():
    h = next(h for h in safety.scan("Lagane ke baad daane aaye") if h.term == "daane")
    assert h.escalated and h.strength == "strong"


def test_cue_in_other_sentence_does_not_escalate():
    assert not safety.merge(False, safety.scan("Delivery was fast after two days. Few daane aaye")).flag


@pytest.mark.parametrize("text,flag", [
    ("Got red patches, not sure if it is the cream", True),       # negator in a later clause must not cancel
    ("Bahut jalan hui, pata nahi kyun", True),                    # uncertainty phrase is not a negator
    ("Severe itching, no idea why", True),
    ("No rash, loved it", False),                                  # genuine negation still works
    ("jalan nahi hui", False),
])
def test_negation_is_clause_local_and_ignores_uncertainty(text, flag):
    assert safety.merge(False, safety.scan(text)).flag is flag
