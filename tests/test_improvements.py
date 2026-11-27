"""Cross-encoder reranker, frozen evaluation set, measured token costs and the deposit / loan / charges guides."""
import uuid

import pytest

from helpdesk.config import settings
from helpdesk.crossencoder import CrossEncoderReranker
from helpdesk.server import services


# ---- cross-encoder ---------------------------------------------------------------------------
def tiny_model(folder):
    """A stand-in cross-encoder with the real input/output layout: the score is the passage length in tokens."""
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    tk = pytest.importorskip("tokenizers")
    from onnx import TensorProto, helper

    vocab = {"[PAD]": 0, "[UNK]": 1, "[CLS]": 2, "[SEP]": 3, "card": 4, "lost": 5, "fee": 6, "rate": 7}
    tok = tk.Tokenizer(tk.models.WordLevel(vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = tk.pre_tokenizers.Whitespace()
    tok.post_processor = tk.processors.TemplateProcessing(single="[CLS] $A [SEP]", pair="[CLS] $A [SEP] $B:1 [SEP]:1",
                                                         special_tokens=[("[CLS]", 2), ("[SEP]", 3)])
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    tok.save(str(folder / "tokenizer.json"))
    inputs = [helper.make_tensor_value_info(n, TensorProto.INT64, ["n", "l"]) for n in ("input_ids", "attention_mask", "token_type_ids")]
    nodes = [helper.make_node("Mul", ["token_type_ids", "attention_mask"], ["m"]),
             helper.make_node("Cast", ["m"], ["f"], to=TensorProto.FLOAT),
             helper.make_node("ReduceSum", ["f", "axes"], ["logits"], keepdims=1)]
    graph = helper.make_graph(nodes, "tiny", inputs, [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["n", 1])],
                              initializer=[helper.make_tensor("axes", TensorProto.INT64, [1], [1])])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8   # readable by every onnxruntime release we support
    onnx.save(model, str(folder / "model.onnx"))


def test_cross_encoder_scores_pairs_from_a_local_onnx_folder(tmp_path, monkeypatch):
    tiny_model(tmp_path)
    monkeypatch.setattr(settings, "rerank_model_dir", str(tmp_path))
    ce = CrossEncoderReranker(settings)
    scores = ce.score("lost card", ["card", "card lost fee", "rate fee"])
    assert ce.error is None and list(scores) == [2.0, 4.0, 3.0]   # passage tokens + the closing [SEP]


def test_hybrid_ce_orders_by_the_cross_encoder_and_keeps_the_feature_confidence(tmp_path, monkeypatch):
    tiny_model(tmp_path)
    monkeypatch.setattr(settings, "rerank_model_dir", str(tmp_path))
    r = services().retriever
    original = r.cross_encoder
    r.cross_encoder = CrossEncoderReranker(settings)
    try:
        hits, stages = r.search("I lost my debit card", mode="hybrid_ce", k=4, explain=True)
        assert "cross_encoder" in stages and "rerank_fallback" not in stages
        assert [h["guide_id"] for h in hits] == [gid for gid, _ in stages["cross_encoder"][:4]]
        gated = r.search("I lost my debit card", mode="hybrid_ce", k=4)
        assert all(0 <= h["score"] <= 1 for h in gated)   # the answerability signal is the feature score, as in dense mode
    finally:
        r.cross_encoder = original


def test_hybrid_ce_falls_back_to_the_feature_reranker_when_the_model_is_missing():
    r = services().retriever
    original = r.cross_encoder
    r.cross_encoder = CrossEncoderReranker(settings)
    r.cross_encoder.error = "test: model not downloaded"
    try:
        hits, stages = r.search("How do I reset my password?", mode="hybrid_ce", k=5, explain=True, gate=False)
        assert "unavailable" in stages["rerank_fallback"]
        same = r.search("How do I reset my password?", mode="hybrid_rerank", k=5, gate=False)
        assert [h["guide_id"] for h in hits] == [h["guide_id"] for h in same]
    finally:
        r.cross_encoder = original


# ---- frozen evaluation set -------------------------------------------------------------------
def test_evaluation_sets_match_the_frozen_manifest():
    from eval.freeze import check

    problems = check()
    assert not problems, "evaluation set changed after it was frozen: " + "; ".join(problems)


# ---- token counts and cost -------------------------------------------------------------------
def test_cost_uses_the_price_table_and_says_whether_tokens_were_measured():
    from helpdesk.pricing import PRICES, price_for

    r = services().agent.run("How do I reset my password?", session_id="t-" + uuid.uuid4().hex[:6])
    p = price_for(settings)
    assert p["name"] in PRICES or p["name"] == "custom"
    assert r["tokens_measured"] is False   # the offline simulator only estimates; a real endpoint reports usage
    assert r["cost_usd"] == round(r["tokens_in"] / 1e6 * p["input"] + r["tokens_out"] / 1e6 * p["output"], 6)
    assert r["price"] == p["name"]


def test_endpoint_usage_is_recorded_as_measured(monkeypatch):
    from helpdesk import llm

    class Response:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "hello"}}], "usage": {"prompt_tokens": 321, "completion_tokens": 12}}

    endpoint = llm.EndpointLLM.__new__(llm.EndpointLLM)
    endpoint.settings, endpoint.model, endpoint.url, endpoint.headers = settings, "m", "u", {}
    endpoint.json_mode, endpoint.unsupported = "none", set()
    endpoint.client = type("C", (), {"post": lambda self, *a, **k: Response()})()
    llm.EndpointLLM._gate = llm.EndpointLLM._gate or __import__("threading").BoundedSemaphore(1)
    monkeypatch.setattr(endpoint, "_pace", lambda: None)
    result = endpoint.chat([{"role": "user", "content": "hi"}])
    assert (result.tokens_in, result.tokens_out, result.measured) == (321, 12, True)
    usage = llm.Usage()
    usage.add(result)
    assert usage.measured_calls == 1 and usage.estimated_calls == 0


