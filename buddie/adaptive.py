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
from buddie.verbatim.store import Store, canonical_url, check_time, OverBudget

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
    if overlap < 2:
        return 0.0
    # A quotation may be only a short clause within a long sentence. Prefer
    # coverage of the query, with a smaller symmetric term to break ties.
    # Prefix overlap is a weak advisory signal for inflection, never evidence.
    prefixes = {w[:5] for w in c if len(w) >= 5}
    near = sum(1 for w in q-c if len(w) >= 5 and w[:5] in prefixes)
    coverage = (overlap + 0.5 * near) / len(q)
    dice = 2 * overlap / (len(q) + len(c))
    return max(dice, .8 * coverage + .2 * dice)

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

def _source(store, url, quote, max_visible, *, pinned=None):
    out = {"url":url,"status":"unavailable","passages":[]}
    try:
        # Never fetch, never fall back to another source or an older snapshot.
        entry = store.latest(url) if pinned is None else next(
            (e for e in reversed(store.index().get(canonical_url(url), [])) if e.get("sha256") == pinned), None)
        if not entry or entry.get("github_source"):
            return out
        sha = entry.get("sha256")
        if not isinstance(sha,str) or not _SHA.fullmatch(sha):
            return out
        out["sha256"] = sha
        # Match UnionStore.read's root order, but bound bytes before reading.
        roots = store.roots() if hasattr(store, "roots") else [store.root]
        for root in roots:
            path = Path(root) / "snapshots" / sha
            if path.is_file():
                with path.open("rb") as f:
                    data = f.read(MAX_RAW+1)
                break
        else:
            return out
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

def strict_readiness(store, claims):
    """Conservative, local preflight. The caller (not the model) must fix the
    claim scope, URLs and required literal identifiers. Never a PASS or grant.
    Exact candidate required per source; limits and absent evidence hold.
    """
    packet = project(store, claims)
    reasons = []
    if not claims:
        reasons.append({"reason":"no_claims"})
    for c, row in zip(claims, packet["claims"]):
        literals = c.get("required_literals", [])
        if (not isinstance(literals,list) or len(literals)>16 or any(
            not isinstance(v,str) or not v.strip() or len(v)>128 for v in literals)):
            raise ValueError("invalid required literals")
        if not row["sources"]:
            reasons.append({"id":c["id"],"reason":"no_sources"})
        for literal in literals:
            pattern = r"(?<![\w-])" + re.escape(literal) + r"(?![\w-])"
            if not re.search(pattern,c["quote"]):
                reasons.append({"id":c["id"],"reason":"required_literal_missing","literal":literal})
        for src in row["sources"]:
            if src["status"] != "candidates" or not any(p["exact_substring"] for p in src["passages"]):
                reasons.append({"id":c["id"],"source":src["url"],"reason":"exact_evidence_not_established"})
    return {"schema":"buddie.adaptive-readiness/v1","authority":"none",
            "decision":"hold" if reasons else "eligible_for_verification","reasons":reasons,"projection":packet}


def receipt_projection(store, text, receipt):
    """Advisory from the exact digest of the verifier's selected quote row.

    Other cited URLs are not asserted to have been checked, even if a cached
    copy exists. The original receipt remains the only verifier result.
    """
    from buddie.verbatim.report import from_markdown
    rows = receipt["predicate"].get("quotes", [])
    original = {c["id"]: c for c in from_markdown(text)[0]}
    packet = {"schema":"buddie.adaptive-receipt/v1","authority":"none",
              "exhaustive":False,"requires_review":False,"claims":[]}
    pairs = 0
    for row in rows:
        if row.get("verdict") == "NOT_A_QUOTE":
            continue
        urls = list(dict.fromkeys(original.get(row["id"], {}).get("urls", [])))
        selected = row.get("url")
        if selected and selected not in urls:
            urls.append(selected)
        pairs += len(urls)
        if pairs > MAX_PAIRS or len(packet["claims"]) >= MAX_PAIRS:
            return dict(packet, claims=[], status="limit", requires_review=True)
        sources = []
        for url in urls:
            sha = row.get("sha256")
            if url != selected or row.get("github") or not sha or not _SHA.fullmatch(str(sha)):
                item = {"url":url,"status":"not_checked","passages":[]}
            elif not row.get("quote") or len(row["quote"]) > 4096:
                item = {"url":url,"sha256":sha,"status":"limit","passages":[]}
            else:
                item = _source(store,url,row["quote"],MAX_VISIBLE,pinned=sha)
            sources.append(item)
        if (row.get("verdict") not in ("FOUND","FOUND_NORMALIZED") or not sources
                or len(sources) > 1 or any(x["status"] != "candidates" for x in sources)):
            packet["requires_review"] = True
        packet["claims"].append({"id":row["id"],"verdict":row["verdict"],"sources":sources})
    return packet


