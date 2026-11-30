"""Which AI provider/model is in use is visible to administrators only."""

from __future__ import annotations

from types import SimpleNamespace

from app.services import redact

LABEL = "openai/openai/gpt-4o"  # provider "openai" + an OpenRouter-style model id


def test_extractors_drop_the_provider():
    assert redact.extractors(["layout", f"vision:{LABEL}"]) == ["layout", "vision"]
    assert redact.extractors(["ocr", f"vision:{LABEL} (cached)"]) == ["ocr", "vision"]
    assert redact.extractors(None) == []


def test_document_dict_is_scrubbed_but_content_is_untouched():
    doc = {
        "vendor_name": "Nvidia Corporation",  # real document content must never be rewritten
        "extractors": ["layout", f"vision:{LABEL}"],
        "progress_message": f"Reading with {LABEL}",
        "error": "ProviderError: openai HTTP 401: {\"error\": \"bad key for openrouter\"}",
        "pipeline_log": [
            {"stage": "vision extraction", "status": "ok", "detail": f"{LABEL}: 5 items, 2 call(s) (mode=always)"},
            {"stage": "ocr", "status": "ok", "detail": "12/14: pages"},
        ],
        "extraction": {
            "extractors": ["layout", f"vision:{LABEL}"],
            "warnings": ["Vision model failed (ProviderError: openai HTTP 429: {...}). Results come from OCR + layout analysis only."],
            "header": {"vendor_name": {"value": "Nvidia Corporation"}},
        },
    }
    out = redact.document(doc)
    flat = str(out).lower()
    for secret in ("openai/", "gpt-4o", "openrouter", "providererror", "http 401", "http 429"):
        assert secret not in flat, secret
    assert out["extractors"] == ["layout", "vision"]
    assert out["progress_message"] == "Reading with the vision model"
    assert out["error"] == redact.GENERIC_ERROR
    assert out["pipeline_log"][0]["detail"] == "5 items, 2 call(s) (mode=always)"
    assert out["pipeline_log"][1]["detail"] == "12/14: pages"  # other stages are not touched
    assert out["extraction"]["warnings"] == ["Vision model failed. Results come from OCR + layout analysis only."]
    assert out["vendor_name"] == "Nvidia Corporation"
    assert out["extraction"]["header"]["vendor_name"]["value"] == "Nvidia Corporation"
    assert doc["extractors"][1].startswith("vision:openai")  # the input is not mutated


def test_status_dict_keeps_its_shape():
    out = redact.document({"id": "x", "status": "processing", "progress": 0.7, "progress_message": f"Reading with {LABEL}", "error": None})
    assert set(out) == {"id", "status", "progress", "progress_message", "error"}


def test_audit_detail():
    assert redact.audit_detail(f"ready; extractors: layout, vision:{LABEL}") == "ready; extractors: layout, vision"
    assert redact.audit_detail("deleted nvidia_invoice.pdf") == "deleted nvidia_invoice.pdf"
    assert redact.audit_detail(None) is None


def test_system_endpoint_hides_the_provider_from_members(client, make_user, monkeypatch):
    from app.pipeline.llm.providers import ProviderInfo

    monkeypatch.setattr("app.api.system.build_provider", lambda s: SimpleNamespace(label=LABEL))
    monkeypatch.setattr("app.api.system.configured_providers",
                        lambda s: [ProviderInfo("openai", "openai/gpt-4o", True, 4), ProviderInfo("gemini", "gemini-2.5-flash", False, 4)])

    admin = client.get("/api/system").json()["llm"]
    assert admin["active"] == LABEL and {p["name"] for p in admin["providers"]} == {"openai", "gemini"}

    member = make_user("redact-member").get("/api/system")
    assert member.status_code == 200
    llm = member.json()["llm"]
    assert llm == {"mode": llm["mode"], "active": "Enabled", "providers": []}
    text = member.text.lower()
    for secret in ("openai", "gpt-4o", "gemini"):
        assert secret not in text, secret
