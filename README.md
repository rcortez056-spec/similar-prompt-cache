# similar-prompt-cache

[![CI](https://github.com/rcortez056-spec/similar-prompt-cache/actions/workflows/ci.yml/badge.svg)](https://github.com/rcortez056-spec/similar-prompt-cache/actions/workflows/ci.yml)

A small cache for LLM calls. When a new prompt is nearly the same as one you already answered, it returns the saved answer instead of paying for another call. Its main job is the opposite one: **refusing a near match that would be wrong.** "Refund order 123" and "Refund order 456" differ by a single character, and serving one answer for the other is a bug, not a saving.

Python 3.11+, standard library only, no API key, no network.

## The idea

Two prompts match only if both of these hold:

1. **Similar enough.** Cosine similarity over word and word-pair counts is at or above a threshold (default 0.7).
2. **Nothing that matters changed.** The numbers, quoted text, negation words ("not", "never", "don't"...) and content words must be identical. Filler such as "please", "can you" or "how do I" may differ. "France" versus "Spain" may not.

## Install and use

```bash
pip install .
```

```python
from similar_prompt_cache import SimilarCache

cache = SimilarCache(threshold=0.7, ttl=3600, max_entries=1000, path="cache.jsonl")
ask = cache.wrap(my_model_function)      # my_model_function(prompt) -> answer

ask("How do I reset my password?")       # calls the model
ask("how can I reset my password")       # served from the cache
ask("Refund order 123 please")           # calls the model
ask("Refund order 456 please")           # calls the model again: the number differs
```

Also available: `cache.get(prompt)`, `cache.put(prompt, response)`, `cache.get_or_call(prompt, call)`, `cache.stats`. Pass a `namespace` (one per model or system prompt) so entries never match across them.

## Sample output

Real output of `python examples/demo.py` (the model is a fake function that counts its calls):

```
MODEL CALL  'How do I reset my password?'
from cache  'how can I reset my password'
MODEL CALL  'Refund order 123 please'
MODEL CALL  'Refund order 456 please'
MODEL CALL  'What is the capital of France?'
MODEL CALL  'What is the capital of Spain?'
from cache  "What's the capital of France?"
MODEL CALL  'Summarize this article'
MODEL CALL  'Do not summarize this article'

9 prompts, 7 model calls
{'hits': 2, 'exact_hits': 0, 'misses': 7, 'guard_blocked': 2, 'puts': 7, 'evictions': 0}
```

Check two prompts from the command line (exit code 0 for a hit, 1 for a miss):

```
$ similar-prompt-cache score "How do I reset my password?" "how can I reset my password"
similarity 0.727  guard ok  threshold 0.7  -> HIT

$ similar-prompt-cache score "Delete my account" "Do not delete my account"
similarity 0.745  guard differs  threshold 0.7  -> MISS (numbers, quoted text, negations or content words differ)
```

## Picking a threshold on your own prompts

`examples/pairs.jsonl` holds 40 labelled pairs (`a`, `b`, `same`). Run `similar-prompt-cache eval` on it, or on a file of your own prompts, to count right and wrong hits at each threshold:

```
$ similar-prompt-cache eval examples/pairs.jsonl
40 pairs  (a wrong hit is the costly one: it serves an answer to a different question)
threshold  right hits      wrong hits
0.6          12 of 15        1 of 25
0.7          11 of 15        0 of 25
0.8           5 of 15        0 of 25
0.9           3 of 15        0 of 25
```

## Honest limits

- **Not semantic.** Similarity is plain text overlap, not embeddings. "cancel my order" and "stop my purchase" do not match, and neither do any two prompts that say the same thing in different words. You get fewer hits than an embedding cache would give.
- **The guard is strict on purpose.** Because content words must be identical, a prompt with one extra word ("export my data" versus "export my data to CSV") is a miss. That costs some hits and avoids wrong ones.
- **The 40 pairs were written by the author with these rules in mind.** They are a sanity check and a template for your own data, not a benchmark. The 0.7 default came from them, so measure on your own prompts before trusting it.
- **Word order is only weakly checked.** "Convert 10 USD to EUR" and "Convert 10 EUR to USD" use the same words; they are told apart only by the word-pair similarity (0.67, a miss at the default threshold). A lower threshold would let that pair through.
- **Linear scan.** Every lookup compares against all entries in the namespace, so keep `max_entries` modest (the default is 1000). There is no index.
- **Not a model.** It does not know whether a cached answer is still correct. Use `ttl` for answers that go stale, and a separate `namespace` per model or system prompt.
- **File storage is a simple append-only JSONL file** with no locking across processes. Responses must be JSON-serializable to use `path`.
- Tested with a fake model only. It has not been run against a live LLM API.

## Tests

```bash
python -W error -m unittest discover -s tests -t . -v
```

21 tests cover matching, the guard, TTL, eviction, namespaces, file loading and the CLI. CI runs them on Python 3.11, 3.12 and 3.13.

## License

MIT. Copyright (c) 2026 Ramon Cortez.
