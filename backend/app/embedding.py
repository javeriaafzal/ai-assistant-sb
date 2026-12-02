import hashlib
import os
import re
from functools import lru_cache

from openai import OpenAI

AI_MODE = os.getenv("AI_MODE", "mock")
EMBEDDING_MODEL = "mock-hash-v2" if AI_MODE == "mock" else os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
STOP_WORDS = set("i you a a an the and or when what can my is are do to of at for about your how does it in".split())


@lru_cache
def client():
    return OpenAI(timeout=5.0, max_retries=0)


def embed(content):
    if AI_MODE == "openai":
        return client().embeddings.create(model=EMBEDDING_MODEL, input=content).data[0].embedding
    if AI_MODE != "mock":
        raise ValueError("AI_MODE must be mock or openai")
    vector = [0.0] * 512
    for word in re.findall(r"[a-z0-9]+", content.lower().replace("pick up", "pickup")):
        word = word.removesuffix("s")
        if word in STOP_WORDS:
            continue
        index = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big") % 512
        vector[index] += 1.0
    return vector if any(vector) else [1.0] + vector[1:]
