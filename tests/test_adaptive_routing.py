import json
import subprocess
import sys
import pytest
from buddie import adaptive
from buddie.verbatim.store import Store

U="https://example.test/record"
V="https://example.test/second"
Q="The shipment AC-314 contains 19 parcels."
FILL=" Background data accompanies this record."*8
def session(tmp_path, quote=Q, urls=(U,), required=("AC-314",), text=Q, second=None):
    s=Store(tmp_path)
    s.add(U,(text+FILL).encode(),content_type="text/plain")
    if second is not None:s.add(V,(second+FILL).encode(),content_type="text/plain")
    assert hasattr(adaptive,"RoutingSession"), "routing session missing"
    return s,adaptive.RoutingSession(s,{"id":"q","quote":quote,"urls":list(urls),"required_literals":list(required)})

def test_exact_despite_projection_limit(tmp_path):
    text=Q+" "+" ".join(f"The shipment AC-314 contains {i} parcels." for i in range(10,18))
    s,o=session(tmp_path,text=text)
    assert o.plan["mode"]=="direct"
    assert o.plan["authority"]=="none"
    assert o.apply({"action":"publish","quote":Q})["quote"]==Q

def test_missing_source_holds(tmp_path):
    s,o=session(tmp_path,urls=(U,V))
    assert o.plan["mode"]=="hold"
    assert o.apply({"action":"publish","quote":Q})["action"]=="hold"

def test_identity_mismatch_full_and_gate(tmp_path):
    decoy=Q.replace("AC-314","AC-3140")
    s,o=session(tmp_path,quote=decoy,text=Q+" "+decoy)
    assert o.plan["mode"]=="full"
    assert Q in o.plan["context"][0]["text"]
    assert o.apply({"action":"correct","quote":decoy})["action"]=="hold"
    assert o.apply({"action":"correct","quote":Q})["quote"]==Q

def test_altered_uses_adaptive(tmp_path):
    s,o=session(tmp_path,quote=Q.replace("19","29"))
    assert o.plan["mode"]=="adaptive"
    assert o.apply({"action":"correct","quote":Q})["quote"]==Q
    assert o.apply({"action":"correct","quote":Q.replace("19","99")})["action"]=="hold"

def test_no_passages_routes_full(tmp_path):
    s,o=session(tmp_path,quote="Entirely unrelated AC-314 claim.",text=Q)
    assert o.plan["mode"]=="full"

def test_conflicting_sources_gate(tmp_path):
    s,o=session(tmp_path,urls=(U,V),second=Q.replace("19","20"))
    assert o.plan["mode"]!="direct"
    assert o.apply({"action":"correct","quote":Q})["action"]=="hold"

def test_drift_blocks_original(tmp_path):
    s,o=session(tmp_path)
    s.add(U,(Q.replace("19","20")+FILL).encode(),content_type="text/plain")
    assert o.apply({"action":"publish","quote":Q})["action"]=="hold"

def test_tampered_snapshot_holds(tmp_path):
    s,o=session(tmp_path)
    (s.root/"snapshots"/s.latest(U)["sha256"]).write_bytes(b"tampered")
    assert o.apply({"action":"publish","quote":Q})["action"]=="hold"

def test_full_view_bound(tmp_path):
    s,o=session(tmp_path,text=Q+" x"*31000)
    assert o.plan["mode"]=="hold"

def test_reject_malformed_literals(tmp_path):
    with pytest.raises(ValueError):session(tmp_path,required=(1,))

def test_cli_route(tmp_path):
    s,o=session(tmp_path/"store")
    p=tmp_path/"claim.json";p.write_text(json.dumps([{"id":"q","quote":Q,"urls":[U]}]))
    r=subprocess.run([sys.executable,"-m","buddie.adaptive","--store",str(s.root),"--claims",str(p),"--route"],capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    assert json.loads(r.stdout)["claims"][0]["mode"]=="direct"