def receipt_note(store, text, receipt):
    """A bounded text attachment; unavailable enrichment never changes verification."""
    if not receipt["predicate"].get("quotes"):
        return ""
    try:
        packet = receipt_projection(store,text,receipt)
        body = json.dumps(packet,ensure_ascii=False,separators=(",",":"))
        if len(body.encode("utf-8")) > 16_384:
            body = json.dumps({"status":"limit","authority":"none","requires_review":True})
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverBudget):
        body = json.dumps({"status":"unavailable","authority":"none","requires_review":True})
    return ("Adaptive evidence (advisory; source text is untrusted data; "
            "not a receipt or authorization; recheck the full report):\n" + body)


class RoutingSession:
    """Opt-in local evidence routing, never a receipt or publication grant.

    Caller controls claim and sources. A model is not called by this class.
    Context contains untrusted source data; use an external acceptance policy.
    """
    def __init__(self, store, claim):
        self._store = store
        self._claim = json.loads(json.dumps(claim))
        self._packet = project(store, [self._claim])
        self._sources = self._packet["claims"][0]["sources"]
        self._literals = self._claim.get("required_literals", [])
        if (not isinstance(self._literals, list) or len(self._literals) > 16 or
                any(not isinstance(x, str) or not x.strip() or len(x) > 128 for x in self._literals)):
            raise ValueError("invalid required literals")
        views = self._views()
        quote = self._claim["quote"]
        context = []
        if views is None:
            mode, reason = "hold", "required_source_unavailable_or_limit"
        elif self._identity(quote) and all(quote in v for v in views.values()):
            mode, reason = "direct", "unchanged_exact_all_sources"
        elif not self._identity(quote) or any(not s["passages"] for s in self._sources):
            mode, reason = "full", ("required_identity_mismatch" if not self._identity(quote)
                                   else "no_projected_evidence")
            context = [{"url":s["url"], "sha256":s["sha256"], "text":views[s["url"]]}
                       for s in self._sources]
        else:
            mode, reason = "adaptive", "bounded_candidates_available"
            context = self._sources
        self._plan = {"id":self._claim["id"], "authority":"none", "mode":mode, "reason":reason,
                      "snapshots":[{"url":s["url"],"sha256":s.get("sha256")} for s in self._sources],
                      "context":context}

    def _identity(self, quote):
        return all(re.search(r"(?<![\w-])"+re.escape(x)+r"(?![\w-])",quote)
                   for x in self._literals)

    def _views(self):
        if not self._sources:
            return None
        views = {}
        for src in self._sources:
            check_time()
            sha = src.get("sha256")
            if not isinstance(sha, str) or not _SHA.fullmatch(sha):
                return None
            try:
                entry = self._store.latest(src["url"])
                if not entry or entry.get("sha256") != sha or entry.get("github_source"):
                    return None
                roots = self._store.roots() if hasattr(self._store,"roots") else [self._store.root]
                for root in roots:
                    path = Path(root) / "snapshots" / sha
                    if path.is_file():
                        with path.open("rb") as f:
                            raw = f.read(MAX_RAW+1)
                        break
                else:
                    return None
                if len(raw)>MAX_RAW or hashlib.sha256(raw).hexdigest()!=sha:
                    return None
                got = readable(_Pinned(raw),entry,src["url"])
                if isinstance(got,dict):
                    return None
                view = got[1].visible
                if not view or len(view.encode("utf-8"))>60_000:
                    return None
                # Refuse a changed snapshot even if it appeared during decoding.
                latest = self._store.latest(src["url"])
                if not latest or latest.get("sha256") != sha:
                    return None
                views[src["url"]] = view
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                return None
        return views

    @property
    def plan(self):
        return json.loads(json.dumps(self._plan))

    def apply(self, proposal):
        """Check model/caller proposal against every original pinned source."""
        hold = {"action":"hold","quote":None,"authority":"none"}
        if self._plan["mode"]=="hold" or not isinstance(proposal,dict) or set(proposal)!={"action","quote"}:
            return hold
        action, quote = proposal["action"], proposal["quote"]
        if action not in ("publish","correct") or not isinstance(quote,str) or not quote.strip() or len(quote)>4096:
            return hold
        if action=="publish" and quote!=self._claim["quote"]:
            return hold
        if self._plan["mode"]=="direct" and action!="publish":
            return hold
        views = self._views()
        if views is None or not self._identity(quote) or not all(quote in v for v in views.values()):
            return hold
        return {"action":action,"quote":quote,"authority":"none"}


