import pytest
from buddie import adaptive
from buddie.verbatim.store import Store

U="https://example.test/a"
V="https://example.test/b"
TEXT="The approved shipment AC-314 contains 19 parcels."
FILL=" Background data accompanies this record. "*8

def session(tmp_path, quote, urls=(U,), required=("AC-314",)):
    s=Store(tmp_path)
    s.add(U,(TEXT+FILL).encode(),content_type="text/plain")
    assert hasattr(adaptive,"CorrectionSession"), "candidate resolver is missing"
    o=adaptive.CorrectionSession(s,{"id":"q","quote":quote,"urls":list(urls),"required_literals":list(required)})
    return s,o

def test_publish_original_no_rewrite(tmp_path):
    s,o=session(tmp_path,TEXT)
    assert o.apply({"action":"publish"})["quote"]==TEXT
    assert o.apply({"action":"publish","quote":"changed"})["action"]=="hold"

def test_correction_is_reconstructed_from_bound_id(tmp_path):
    s,o=session(tmp_path,TEXT.replace("19","29"))
    assert o.apply({"action":"publish"})["action"]=="hold"
    assert o.apply({"action":"correct","evidence_id":"forged"})["action"]=="hold"
    p=next(x for x in o.candidates if x["text"]==TEXT)
    assert o.apply({"action":"correct","evidence_id":p["id"]})["quote"]==TEXT

def test_missing_required_source_blocks_every_action(tmp_path):
    s,o=session(tmp_path,TEXT,(U,V))
    assert o.apply({"action":"publish"})["action"]=="hold"
    assert all(o.apply({"action":"correct","evidence_id":x["id"]})["action"]=="hold" for x in o.candidates)

def test_identity_and_snapshot_change(tmp_path):
    s,o=session(tmp_path,TEXT.replace("19","29"),required=("AC-315",))
    p=next(x for x in o.candidates if x["text"]==TEXT)
    assert o.apply({"action":"correct","evidence_id":p["id"]})["action"]=="hold"
    s,o=session(tmp_path,TEXT.replace("19","29"))
    p=next(x for x in o.candidates if x["text"]==TEXT)
    s.add(U,(TEXT.replace("19","55")+FILL).encode(),content_type="text/plain")
    assert o.apply({"action":"correct","evidence_id":p["id"]})["action"]=="hold"

def test_conflicting_second_document_blocks(tmp_path):
    s=Store(tmp_path)
    s.add(U,(TEXT+FILL).encode(),content_type="text/plain")
    s.add(V,(TEXT.replace("19","20")+FILL).encode(),content_type="text/plain")
    assert hasattr(adaptive,"CorrectionSession")
    o=adaptive.CorrectionSession(s,{"id":"q","quote":TEXT,"urls":[U,V]})
    assert o.apply({"action":"publish"})["action"]=="hold"
    assert all(o.apply({"action":"correct","evidence_id":x["id"]})["action"]=="hold" for x in o.candidates)

