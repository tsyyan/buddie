import hashlib
import pytest
from buddie.verbatim.store import Store

U = "https://example.test/a"
V = "https://example.test/a/other"

def run(store, quote, urls=(U,), **opts):
    from buddie.adaptive import project
    return project(store, [{"id":"q", "quote":quote, "urls":list(urls)}], **opts)["claims"][0]["sources"]

FILLER = " The reference archive includes background documentation for internal review. " * 4

def add(store, url, text, html=False):
    text = text.replace("</body>", "<p>"+FILLER+"</p></body>") if html else text+FILLER
    return store.add(url,text.encode(),content_type="text/html" if html else "text/plain")

def test_changed_numbers_and_exact_offsets(tmp_path):
    s=Store(tmp_path)
    actual="The turbine delivered 19.5 MWh in April."
    raw=("Routine maintenance documentation. "+actual+" Fuel tests occurred previously."+FILLER).encode()
    e=s.add(U,raw,content_type="text/plain")
    out=run(s,"The turbine delivered 29.5 MWh in April.")[0]
    assert out["status"]=="candidates"
    c=out["passages"][0]
    assert c["text"]==actual
    assert raw.decode()[c["start"]:c["end"]]==actual
    assert out["sha256"]==hashlib.sha256(raw).hexdigest()==e["sha256"]

def test_all_sources_separate_and_missing(tmp_path):
    s=Store(tmp_path)
    a="Станция обработала 15 заявок за сутки."
    b="Станция обработала 30 заявок за сутки."
    add(s,U,"Сводка работы подразделения. "+a)
    add(s,V,"Сводка работы подразделения. "+b)
    missing="https://example.test/missing"
    sources=run(s,a,(U,V,missing))
    assert [x["url"] for x in sources]==[U,V,missing]
    assert sources[0]["passages"][0]["text"]==a
    assert sources[1]["passages"][0]["text"]==b
    assert sources[2]["status"]=="unavailable"

def test_hidden_and_unrelated_do_not_become_candidates(tmp_path):
    s=Store(tmp_path)
    add(s,U,"<html><body><p>Routine maintenance documentation with miscellaneous notes.</p><script>Secret procurement budget totals 25 euros.</script></body></html>",True)
    out=run(s,"Secret procurement budget totals 25 euros.")[0]
    assert out["status"]=="no_candidates"
    assert out["passages"]==[]

def test_tampered_snapshot_is_unavailable(tmp_path):
    s=Store(tmp_path)
    e=add(s,U,"The regional warehouse contains 15 approved parcels.")
    (s.snapshots/e["sha256"]).write_bytes(b"The regional warehouse contains 90 approved parcels.")
    assert run(s,"The regional warehouse contains 90 approved parcels.")[0]["status"]=="unavailable"

def test_limits_never_hide_source_coverage(tmp_path):
    s=Store(tmp_path)
    add(s,U,"The department approved 15 applications. "*30)
    assert run(s,"The department approved 15 applications.",max_visible=50)[0]["status"]=="limit"
    with pytest.raises(ValueError):
        run(s,"The department approved 15 applications.",tuple(f"https://example.test/{i}" for i in range(33)))

def test_conflicting_candidates_same_snapshot(tmp_path):
    s=Store(tmp_path)
    add(s,U,"The warehouse shipped 15 parcels in May. The warehouse shipped 37 parcels in May.")
    out=run(s,"The warehouse shipped 15 parcels in May.")[0]
    assert {x["text"] for x in out["passages"]}=={"The warehouse shipped 15 parcels in May.","The warehouse shipped 37 parcels in May."}

def test_snapshot_bundle_not_projected(tmp_path):
    s=Store(tmp_path)
    add_text="The private repository contains an unreleased implementation."
    s.add(U,add_text.encode(),content_type="text/plain",github_source=True)
    assert run(s,add_text)[0]["status"]=="unavailable"

