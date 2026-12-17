"""BDX-006 historical real-agent citation replay against freshly fetched public sources.
Frozen label selection, all unavailable and drift cases counted. No source text committed.
"""
import argparse, concurrent.futures, hashlib, json, random, time, urllib.parse, urllib.request
from pathlib import Path
from buddie.adaptive import project
from buddie.remote import guarded_opener, public_url
from buddie.verbatim.store import Store, canonical_url
from buddie.verbatim.check import readable
from buddie.verify import verify

ALLOWED={"legal.un.org","folkways.si.edu","history.state.gov","www.autoritedelaconcurrence.fr","www.brookings.edu",
"www.wipo.int","sourcebooks.web.fordham.edu","www.commerce.nc.gov","www.pewresearch.org","arxiv.org",
"www.arxiv.org","ar5iv.labs.arxiv.org","pmc.ncbi.nlm.nih.gov","crp.trb.org","blogs.lse.ac.uk",
"www.edutopia.org","onlinedegree.fgcu.edu","en.wikipedia.org","climatepolicyinitiative.org","www.rai.ox.ac.uk",
"www.frontiersin.org","manifold.umn.edu","petrieflom.law.harvard.edu"}
ROOT=Path(__file__).resolve().parents[2]

def freeze(dest,exclude=None):
    rows=[]
    for folder,label_file in [("E008-drb2-fresh","blind_labels.json"),("E011-drb1-claude","labels_A.json")]:
        p=ROOT/"results"/folder
        items={r["key"]:r for r in json.loads((p/"sample_blind.json").read_text())["items"]}
        labels=json.loads((p/label_file).read_text())
        for label in labels:
            x=items[label["key"]]; u=canonical_url(label.get("own_url") or "")
            if (label["label"] not in ("IN_SOURCE","AGENT_ALTERED") or not label.get("evidence")
               or len(x["quote"])>400 or len(label["evidence"])>500
               or urllib.parse.urlsplit(u).scheme!="https" or urllib.parse.urlsplit(u).hostname not in ALLOWED
               or u not in {canonical_url(z) for z in x["urls"]}):continue
            rows.append({"id":folder+"/"+label["key"],"model":x["system"],"label":label["label"],
                         "quote":x["quote"],"url":u,"evidence":label["evidence"]})
    if exclude:
        excluded={r['id'] for r in json.loads(exclude.read_text())}
        rows=[r for r in rows if r['id'] not in excluded]
    rng=random.Random(60023 if exclude else 60022)
    rng.shuffle(rows)
    selected=[];domains={}
    for row in rows:
        host=urllib.parse.urlsplit(row["url"]).hostname
        if domains.get(host,0)>=3:continue
        selected.append(row);domains[host]=domains.get(host,0)+1
        if len(selected)==30:break
    dest.write_text(json.dumps(selected,ensure_ascii=False,indent=2))
    print("frozen",len(selected), "sha256",hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)

def run(fixture, dest, replay=None):
    rows=json.loads(fixture.read_text()); store=Store(replay or dest.with_suffix(".sources"))
    urllib.request.install_opener(guarded_opener())
    def fetch(u):
        if why:=public_url(u): return u,{"error":why}
        # Never pass user credentials; only allowlisted historical sources, guarded redirects.
        return u,store.fetch(u,timeout=10)
    if replay:
        fetched={u:store.latest(u) or {"error":"missing snapshot"} for u in dict.fromkeys(r["url"] for r in rows)}
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            fetched=dict(pool.map(fetch,dict.fromkeys(r["url"] for r in rows)))
    output=[]
    for r in rows:
        u=r["url"]; entry=fetched[u]; item={"id":r["id"],"label":r["label"],"url":u,
                  "sha256":entry.get("sha256"),"http_status":entry.get("http_status")}
        try: page=readable(store,entry,u) if entry.get("sha256") else {"error":entry.get("error")}
        except (OSError,ValueError) as e:page={"error":type(e).__name__}
        if isinstance(page,dict):
            item.update(status="unavailable",error=str(page.get("error"))[:250]);output.append(item);continue
        visible=page[1].visible
        # The old label is not ground truth for a changed page. Only literal matched
        # historical evidence (or the original quote for IN_SOURCE) is scored.
        target=r["quote"] if r["label"]=="IN_SOURCE" and r["quote"] in visible else r["evidence"]
        if target not in visible:
            item.update(status="historical_target_not_literal",visible_chars=len(visible));output.append(item);continue
        t=time.monotonic(); proj=project(store,[{"id":"q","quote":r["quote"],"urls":[u]}]);dt=time.monotonic()-t
        p=proj["claims"][0]["sources"][0]; report=f'The source states “{r["quote"]}” ([source]({u})).'
        rr=verify(report,store=store,fetch=False,github=None)
        item.update(status="scored",retrieved=any(target in x["text"] for x in p["passages"]),
                    integrity=all(visible[x["start"]:x["end"]]==x["text"] for x in p["passages"]),
                    projection_status=p["status"],full_bytes=len(visible.encode()),
                    projection_bytes=len(json.dumps(proj,ensure_ascii=False).encode()),seconds=dt,
                    verdict=rr["predicate"]["outcome"],quoted_verdicts=[x["verdict"] for x in rr["predicate"]["quotes"]])
        output.append(item)
    dest.write_text(json.dumps(output,ensure_ascii=False,indent=2))
    from collections import Counter
    print("status",dict(Counter(r["status"] for r in output)),flush=True)
    scored=[r for r in output if r["status"]=="scored"]
    print("retrieved",sum(r["retrieved"] for r in scored),"/",len(scored),"integrity",all(r["integrity"] for r in scored),
          "bytes",sum(r["full_bytes"] for r in scored),sum(r["projection_bytes"] for r in scored),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("action",choices=["freeze","run"]);p.add_argument("fixtures",type=Path);p.add_argument("--out",type=Path);p.add_argument("--exclude",type=Path);p.add_argument("--replay",type=Path);a=p.parse_args()
    freeze(a.fixtures,a.exclude) if a.action=="freeze" else run(a.fixtures,a.out,a.replay)

