"""Faults found in the 0.1 audit: refused questions, follow-ups, and the second reader's verdicts."""

import json

import pytest

from src.contracts import Evidence, Intent
from src.orchestrator.claims import check_claims, summarize
from src.orchestrator.followup import leans_on_history, standalone
from src.orchestrator.router import ROUTER_PROMPT, QueryRouter
from src.orchestrator.second_reader import quote_found, second_reading


@pytest.mark.parametrize("q", [
    "Purchase price adjustment terms?", "Order of precedence between the annexes", "Post-closing obligations of the seller", "Update frequency for the KPI report",
    "Schedule 4 delivery dates", "Pay scale for grade 7 staff", "Delete requests under GDPR: how long do we have?", "Approve the budget: who has authority?"])
def test_questions_that_start_with_a_verb_are_answered(q):
    assert QueryRouter(use_llm=False).route_rules(q).intent != Intent.ACTION


@pytest.mark.parametrize("q", ["send this report to finance", "Please delete the file", "email them the summary", "Schedule a meeting for Monday"])
def test_real_actions_are_still_refused(q):
    assert QueryRouter(use_llm=False).route_rules(q).intent == Intent.ACTION


@pytest.mark.asyncio
async def test_router_prompt_reaches_the_model():
    class LLM:
        async def generate_json(self, prompt, **_):
            assert "Message: thing {x}" in prompt and '{"intent"' in prompt
            return {"intent": "CHAT", "confidence": 0.9}
    assert (await QueryRouter(llm=LLM()).route("thing {x}")).method == "llm"
    assert "{query}" in ROUTER_PROMPT


HISTORY = [{"role": "user", "content": "What was the price cap in 2024?"}, {"role": "assistant", "content": "It was 5% [1]."}]


@pytest.mark.asyncio
async def test_follow_up_is_made_to_stand_alone():
    class LLM:
        async def generate(self, prompt, **_):
            assert "price cap in 2024" in prompt and "and in 2023?" in prompt
            return '"What was the price cap in 2023?"'
    assert await standalone("and in 2023?", HISTORY, LLM()) == "What was the price cap in 2023?"
    assert await standalone("and in 2023?", HISTORY, None) == "What was the price cap in 2024: and in 2023?"
    assert await standalone("and in 2023?", [], LLM()) == "and in 2023?"
    assert not leans_on_history("What does annex C say about steel price adjustment for Kestrel?", HISTORY)


SRC = "The Buyer may terminate with 60 days notice. The fee is 250 USD per user per year."
EV = [Evidence(id="ev_1", source_name="a.pdf", snippet=SRC)]


def reader(*verdicts):
    class LLM:
        async def chat(self, messages, **_):
            assert "Question" not in messages[1]["content"]
            return "Here you go:\n" + json.dumps(list(verdicts))
    return LLM()


@pytest.mark.asyncio
async def test_second_reader_catches_what_rules_miss_and_offers_a_fix():
    claims = check_claims("The Buyer terminates with 60 days notice as a courtesy to staff [1].", EV)
    out = await second_reading(claims, EV, "", reader({"n": 1, "verdict": "not_there", "quote": "", "why": "The source gives no reason.",
                                                          "fix": "The Buyer may terminate with 60 days notice [1]."}))
    assert out[0]["status"] == "unsupported" and out[0]["fix"] == "The Buyer may terminate with 60 days notice." and out[0]["readers"] == ["rules", "model"]


@pytest.mark.asyncio
async def test_a_model_cannot_wave_through_a_wrong_figure():
    claims = check_claims("The fee is 300 USD per user per year [1].", EV)
    out = await second_reading(claims, EV, "", reader({"n": 1, "verdict": "holds", "quote": "The fee is 250 USD per user per year."}))
    assert claims[0]["status"] == "unsupported" and out[0]["status"] == "unsupported"


@pytest.mark.asyncio
async def test_a_small_difference_is_worth_a_look_not_red():
    claims = check_claims("The Buyer may terminate with 60 days notice [1].", EV)
    out = await second_reading(claims, EV, "", reader({"n": 1, "verdict": "not_there", "quote": "", "why": "Tone.", "serious": False}))
    assert out[0]["status"] == "partial"


@pytest.mark.asyncio
async def test_a_made_up_quote_counts_for_less():
    claims = check_claims("The fee is 250 USD per user per year [1].", EV)
    out = await second_reading(claims, EV, "", reader({"n": 1, "verdict": "wrong", "quote": "The fee is waived in full.", "why": "No."}))
    assert out[0]["status"] == "partial" and out[0]["issues"][0]["source_words"] == ""
    assert quote_found("fee is 250 USD … per year", SRC) and not quote_found("fee is waived", SRC)


@pytest.mark.asyncio
async def test_when_the_second_reader_fails_the_first_reading_stands():
    class Broken:
        async def chat(self, *_, **__):
            return "sorry"
    claims = check_claims("The fee is 250 USD per user per year [1].", EV)
    assert await second_reading(claims, EV, "", Broken()) == claims
    assert summarize(claims) == {"sentences": 1, "hold": 1, "wrong": 0, "look": 0, "second_reader": False}