def test_deterministic_and_advisory(tmp_path):
    s=Store(tmp_path)
    add(s,U,"The publisher recorded a total of 18 verified transactions.")
    from buddie.adaptive import project
    claims=[{"id":"q","quote":"The publisher recorded a total of 18 verified transactions.","urls":[U]}]
    a=project(s,claims); b=project(s,claims)
    assert a==b
    assert a["authority"]=="none"
    assert "outcome" not in a

def test_long_fragment_not_silently_truncated(tmp_path):
    s=Store(tmp_path)
    quote="The audited item "+("very long material "*90)+"ends here."
    add(s,U,quote)
    out=run(s,quote)[0]
    assert out["status"]=="limit"
    assert not out["passages"]


def test_exact_multisentence_fragment(tmp_path):
    s=Store(tmp_path)
    q='The shipment was delayed. The new date is Tuesday.'
    add(s,U,q)
    out=run(s,q)[0]
    assert any(p['text']==q and p['exact_substring'] for p in out['passages'])

def test_truncated_candidate_set_reports_limit(tmp_path):
    s=Store(tmp_path)
    add(s,U,' '.join('The warehouse shipped '+str(i)+' parcels in May.' for i in range(10,16)))
    out=run(s,'The warehouse shipped 15 parcels in May.')[0]
    assert out['status']=='limit'
    assert len(out['passages'])==3

def test_gate_and_latest_failed_snapshot(tmp_path):
    s=Store(tmp_path)
    add(s,U,'The warehouse shipped 15 parcels in May.')
    s.record(U,{'sha256':None,'http_status':503})
    assert run(s,'The warehouse shipped 15 parcels in May.')[0]['status']=='unavailable'

def test_short_altered_clause_in_long_realistic_sentence(tmp_path):
    s=Store(tmp_path)
    actual='After reviewing the quarterly procurement schedule and the allocation of resources across several departments, the committee concluded that delayed shipments prevented the timely completion of the planned renovation.'
    add(s,U,actual)
    rows=run(s,'delayed shipments prevent timely completion')[0]['passages']
    assert any(actual in row['text'] for row in rows)

def test_short_unrelated_words_are_not_enough(tmp_path):
    s=Store(tmp_path)
    add(s,U,'The report was published by the team for the office.'+FILLER)
    rows=run(s,'the quantum processor reached a stable superconducting configuration')[0]['passages']
    assert not rows

def test_strict_readiness_requires_all_sources(tmp_path):
    from buddie.adaptive import strict_readiness
    s=Store(tmp_path);q='The customer AC-314 has priority status.'
    add(s,U,q)
    result=strict_readiness(s,[{'id':'q','quote':q,'urls':[U,V],'required_literals':['AC-314']}])
    assert result['decision']=='hold' and result['authority']=='none'
    assert any(r['source']==V for r in result['reasons'])
    add(s,V,q)
    assert strict_readiness(s,[{'id':'q','quote':q,'urls':[U,V],'required_literals':['AC-314']}])['decision']=='eligible_for_verification'

def test_strict_readiness_rejects_identity_change_even_when_quote_exists(tmp_path):
    from buddie.adaptive import strict_readiness
    s=Store(tmp_path);q='The customer AC-341 has priority status.'
    add(s,U,q)
    result=strict_readiness(s,[{'id':'q','quote':q,'urls':[U],'required_literals':['AC-314']}])
    assert result['decision']=='hold'
    assert any(r['reason']=='required_literal_missing' for r in result['reasons'])

def test_strict_readiness_no_claims_or_urls_is_not_eligible(tmp_path):
    from buddie.adaptive import strict_readiness
    s=Store(tmp_path)
    assert strict_readiness(s,[])['decision']=='hold'
    assert strict_readiness(s,[{'id':'q','quote':'A report must not be empty.','urls':[]}])['decision']=='hold'

def test_strict_readiness_does_not_match_identifier_prefix(tmp_path):
    from buddie.adaptive import strict_readiness
    s=Store(tmp_path);q='The customer AC-3140 has priority status.'
    add(s,U,q)
    assert strict_readiness(s,[{'id':'q','quote':q,'urls':[U],'required_literals':['AC-314']}])['decision']=='hold'
