"""Quick connectivity check for the course endpoints configured in .env.

    python check_endpoints.py
"""
import json
import time

import httpx

from helpdesk.config import settings


def check_embeddings():
    if not (settings.embed_base_url and settings.embed_model):
        return print("Embeddings: not configured (EMBED_BASE_URL / EMBED_MODEL). Offline LSA vectors will be used.")
    key = settings.embed_api_key or settings.llm_api_key
    t = time.perf_counter()
    try:
        r = httpx.post(settings.embed_base_url + "/embeddings", timeout=30, verify=settings.verify(settings.embed_ca_cert),
                       headers={"Authorization": f"Bearer {key}"}, json={"model": settings.embed_model, "input": ["test chunk", "test query"]})
        r.raise_for_status()
        dims = len(r.json()["data"][0]["embedding"])
        print(f"Embeddings: OK  {settings.embed_model}  {dims} dims  {1000 * (time.perf_counter() - t):.0f} ms")
    except Exception as error:
        print(f"Embeddings: FAILED  {type(error).__name__}: {error}")


def check_chat():
    if not settings.llm_base_url:
        return print("Chat model: not configured (LLM_BASE_URL). The app will run in offline simulator mode.")
    t = time.perf_counter()
    body = {"model": settings.llm_model, "max_tokens": 40, "temperature": 0,
            "messages": [{"role": "user", "content": 'Reply with only this JSON: {"ok": true}'}]}
    if settings.llm_json_mode == "json_object":
        body["response_format"] = {"type": "json_object"}
    try:
        r = httpx.post(settings.llm_base_url + "/chat/completions", timeout=60, verify=settings.verify(settings.llm_ca_cert),
                       headers={"Authorization": f"Bearer {settings.llm_api_key}"}, json=body)
        if r.status_code == 400 and "response_format" in body:
            print("Chat model: server rejected response_format; set LLM_JSON_MODE=none in .env")
            body.pop("response_format")
            r = httpx.post(settings.llm_base_url + "/chat/completions", timeout=60, verify=settings.verify(settings.llm_ca_cert),
                           headers={"Authorization": f"Bearer {settings.llm_api_key}"}, json=body)
        r.raise_for_status()
        data = r.json()
        print(f"Chat model: OK  {data.get('model', settings.llm_model)}  {1000 * (time.perf_counter() - t):.0f} ms  "
              f"reply={json.dumps(data['choices'][0]['message']['content'])[:80]}  usage={data.get('usage')}")
        models = httpx.get(settings.llm_base_url + "/models", timeout=20, verify=settings.verify(settings.llm_ca_cert),
                           headers={"Authorization": f"Bearer {settings.llm_api_key}"})
        if models.status_code == 200:
            print("  models on server:", ", ".join(m["id"] for m in models.json().get("data", [])))
    except Exception as error:
        print(f"Chat model: FAILED  {type(error).__name__}: {error}")


if __name__ == "__main__":
    check_embeddings()
    check_chat()
