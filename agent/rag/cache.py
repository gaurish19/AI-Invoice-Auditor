import hashlib
import json
import os
import redis

redis_client = redis.Redis(
    host=os.environ.get("REDIS_HOST", "redis"),
    port=int(os.environ.get("REDIS_PORT", 6379)),
    decode_responses=True,
)

TRANSLATION_TTL_SECONDS = 60 * 60 * 24
LLM_TTL_SECONDS = 60 * 60 * 24


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def get_cached_llm_response(prompt: str) -> str | None:
    return redis_client.get(f"llm:{_hash(prompt)}")


def set_cached_llm_response(prompt: str, response: str) -> None:
    redis_client.setex(f"llm:{_hash(prompt)}", LLM_TTL_SECONDS, response)


def get_cached_translation(text: str) -> dict | None:
    cached = redis_client.get(f"translate:{_hash(text)}")
    return json.loads(cached) if cached else None


def set_cached_translation(text: str, language: str, translated: str, confidence: float) -> None:
    payload = json.dumps({"language": language, "translated": translated, "confidence": confidence})
    redis_client.setex(f"translate:{_hash(text)}", TRANSLATION_TTL_SECONDS, payload)


def cached_llm_invoke(model, prompt: str) -> str:
    cached = get_cached_llm_response(prompt)
    if cached is not None:
        return cached
    response = model.invoke(prompt).content.strip()
    set_cached_llm_response(prompt, response)
    return response