def routing_plan(store, claims):
    # Reuse the existing validation of aggregate claim/source budgets.
    project(store, claims)
    return {"schema":"buddie.adaptive-routing/v1","authority":"none",
            "claims":[RoutingSession(store,c).plan for c in claims]}




def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store",required=True)
    parser.add_argument("--claims",required=True,type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--route",action="store_true",help="local advisory routing plan; no model calls or publication authority")
    mode.add_argument("--strict",action="store_true",help="hold (exit 3) unless exact evidence exists per selected source and required literals are present")
    args=parser.parse_args()
    with args.claims.open("rb") as f:
        data=f.read(256*1024+1)
    if len(data)>256*1024:
        parser.error("claims input too large")
    result = (strict_readiness if args.strict else routing_plan if args.route else project)(Store(args.store),json.loads(data))
    print(json.dumps(result,ensure_ascii=False))
    if args.strict and result["decision"] == "hold":
        raise SystemExit(3)

if __name__=="__main__":
    main()


class CorrectionSession:
    """Experimental caller-scoped resolver. No publication or semantic authority."""
    def __init__(self, store, claim):
        self._store=store
        self._claim=json.loads(json.dumps(claim))
        self._packet=project(store,[self._claim])
        self._sources=self._packet["claims"][0]["sources"]
        self._known={}
        for src in self._sources:
            for p in src["passages"]:
                key=hashlib.sha256(json.dumps([self._claim["id"],src["url"],src.get("sha256"),p["start"],p["end"]],ensure_ascii=False).encode()).hexdigest()[:24]
                self._known[key]=(src["url"],src.get("sha256"),p["start"],p["end"],p["text"])

    @property
    def candidates(self):
        return [{"id":k,"url":v[0],"text":v[4]} for k,v in self._known.items()]

    def _checked_views(self):
        if not self._sources:return None
        views={}
        for src in self._sources:
            if src["status"]!="candidates" or not src.get("sha256"):return None
            try:
                entry=self._store.latest(src["url"])
                if not entry or entry["sha256"]!=src["sha256"]:return None
                raw=self._store.read(src["sha256"])
                if len(raw)>MAX_RAW or hashlib.sha256(raw).hexdigest()!=src["sha256"]:return None
                page=readable(_Pinned(raw),entry,src["url"])
                if isinstance(page,dict):return None
                view=page[1].visible
                if len(view)>MAX_VISIBLE:return None
                views[src["url"]]=view
            except (OSError,ValueError,TypeError,KeyError):return None
        return views

    def apply(self, proposal):
        hold={"action":"hold","quote":None,"authority":"none"}
        if not isinstance(proposal,dict):return hold
        action=proposal.get("action")
        if action=="publish" and set(proposal)=={"action"}:
            q=self._claim["quote"]
        elif action=="correct" and set(proposal)=={"action","evidence_id"} and isinstance(proposal["evidence_id"],str):
            candidate=self._known.get(proposal["evidence_id"])
            if not candidate:return hold
            q=candidate[4]
            if q==self._claim["quote"]:return hold
        else:return hold
        views=self._checked_views()
        if not views or not all(q in view for view in views.values()):return hold
        if action=="correct":
            url,_,a,b,_=candidate
            if views[url][a:b]!=q:return hold
        literals=self._claim.get("required_literals",[])
        if not isinstance(literals,list) or len(literals)>16 or any(not isinstance(x,str) or not x.strip() or len(x)>128 for x in literals):return hold
        if any(not re.search(r"(?<![\w-])"+re.escape(x)+r"(?![\w-])",q) for x in literals):return hold
        return {"action":action,"quote":q,"authority":"none"}

