"""Globally deduplicated segmented inference."""
from .dynamic import normalize_dynamic, restore_dynamic
from .quality import valid
from ..pipeline import _translate_resilient

def translate_dynamic_segments(engine, texts, src, tgt, log=print, batch=64):
    plans = [normalize_dynamic(t) if src == "en" else (t,None) for t in texts]
    unique = list(dict.fromkeys(t for t,_ in plans))
    cache = {}
    for i in range(0,len(unique),batch):
        chunk = unique[i:i+batch]
        cache.update(zip(chunk,_translate_resilient(engine,chunk,src,tgt,log)))
    out = [restore_dynamic(t,cache[n],num) for t,(n,num) in zip(texts,plans)]
    retry = [i for i,t in enumerate(texts) if not valid(t,out[i])]
    for j in range(0,len(retry),batch):
        ids = retry[j:j+batch]
        results = _translate_resilient(engine,[texts[i] for i in ids],src,tgt,log)
        for i,v in zip(ids,results):
            out[i] = v if valid(texts[i],v) else None
    log(f"Fallback dynamic: {len(texts)} -> {len(unique)}; retries: {len(retry)}")
    return out
