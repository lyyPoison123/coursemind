from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request

from cm.web import make_server


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def test_web_api_state_note_attach(store, source_id, seeded, cfg, tmp_path):
    srv = make_server(cfg, "127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        state = _get(base + "/api/state")
        assert state["ok"] and state["stats"]["notes"] == 2
        assert any(s["id"] == "lecture-15" for s in state["sources"])
        note = _get(base + "/api/note?id=definite-integral")
        assert note["note"]["title"] == "定积分" and note["note"]["evidence"]

        # POST a small text attachment to a card; it must appear in the card detail.
        body = "这一页是补充公式。".encode("utf-8")
        q = urllib.parse.urlencode({"owner_type": "note", "owner_id": "definite-integral", "filename": "公式补充.txt"})
        req = urllib.request.Request(base + "/api/attach?" + q, data=body, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            att = json.loads(r.read().decode())
        assert att["ok"] and att["attachment"]["block_count"] == 1
        detail = _get(base + "/api/note?id=definite-integral")
        assert any(a["filename"] == "公式补充.txt" for a in detail["note"]["attachments"])
        blocks = _get(base + "/api/attachment?id=" + att["attachment"]["id"])
        assert blocks["ok"] and blocks["blocks"][0]["text"] == "这一页是补充公式。"

        with urllib.request.urlopen(base + "/", timeout=10) as r:
            html = r.read().decode()
        assert "课堂知识库" in html
    finally:
        srv.shutdown()
        srv.server_close()


def test_web_api_host_origin_and_content_type_guards(store, source_id, seeded, cfg):
    import urllib.error

    srv = make_server(cfg, "127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/api/state", timeout=10) as r:
            assert r.status == 200
        # DNS-rebinding style Host is refused
        req = urllib.request.Request(base + "/api/state", headers={"Host": "evil.example"})
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("expected 403")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        # cross-origin browser write is refused
        req = urllib.request.Request(
            base + "/api/sync/discard",
            data=b'{"preview_id":"x"}',
            method="POST",
            headers={"Origin": "http://evil.example", "Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("expected 403")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        # JSON endpoint refuses text/plain body (HTML form cannot set JSON content type)
        req = urllib.request.Request(
            base + "/api/sync/discard",
            data=b'{"preview_id":"x"}',
            method="POST",
            headers={"Content-Type": "text/plain"},
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("expected 403")
        except urllib.error.HTTPError as e:
            assert e.code == 403
    finally:
        srv.shutdown()
        srv.server_close()
