"""End-to-end integration of adaptive sidecar without changing verdicts."""
import io
from buddie import mcp, remote, hook
from buddie.verbatim.store import Store
from buddie.stores import UnionStore

URL = "https://example.test/record"
ALT = "https://example.test/alternate"
ACTUAL = "The turbine delivered 19.5 MWh in April."
QUOTE = "The turbine delivered 29.5 MWh in April."
FILL = " Operational metadata is available in the separate technical archive." * 25

def report(quote=QUOTE, urls=(URL,)):
    return f'The source states “{quote}” ' + ' '.join(f'([record]({url}))' for url in urls)

def call(s, detail, text=None, profile=None):
    args = {"text":text or report(),"store":str(s.root),"fetch":False,"github":False,"detail":detail}
    if profile: args["profile"] = profile
    return mcp.handle({"jsonrpc":"2.0","id":1,"method":"tools/call",
        "params":{"name":"verify_report","arguments":args}})["result"]

def test_mcp_opt_in_uses_same_receipt(tmp_path):
    s=Store(tmp_path); entry=s.add(URL,(ACTUAL+FILL).encode(),content_type="text/plain")
    a=call(s,"concise"); b=call(s,"adaptive")
    assert a["structuredContent"]["predicate"]["outcome"] == b["structuredContent"]["predicate"]["outcome"] == "FAIL"
    for r in (a,b): r["structuredContent"]["predicate"].pop("checked_at")
    assert a["structuredContent"]==b["structuredContent"]
    text=b["content"][0]["text"]
    assert 'Adaptive evidence (advisory' in text and entry["sha256"] in text and ACTUAL in text
    assert 'Adaptive evidence (advisory' not in a["content"][0]["text"]

def test_mcp_profile_not_allowed_quote_does_not_read_snapshot(tmp_path):
    s=Store(tmp_path);s.add(URL,(ACTUAL+FILL).encode(),content_type="text/plain")
    result=call(s,"adaptive",profile="developer")
    assert 'Adaptive evidence (advisory' not in result["content"][0]["text"]
    assert ACTUAL not in result["content"][0]["text"]

def test_pinned_union_and_unverified_alternative(tmp_path):
    from buddie.adaptive import receipt_projection
    from buddie.verify import verify
    secondary=Store(tmp_path/"secondary")
    entry=secondary.add(URL,(ACTUAL+FILL).encode(),content_type="text/plain")
    s=UnionStore(tmp_path/"primary",[secondary.root])
    receipt=verify(report(ACTUAL,(URL,ALT)),store=s,fetch=False)
    secondary.add(URL,("The turbine delivered 99.5 MWh in April."+FILL).encode(),content_type="text/plain")
    secondary.add(ALT,("Unverified alternate confidential text. "+FILL).encode(),content_type="text/plain")
    packet=receipt_projection(s,report(ACTUAL,(URL,ALT)),receipt)
    rows=packet["claims"][0]["sources"]
    assert rows[0]["sha256"]==entry["sha256"]
    assert ACTUAL in rows[0]["passages"][0]["text"]
    assert any(r["url"]==ALT and r["status"]=="not_checked" and not r["passages"] for r in rows)
    assert packet["requires_review"]

def test_remote_adaptive_does_not_replay_shared_snapshots(tmp_path, monkeypatch):
    s=Store(tmp_path/"shared");s.add(URL,(ACTUAL+FILL).encode(),content_type="text/plain")
    monkeypatch.setenv("VERBATIM_STORE",str(s.root))
    tool=next(t for t in remote.tools() if t["name"]=="verify_report")
    assert "adaptive" in tool["inputSchema"]["properties"]["detail"]["enum"]
    result=remote.handle({"jsonrpc":"2.0","id":1,"method":"tools/call",
        "params":{"name":"verify_report","arguments":{"text":report(ACTUAL),"fetch":False,
            "github":False,"detail":"adaptive"}}})["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["predicate"]["outcome"]=="GAPS"
    assert "Adaptive evidence (advisory" in result["content"][0]["text"]
    assert "not_checked" in result["content"][0]["text"]
    assert FILL.strip() not in result["content"][0]["text"]


def test_hook_opt_in_does_not_change_exit_or_log_content(tmp_path, monkeypatch):
    s=Store(tmp_path/".verbatim");s.add(URL,(ACTUAL+FILL).encode(),content_type="text/plain")
    monkeypatch.chdir(tmp_path)
    for k,v in {"VERBATIM_STORE":str(s.root),"BUDDIE_FETCH":"0","BUDDIE_GITHUB":"0",
                "BUDDIE_STATE":"0","BUDDIE_JOURNAL":"0"}.items():monkeypatch.setenv(k,v)
    event={"hook_event_name":"PreToolUse","cwd":str(tmp_path),"tool_name":"Write",
           "tool_input":{"file_path":"report.md","content":report()}}
    monkeypatch.delenv("BUDDIE_ADAPTIVE",raising=False)
    a=io.StringIO();code1,_=hook.gate(event,a)
    monkeypatch.setenv("BUDDIE_ADAPTIVE","1")
    b=io.StringIO();code2,_=hook.gate(event,b)
    assert code1==code2==2
    assert "Adaptive evidence (advisory" not in a.getvalue()
    assert "Adaptive evidence (advisory" in b.getvalue() and ACTUAL in b.getvalue()

