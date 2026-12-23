from __future__ import annotations

import json
import threading
import urllib.error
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


def test_web_api_transcribe_uses_local_path(monkeypatch, store, source_id, seeded, cfg, tmp_path):
    audio = tmp_path / "lecture-16 录音.m4a"
    audio.write_bytes(b"fake-audio")
    seen = {}

    def fake_transcribe(store_, cfg_, path, **kwargs):
        seen["path"] = str(path)
        seen["title"] = kwargs.get("title")
        seen["language"] = kwargs.get("language")
        return {
            "source_id": "lecture-16", "status": "new", "title": kwargs.get("title") or "lecture-16",
            "course": kwargs.get("course") or "未分类", "date": kwargs.get("date") or "2026-12-23",
            "language": "Chinese", "duration_sec": 42.0, "model": "test-asr",
            "transcript_path": "inbox/lecture-16.md", "line_count": 3, "truncated": False,
        }

    monkeypatch.setattr("cm.web.transcribe_to_source", fake_transcribe)
    srv = make_server(cfg, "127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        body = json.dumps({"path": str(audio), "title": "第16讲 录音", "course": "高等数学", "date": "2026-12-23"}).encode()
        req = urllib.request.Request(base + "/api/transcribe", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            out = json.loads(r.read().decode())
        assert out["ok"] and out["source_id"] == "lecture-16"
        assert seen["path"] == str(audio.resolve())
        assert seen["title"] == "第16讲 录音" and seen["language"] is None

        bad = json.dumps({"path": str(tmp_path / "notes.txt")}).encode()
        req = urllib.request.Request(base + "/api/transcribe", data=bad, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("expected 400")
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        srv.shutdown()
        srv.server_close()


def test_web_api_source_detail_and_shuyinji(store, source_id, seeded, cfg):
    (cfg.recordings_dir / f"{source_id}.wav").write_bytes(b"fake audio")
    srv = make_server(cfg, "127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        detail = _get(base + f"/api/source?id={source_id}")
        src = detail["source"]
        assert src["title"] == "第15讲 定积分的应用"
        assert len(src["segments"]) == 6 and src["notes"] == []
        assert src["audio_path"] == f"recordings/{source_id}.wav"

        body = json.dumps({"source_id": source_id, "time_ms": 12000, "text": "我的课堂随笔"}).encode()
        req = urllib.request.Request(base + "/api/source/note", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            added = json.loads(r.read().decode())
        assert added["ok"] and added["note"]["text"] == "我的课堂随笔"
        note_id = added["note"]["id"]
        detail = _get(base + f"/api/source?id={source_id}")
        assert detail["source"]["notes"][0]["time_ms"] == 12000

        body = json.dumps({"id": note_id}).encode()
        req = urllib.request.Request(base + "/api/source/note/delete", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            assert json.loads(r.read().decode())["deleted"] is True
        assert _get(base + f"/api/source?id={source_id}")["source"]["notes"] == []
    finally:
        srv.shutdown()
        srv.server_close()