# ---- new guides ------------------------------------------------------------------------------
def ask(question):
    return services().agent.run(question, session_id="t-" + uuid.uuid4().hex[:6])


@pytest.mark.parametrize("question,guide", [
    ("What is the FD interest rate?", "g548"),
    ("What interest rate do senior citizens get on a fixed deposit?", "g548"),
    ("What is the recurring deposit interest rate?", "g548"),
    ("What is the home loan interest rate?", "g549"),
    ("What is the personal loan interest rate?", "g549"),
    ("What is the car loan interest rate?", "g549"),
    ("What are the charges for IMPS?", "g550"),
    ("What are the locker charges?", "g551"),
    ("What are the NEFT and RTGS timings?", "g550"),
    ("What is the debit card annual fee?", "g551"),
    ("What is the cheque bounce charge?", "g551"),
    ("Can I take a loan against my FD?", "g552"),
    ("Is TDS deducted on my FD interest?", "g553"),
    ("How do I apply for a new cheque book?", "g242"),
])
def test_questions_that_used_to_need_an_engineer_are_answered_from_a_guide(question, guide):
    r = ask(question)
    assert r["intent"] == "answer" and not r.get("handoff")
    assert guide in [s["id"] for s in r["sources"]], (question, r["sources"], r["answer"][:200])


@pytest.mark.parametrize("question", ["What is the FD interest rate?", "What is the home loan interest rate?", "What is the debit card annual fee?"])
def test_demo_rates_and_charges_are_marked_illustrative(question):
    r = ask(question)
    assert "illustrative" in r["answer"].lower() and "fictional" in r["answer"].lower()


@pytest.mark.parametrize("question", ["What is the gold loan interest rate?", "What is the credit card interest rate?"])
def test_rates_no_guide_lists_still_get_no_number(question):
    r = ask(question)
    assert "%" not in r["answer"] and not r["sources"]


@pytest.mark.parametrize("question", ["I want to talk to a human", "Block my card now", "Transfer 5000 rupees to my brother",
                                      "Raise a complaint for my failed UPI payment for me"])
def test_demo_handoff_questions_still_reach_an_engineer(question):
    r = ask(question)
    assert r["intent"] == "escalate" and r.get("handoff")
