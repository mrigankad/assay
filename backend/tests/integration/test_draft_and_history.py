"""Checking a draft, correcting an answer, and coming back to an earlier question."""

import json
from pathlib import Path

import pytest


async def _upload(client, headers):
    name = "policy.md"
    with open(Path(__file__).parent.parent / "samples" / name, "rb") as f:
        assert (await client.post("/ingest", headers=headers, files={"file": (name, f, "text/markdown")})).status_code == 202
    from src.ingestion.worker import wait_for_inline_jobs
    await wait_for_inline_jobs()


def _events(body: str):
    out = []
    for block in body.split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.splitlines() if ": " in l)
        if "event" in lines:
            try:
                out.append((lines["event"], json.loads(lines.get("data", "null"))))
            except ValueError:
                out.append((lines["event"], lines["data"]))
    return out


DRAFT = "Hello all,\n\nHotel stays in Tier 1 cities are capped at 220 USD per night. Meals are limited to 95 USD per day.\n\nWho approves this?"


@pytest.mark.asyncio
async def test_check_a_draft_then_correct_it_and_come_back(client, auth_headers):
    await _upload(client, auth_headers)
    r = await client.post("/chat/check", headers=auth_headers, json={"text": DRAFT})
    ev = _events(r.text)
    assert "error" not in [k for k, _ in ev], ev
    final = [d for k, d in ev if k == "claims"][-1]
    assert final["final"] and [c["text"][:5] for c in final["claims"]] == ["Hotel", "Meals"]
    hotel, meals = final["claims"]
    assert hotel["status"] == "supported" and len(hotel["markers"]) == 1
    assert meals["status"] != "supported" and "95 USD" in json.dumps(meals["issues"])
    assert "per night. [" in final["text"] and final["text"].startswith("Hello all,") and "Who approves this?" in final["text"]

    meta = [d for k, d in ev if k == "metadata"][-1]
    sid, mid = meta["session_id"], meta["message_id"]
    listed = (await client.get("/chat/sessions", headers=auth_headers)).json()["sessions"]
    mine = next(s for s in listed if s["id"] == sid)
    assert mine["title"].startswith("Check: Hello all") and mine["summary"]["wrong"] + mine["summary"]["look"] == 1

    fixed = [dict(c, status="supported") for c in final["claims"]]
    url = f"/chat/history/{sid}/{mid}"
    ok = await client.put(url, headers=auth_headers, json={"text": "Corrected text.", "claims": fixed})
    assert ok.status_code == 200 and ok.json()["summary"]["hold"] == 2
    last = (await client.get(f"/chat/history/{sid}", headers=auth_headers)).json()["messages"][-1]
    assert last["content"] == "Corrected text." and last["metadata"]["first_text"].startswith("Hello all") and last["metadata"]["evidence"][0]["snippet"]

    assert (await client.put(url, json={"text": "stolen", "claims": []})).status_code in (401, 404)
    assert (await client.put(url, headers=auth_headers, json={"text": "x", "claims": [{"status": "great"}]})).status_code == 422
    assert (await client.put(f"/chat/history/{sid}/not-a-message", headers=auth_headers, json={"text": "x"})).status_code == 404


@pytest.mark.asyncio
async def test_a_draft_with_nothing_to_check_says_so(client, auth_headers):
    await _upload(client, auth_headers)
    r = await client.post("/chat/check", headers=auth_headers, json={"text": "Who approves this, please?"})
    assert any(k == "error" and "no statement" in str(d) for k, d in _events(r.text))
