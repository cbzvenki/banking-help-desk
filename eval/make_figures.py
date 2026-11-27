"""Diagram for the technical report: the request pipeline (guard -> planner -> executor -> writer -> critic).

    python -m eval.make_figures        # writes docs/figures/agent_pipeline.png (committed; needs Pillow)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "docs" / "figures" / "agent_pipeline.png"
NAVY, GOLD, INK, GREY, LINE = (11, 42, 85), (184, 137, 43), (29, 39, 51), (85, 96, 110), (150, 162, 178)
FILL = {"code": (233, 238, 246), "llm": (252, 243, 222), "data": (238, 244, 236), "out": (11, 42, 85)}
FONTS = ("/usr/share/fonts/truetype/crosextra/Carlito-{}.ttf", "C:/Windows/Fonts/calibri{}.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf")


def font(size, bold=False):
    for pattern in FONTS:
        for suffix in (("Bold", "b", "-Bold") if bold else ("Regular", "", "")):
            try:
                return ImageFont.truetype(pattern.format(suffix), size)
            except OSError:
                continue
    return ImageFont.load_default()


S = 2   # drawn at twice the size, so it stays sharp in the PDF
W, H_IMG = 1214, 742
img = Image.new("RGB", (W * S, H_IMG * S), "white")
d = ImageDraw.Draw(img)
TITLE, BODY, SMALL = font(19 * S, True), font(16 * S), font(14 * S)


def box(x, y, w, h, title, lines, kind="code"):
    x, y, w, h = (v * S for v in (x, y, w, h))
    d.rounded_rectangle([x, y, x + w, y + h], radius=9 * S, fill=FILL[kind], outline=NAVY if kind != "data" else (90, 130, 90), width=2 * S)
    color = "white" if kind == "out" else NAVY
    ty = y + 8 * S
    d.text((x + w / 2, ty), title, font=TITLE, fill=color, anchor="ma")
    ty += 27 * S
    for line in lines:
        d.text((x + w / 2, ty), line, font=BODY, fill="white" if kind == "out" else INK, anchor="ma")
        ty += 20 * S


def arrow(x1, y1, x2, y2, color=LINE):
    import math
    x1, y1, x2, y2 = (v * S for v in (x1, y1, x2, y2))
    d.line([x1, y1, x2, y2], fill=color, width=3 * S)
    a = math.atan2(y2 - y1, x2 - x1)
    d.polygon([(x2, y2), (x2 - 13 * S * math.cos(a - 0.45), y2 - 13 * S * math.sin(a - 0.45)),
               (x2 - 13 * S * math.cos(a + 0.45), y2 - 13 * S * math.sin(a + 0.45))], fill=color)


d.text((10 * S, 8 * S), "One request through the agent (each step is an OpenTelemetry span; amber = Qwen3-8B model call)", font=font(18 * S, True), fill=NAVY)
BW, BH, GAP, Y1, Y2 = 210, 122, 36, 42, 214
xs = [10 + i * (BW + GAP) for i in range(5)]
row1 = [("Portals", ["/customer, /engineer,", "/admin: signed tokens", "rate limit 30/min", "answer cache 15 min"], "code"),
        ("1  Guard", ["PII redaction; screens", "for injection, harm,", "off-topic; portal", "access rules"], "code"),
        ("2  Memory", ["SQLite turns per", "session; follow-ups", "resolved; guides", "already shown skipped"], "data"),
        ("3  Planner", ["Plan JSON: intent,", "<= 4 sub-questions,", "<= 6 tool steps;", "then code checks"], "llm"),
        ("4  Executor", ["runs tools, reads", "top guides, collects", "numbered evidence;", "retries, timeouts"], "code")]
for x, (t, lines, kind) in zip(xs, row1):
    box(x, Y1, BW, BH, t, lines, kind)
for a, b in zip(xs, xs[1:]):
    arrow(a + BW + 2, Y1 + BH / 2, b - 2, Y1 + BH / 2)
row2 = {xs[4]: ("5  Writer", ["Answer JSON: numbered", "steps with [n] citations", "from evidence and", "tool output only"], "llm"),
        xs[3]: ("6  Critic", ["citations valid, >= 60%", "words grounded, numbers", "match tools, + model", "review; <= 2 revisions"], "code"),
        xs[2]: ("Answer", ["cited guide steps,", "status or account", "facts, or hand-over", "to an engineer"], "out"),
        xs[1]: ("Answered in code", ["greeting: welcome", "off-topic: polite no", "harmful, injection:", "refuse"], "code")}
for x, (t, lines, kind) in row2.items():
    box(x, Y2, BW, BH, t, lines, kind)
arrow(xs[4] + BW / 2, Y1 + BH + 2, xs[4] + BW / 2, Y2 - 2)
arrow(xs[4] - 2, Y2 + BH / 2, xs[3] + BW + 2, Y2 + BH / 2)
arrow(xs[3] - 2, Y2 + BH / 2, xs[2] + BW + 2, Y2 + BH / 2)
arrow(xs[1] + BW / 2, Y1 + BH + 2, xs[1] + BW / 2, Y2 - 2)
d.text(((xs[0] + 6) * S, (Y2 + 6) * S), "Guard blocks or", font=SMALL, fill=GREY)
d.text(((xs[0] + 6) * S, (Y2 + 24) * S), "greets: no model", font=SMALL, fill=GREY)
d.text(((xs[0] + 6) * S, (Y2 + 42) * S), "call is made.", font=SMALL, fill=GREY)

Y3, H3 = 372, 158
box(10, Y3, 420, H3, "Hybrid retrieval (used by search_guides)",
    ["BM25 + banking normaliser + typo correction", "dense: bge-small-en-v1.5 (vm02), 384-d", "Reciprocal Rank Fusion, k = 60, top 50 each",
     "rerank: feature score or MiniLM cross-encoder", "answerable only if top score >= 0.30"], "data")
box(446, Y3, 360, H3, "11 tools (role-checked in code)",
    ["guides: search, read, browse topic", "EMI and deposit calculators", "service status, transaction check",
     "account summary (signed-in customer)", "engineer only: RCA, log search"], "data")
box(822, Y3, 382, H3, "Fallbacks and hand-over",
    ["critic fails: revise and re-search", "still failing: extractive guide answer", "no guide, or an action asked:",
     "connect_to_agent if an engineer is on", "duty; cancelled if not accepted in 3 min"], "code")

Y4 = 548
d.rounded_rectangle([10 * S, Y4 * S, 1204 * S, (Y4 + 184) * S], radius=9 * S, outline=GOLD, width=2 * S)
d.text((24 * S, (Y4 + 10) * S), "Budgets and safeguards on every request", font=TITLE, fill=NAVY)
for i, line in enumerate(["Max 10 steps (2 kept for writer and critic), 12,000 tokens, max_tokens <= 1,024,",
                          "Qwen3 thinking mode off, duplicate-call guard, tool timeout 8 s",
                          "One active request per key (queue), 55 requests/min pacing, 429/503 retried after 2, 4, 8 s",
                          "JSON guard: constrained decoding, extraction, repair, pydantic validation, 2 retries with the error",
                          "Engineers see customer data masked on the server; nothing changes an account without a person"]):
    d.text((24 * S, (Y4 + 42 + i * 27) * S), line, font=BODY, fill=INK)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, optimize=True)
print("written:", OUT)
