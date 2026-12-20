"""Wrap a fake model with the cache and count how many times the model is really called.

No API key, no network: `fake_model` stands in for any function that takes a prompt and returns text.
"""

from similar_prompt_cache import SimilarCache

calls = 0


def fake_model(prompt: str) -> str:
    global calls
    calls += 1
    return f"answer #{calls} to: {prompt}"


cache = SimilarCache()
ask = cache.wrap(fake_model)

prompts = [
    "How do I reset my password?",
    "how can I reset my password",         # reworded filler -> served from cache
    "Refund order 123 please",
    "Refund order 456 please",              # different number -> must call the model
    "What is the capital of France?",
    "What is the capital of Spain?",        # different content word -> must call the model
    "What's the capital of France?",        # same question -> served from cache
    "Summarize this article",
    "Do not summarize this article",        # negation -> must call the model
]
for prompt in prompts:
    before = calls
    answer = ask(prompt)
    print(f"{'MODEL CALL' if calls > before else 'from cache':<11} {prompt!r}")

print(f"\n{len(prompts)} prompts, {calls} model calls")
print(cache.stats)
