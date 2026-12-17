"""Bounded, offline, advisory retrieval from caller-selected web snapshots.

No model, fetch, verification verdict, truth inference or publication authority.
Offsets refer to Buddie's visible (normalized) text layer, not raw HTML bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from buddie.verbatim.check import readable
from buddie.verbatim.store import Store, canonical_url, check_time

MAX_VISIBLE = 250_000
MAX_RAW = 2 * 1024 * 1024
MAX_PAIRS = 32
MAX_PASSAGE = 600
MAX_CANDIDATES = 3
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_BOUNDARY = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])")
_SHA = re.compile(r"[0-9a-f]{64}")

def _words(text):
    return set(_WORD.findall(text.casefold()))

def _score(query, candidate):
    q, c = _words(query), _words(candidate)
    overlap = len(q & c)
    return 2 * overlap / (len(q) + len(c)) if overlap >= 2 else 0.0

def _rank(visible, quote):
    result = []
    start = 0
    limited = False
    for m in _BOUNDARY.finditer(visible + " "):
        check_time()
        end = min(m.start(), len(visible))
        piece = visible[start:end]
        a = start + len(piece) - len(piece.lstrip())
        b = start + len(piece.rstrip())
        start = m.end()
        if a >= b:
            continue
        passage = visible[a:b]
        exact = quote in passage
        score = _score(quote, passage)
        if not exact and score < .50:
            continue
        if len(passage) > MAX_PASSAGE:
            limited = True
            continue
        result.append((exact, score, a, b))
    # A final fragment without sentence punctuation is common in tables and plain text.
    if start < len(visible):
        passage = visible[start:].strip()
        a = visible.find(passage, start)
        if passage and (quote in passage or _score(quote, passage) >= .50):
            if len(passage) <= MAX_PASSAGE:
                result.append((quote in passage, _score(quote, passage), a, a+len(passage)))
            else:
                limited = True
    # Exact multi-sentence quotations may cross a segmentation boundary.
    if not any(exact for exact, _, _, _ in result):
        at = visible.find(quote)
        if at >= 0:
            if len(quote) <= MAX_PASSAGE:
                result.append((True, 1.0, at, at+len(quote)))
            else:
                limited = True
    result.sort(key=lambda x: (-x[0], -x[1], x[2]))
    seen, passages = set(), []
    for exact, score, a, b in result:
        text = visible[a:b]
        if text in seen:
            continue
        seen.add(text)
        if len(passages) < MAX_CANDIDATES:
            passages.append({"start":a,"end":b,"text":text,"exact_substring":exact})
    return passages, limited or len(seen) > MAX_CANDIDATES

class _Pinned:
    def __init__(self, data):
        self.data = data

    def read(self, sha):
        return self.data

def _source(store, url, quote, max_visible):
    out = {"url":url,"status":"unavailable","passages":[]}
    try:
        # Never fetch, never fall back to another source or an older snapshot.
        entry = store.latest(url)
        if not entry or entry.get("github_source"):
            return out
        sha = entry.get("sha256")
        if not isinstance(sha,str) or not _SHA.fullmatch(sha):
            return out
        out["sha256"] = sha
        with (store.snapshots / sha).open("rb") as f:
            data = f.read(MAX_RAW+1)
        if len(data) > MAX_RAW:
            return dict(out,status="limit")
        if hashlib.sha256(data).hexdigest() != sha:
            return out
        got = readable(_Pinned(data), entry, url)
        if isinstance(got,dict):
            return out
        visible = got[1].visible
    except (OSError,ValueError,TypeError,KeyError):
        return out
    if len(visible)>max_visible:
        return dict(out,status="limit")
    passages, limited = _rank(visible,quote)
    return dict(out,status="limit" if limited else "candidates" if passages else "no_candidates",
                passages=passages,visible_chars=len(visible))

def project(store: Store, claims: list[dict], *, max_visible: int=MAX_VISIBLE) -> dict:
    """Explicit claim IDs, quote strings, and cited URLs; no source discovery.
    
    Each cited source has its own row, including unavailable or budget-limited
    sources. The supplied set is not necessarily complete. Top-k results are
    not proof of absence or consistency; use the full verifier for acceptance.
    """
    if type(max_visible) is not int or not 1<=max_visible<=MAX_VISIBLE:
        raise ValueError("invalid visible budget")
    if not isinstance(claims,list) or len(claims)>MAX_PAIRS:
        raise ValueError("too many claims")
    checked, ids, pairs = [],set(),0
    for c in claims:
        if not isinstance(c,dict):
            raise ValueError("invalid claim")
        cid, quote, urls = c.get("id"),c.get("quote"),c.get("urls")
        if not isinstance(cid,str) or not cid or len(cid)>80 or cid in ids:
            raise ValueError("invalid or duplicate claim id")
        if not isinstance(quote,str) or not quote.strip() or len(quote)>4096:
            raise ValueError("invalid quotation")
        if not isinstance(urls,list):
            raise ValueError("invalid sources")
        pairs += len(urls)
        if pairs>MAX_PAIRS:
            raise ValueError("too many claim-source pairs")
        for u in urls:
            if not isinstance(u,str) or len(u)>2048:
                raise ValueError("invalid URL")
            p=urlsplit(u)
            if p.scheme not in ("http","https") or not p.hostname or p.username or p.password:
                raise ValueError("invalid source URL")
        ids.add(cid)
        checked.append((cid,quote,list(dict.fromkeys(canonical_url(u) for u in urls))))
    return {"schema":"buddie.adaptive-evidence/v1","authority":"none","exhaustive":False,
            "claims":[{"id":cid,"sources":[_source(store,u,q,max_visible) for u in urls]} for cid,q,urls in checked]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store",required=True)
    parser.add_argument("--claims",required=True,type=Path)
    args=parser.parse_args()
    with args.claims.open("rb") as f:
        data=f.read(256*1024+1)
    if len(data)>256*1024:
        parser.error("claims input too large")
    print(json.dumps(project(Store(args.store),json.loads(data)),ensure_ascii=False))

if __name__=="__main__":
    main()

