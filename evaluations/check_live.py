"""Smoke-test a running stack and measure serial non-AI catalogue latency."""
from json import dumps, loads
from math import ceil
from time import perf_counter
from urllib.request import Request, urlopen


def call(path, data=None, headers=None):
    request = Request("http://127.0.0.1:8000" + path,
                      data=None if data is None else dumps(data).encode(),
                      headers={"Content-Type": "application/json", **(headers or {})})
    with urlopen(request, timeout=30) as response:
        return loads(response.read())


def run():
    tenant = "little-bakery"
    token = call("/v1/sessions", {"public_id": tenant, "embed_origin": "http://localhost:5173"})["token"]
    headers = {"Authorization": "Bearer " + token, "X-Business": tenant}
    samples = []
    for _ in range(50):
        started = perf_counter()
        catalogue = call("/v1/products", headers=headers)
        samples.append((perf_counter() - started) * 1000)
    verified = {p["id"]: p for p in catalogue}
    chat_start = perf_counter()
    recommendation = call("/v1/chat", {"message": "I need a cake for 15 people under $80."}, headers)
    cards = recommendation["product_cards"]
    assert cards and all(verified[p["id"]] == p and p["price_minor"] < 8000
                         and p["attributes"]["servings"] >= 15 for p in cards)
    follow_up = call("/v1/chat", {"message": "Does the chocolate one contain peanuts?"}, headers)
    assert "unknown" in follow_up["message"].lower()
    faq = call("/v1/chat", {"message": "When can I pick up my order?"}, headers)
    assert "Pickup FAQ" in faq["sources"]
    print(f"Catalogue p95 across 50 serial GETs: {sorted(samples)[ceil(len(samples) * 0.95) - 1]:.1f} ms")
    print(f"Recommendation, follow-up, and FAQ passed in {perf_counter() - chat_start:.2f} s")


if __name__ == "__main__":
    run()
