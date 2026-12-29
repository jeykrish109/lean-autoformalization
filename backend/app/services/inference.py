"""Bounded process-local memoization of deterministic prompts only."""
from collections import OrderedDict
from threading import RLock

_lock = RLock()


def generate(owner, conversations, budget, sample=False):
    import torch
    tokenizer, model = owner.tokenizer, owner.model
    with _lock, torch.inference_mode():
        prompts = [tokenizer.apply_chat_template(c, tokenize=False, add_generation_prompt=True)
                   for c in conversations]
        cache = getattr(model, "_lean_answers", None)
        if cache is None:
            cache = model._lean_answers = OrderedDict()
        keys = [(budget, text) for text in prompts]
        found = {}
        for key in keys:
            if not sample and key in cache:
                cache.move_to_end(key)
                found[key] = cache[key]
        missing = list(dict.fromkeys(k for k in keys if k not in found))
        if missing:
            tokenizer.padding_side = "left"
            inputs = tokenizer([k[1] for k in missing], padding=True, return_tensors="pt").to(model.device)
            options = {"temperature": 0.8, "top_p": 0.95} if sample else {}
            ids = model.generate(**inputs, max_new_tokens=budget, do_sample=sample,
                                 pad_token_id=tokenizer.pad_token_id, **options)
            for key, row in zip(missing, ids, strict=True):
                answer = tokenizer.decode(row[inputs.input_ids.shape[1]:], skip_special_tokens=True).strip()
                found[key] = answer
                if not sample:
                    cache[key] = answer
                    if len(cache) > 256:
                        cache.popitem(last=False)
        return [found[k] for k in keys]
