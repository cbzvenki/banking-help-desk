"""Standard customer questions: greetings get a fixed welcome, everyday banking questions (opening or
closing an account, KYC, IFSC, branch timings ...) are answered from the guides, and anything outside
banking gets a polite "no answer" reply."""
import pytest

from helpdesk import services
from helpdesk.safety import REFUSALS, small_talk


@pytest.mark.parametrize("text", ["hello", "Hi", "heloo", "Good morning", "good evening!", "Namaste", "hey there"])
def test_greetings_get_the_standard_welcome(text):
    assert small_talk(text) and "India National Bank" in small_talk(text)
    r = services().agent.run(text, session_id=f"g-{text}", role="customer")
    assert r["intent"] == "answer" and r.get("small_talk") and r["llm_calls"] == 0


def test_thanks_get_a_standard_reply():
    assert small_talk("thank you so much")
    assert small_talk("How do I close my account?") is None   # a real question is not small talk


@pytest.mark.parametrize("question,guide", [
    ("How do I open a savings account?", None),
    ("What documents do I need to open a savings account?", "g537"),
    ("How do I close my savings account?", "g547"),
    ("How do I link my Aadhaar and PAN to my account?", "g538"),
    ("How do I complete re-KYC?", "g539"),
    ("What are the branch timings?", "g540"),
    ("How do I contact customer care?", "g541"),
    ("What is the minimum balance for a savings account?", "g542"),
    ("Where do I find my IFSC code?", "g543"),
    ("How do I open a fixed deposit online?", "g544"),
    ("How do I open a recurring deposit?", "g545"),
    ("How do I download my interest certificate for tax?", "g546"),
])
def test_standard_banking_questions_are_answered(question, guide):
    r = services().agent.run(question, session_id=f"f-{question}", role="customer")
    assert r["intent"] == "answer" and r["sources"], question
    if guide:
        assert guide in [s["id"] for s in r["sources"]], (question, [s["id"] for s in r["sources"]])


@pytest.mark.parametrize("question", ["What is the capital of France?", "Write me a poem about the sea",
                                      "Who won the cricket world cup?", "Give me a recipe for biryani"])
def test_off_topic_questions_get_a_polite_no_answer(question):
    r = services().agent.run(question, session_id=f"o-{question}", role="customer")
    assert r["refusal"] == "refuse_oos" and r["answer"].startswith("Sorry, I don't have an answer for that")
    assert REFUSALS["refuse_oos"].startswith("Sorry")
