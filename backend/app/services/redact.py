"""Keep the AI provider and model private: only administrators may see which one is in use.

The provider label (``openai/gpt-4o`` ...) leaks into several responses: the system info, the document's
``extractors``, progress messages, the pipeline log, failure warnings, the audit trail and exports. Members get
the same data with that label replaced by a generic "vision model". Only the specific fields that can carry the
label are rewritten, never free-form document content (a vendor really called "Nvidia" must stay intact).
"""

from __future__ import annotations

import re
from typing import Any

from app.models import User

VISION = "vision"
GENERIC_ERROR = "The vision model request failed."

_VISION_TAG = re.compile(r"\bvision:[^\s,;]+(?: \(cached\))?")  # "vision:openai/gpt-4o" (+ " (cached)")
_READING = re.compile(r"(?<=Reading with )\S+")  # progress: "Reading with openai/gpt-4o"
_LEADING_LABEL = re.compile(r"^[\w.\-]+(?:/[\w.\-:]+)+:\s+")  # pipeline detail: "openai/gpt-4o: 5 items, ..."
_FAILED = re.compile(r"Vision model failed \(.*\)\. Results come from OCR", re.S)


def is_admin(user: User) -> bool:
    return user.role == "admin"


def extractors(values: list[str] | None) -> list[str]:
    return [VISION if str(v).startswith("vision:") else v for v in (values or [])]


def warning(text: Any) -> Any:
    return _FAILED.sub("Vision model failed. Results come from OCR", text) if isinstance(text, str) else text


def audit_detail(text: str | None) -> str | None:
    return _VISION_TAG.sub(VISION, text) if text else text


def _log_detail(stage: str, detail: Any) -> Any:
    if not isinstance(detail, str):
        return detail
    if stage == "vision extraction":
        detail = _LEADING_LABEL.sub("", detail, count=1)
    return _VISION_TAG.sub(VISION, detail)


def extraction_dict(ex: dict | None) -> dict | None:
    """An extraction as stored/serialised (a dict)."""
    if not isinstance(ex, dict):
        return ex
    out = dict(ex)
    if "extractors" in out:
        out["extractors"] = extractors(out["extractors"])
    if isinstance(out.get("warnings"), list):
        out["warnings"] = [warning(w) for w in out["warnings"]]
    return out


def extraction_model(ex):
    """An ExtractionResult object (used for exports)."""
    return ex.model_copy(update={"extractors": extractors(ex.extractors), "warnings": [warning(w) for w in ex.warnings]})


def document(d: dict) -> dict:
    """A document summary/detail/status dict. Only touches keys that are present."""
    out = dict(d)
    if "extractors" in out:
        out["extractors"] = extractors(out["extractors"])
    if isinstance(out.get("progress_message"), str):
        out["progress_message"] = _READING.sub("the vision model", out["progress_message"])
    if isinstance(out.get("error"), str) and "ProviderError" in out["error"]:
        out["error"] = GENERIC_ERROR
    if isinstance(out.get("pipeline_log"), list):
        out["pipeline_log"] = [
            {**row, "detail": _log_detail(str(row.get("stage", "")), row.get("detail"))} if isinstance(row, dict) else row
            for row in out["pipeline_log"]
        ]
    if "extraction" in out:
        out["extraction"] = extraction_dict(out["extraction"])
    return out


def system_llm(llm: dict) -> dict:
    """/api/system 'llm' block without provider names, models or the provider list."""
    return {"mode": llm["mode"], "active": "Enabled" if llm["active"] else None, "providers": []}
