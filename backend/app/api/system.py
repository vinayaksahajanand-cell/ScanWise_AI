"""System status, user settings, dashboard and cross-document extracted data."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session, defer

from app import __version__, exports
from app.config import get_settings
from app.auth.deps import get_current_user
from app.db import DATABASE_URL, get_db
from app.models import Document, PriceBookItem, User
from app.pipeline.llm.providers import build_provider, configured_providers
from app.pipeline.normalize.currency import SYMBOL_FOR
from app.pipeline.normalize.money import ISO_CODES, dec, minor_units
from app.pipeline.normalize.units import unit_options
from app.pipeline.ocr.engines import engines_status
from app.schemas.extraction import DOCUMENT_TYPES
from app.services.app_settings import UserSettings, load_settings, save_settings
from app.services import redact
from app.services.documents import doc_summary

router = APIRouter(prefix="/api", tags=["system"])
_signed_in = [Depends(get_current_user)]


@router.get("/health", summary="Liveness check (public)")
def health():
    return {"status": "ok", "version": __version__}


@router.get("/system", summary="Engines, providers and limits (never exposes secrets)")
def system(db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    s = get_settings()
    user = load_settings(db, me.id)
    active = build_provider(s)
    llm = {
        "mode": user.llm_mode,
        "active": active.label if active else None,
        "providers": [{"name": p.name, "model": p.model, "configured": p.configured} for p in configured_providers(s)],
    }
    return {
        "version": __version__,
        "ocr": {"engine": s.ocr_engine, "model_size": s.ocr_model_size, "engines": engines_status()},
        # Which AI provider/model is in use is for administrators only; members just see whether vision AI is on.
        "llm": llm if redact.is_admin(me) else redact.system_llm(llm),
        "limits": {"max_upload_mb": s.max_upload_mb, "max_files_per_request": s.max_files_per_request,
                   "max_pages_per_document": s.max_pages_per_document, "worker_concurrency": s.worker_concurrency},
        "database": "postgresql" if DATABASE_URL.startswith("postgres") else "sqlite",
        "review_thresholds": {"numeric": s.review_conf_threshold, "text": s.review_text_conf_threshold},
    }


@router.get("/settings", summary="User-adjustable settings")
def get_user_settings(db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    return load_settings(db, me.id).model_dump()


@router.put("/settings", summary="Update user-adjustable settings")
def put_user_settings(body: UserSettings, db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    return save_settings(db, body, me.id).model_dump()


@router.get("/options", summary="Units, currencies and document types for pickers", dependencies=_signed_in)
def options():
    return {
        "units": unit_options(),
        "currencies": [{"code": c, "symbol": SYMBOL_FOR.get(c, c), "minor_units": minor_units(c)} for c in ISO_CODES],
        "document_types": list(DOCUMENT_TYPES),
    }


@router.get("/dashboard", summary="Dashboard statistics")
def dashboard(db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    mine = Document.owner_id == me.id
    counts = dict(db.query(Document.status, func.count(Document.id)).filter(mine).group_by(Document.status).all())
    total = sum(counts.values())
    items = db.query(func.coalesce(func.sum(Document.line_item_count), 0)).filter(mine).scalar() or 0
    recent = (db.query(Document).options(defer(Document.extraction), defer(Document.extraction_original), defer(Document.pipeline_log))
              .filter(mine).order_by(Document.created_at.desc()).limit(8).all())
    review = (db.query(Document).options(defer(Document.extraction), defer(Document.extraction_original), defer(Document.pipeline_log))
              .filter(mine, Document.status == "review").order_by(Document.created_at.desc()).limit(6).all())
    def summary(d: Document) -> dict:
        out = doc_summary(d)
        return out if redact.is_admin(me) else redact.document(out)

    totals: dict[str, Decimal] = defaultdict(Decimal)
    for cur, gt in db.query(Document.currency, Document.grand_total).filter(mine, Document.status.in_(["approved", "ready"])).all():
        d = dec(gt)
        if cur and d is not None:
            totals[cur] += d
    avg_ms = db.query(func.avg(Document.processing_ms)).filter(mine, Document.processing_ms.isnot(None)).scalar()
    return {
        "total_documents": total,
        "processed": counts.get("ready", 0) + counts.get("review", 0) + counts.get("approved", 0),
        "successful": counts.get("ready", 0) + counts.get("approved", 0),
        "needs_review": counts.get("review", 0),
        "failed": counts.get("failed", 0),
        "in_progress": counts.get("queued", 0) + counts.get("processing", 0),
        "approved": counts.get("approved", 0),
        "line_items": int(items),
        "price_book_items": db.query(func.count(PriceBookItem.id)).filter(PriceBookItem.owner_id == me.id).scalar() or 0,
        "avg_processing_ms": int(avg_ms) if avg_ms else None,
        "totals_by_currency": [{"currency": c, "total": f"{v:.2f}"} for c, v in sorted(totals.items())],
        "recent": [summary(d) for d in recent],
        "review_queue": [summary(d) for d in review],
    }


def _line_rows(db: Session, owner_id: str, q: str | None, category: str | None, currency: str | None, status: str | None) -> list[dict]:
    rows = []
    docs = db.query(Document).filter(Document.owner_id == owner_id, Document.extraction.isnot(None), Document.status.in_(["ready", "review", "approved"])) \
        .order_by(Document.created_at.desc()).limit(500).all()
    for d in docs:
        ex = d.extraction or {}
        cur = (ex.get("currency") or {}).get("code")
        if currency and cur != currency:
            continue
        # Document-level tax breakdown (CGST, SGST, IGST, VAT, cess, ...) repeated on each of the document's items.
        taxes = [
            {"label": (t.get("label") or {}).get("value"), "type": t.get("tax_type"), "rate": (t.get("rate") or {}).get("value"),
             "base": (t.get("base") or {}).get("value"), "amount": (t.get("amount") or {}).get("value")}
            for t in ex.get("taxes", [])
        ]
        def _tax_text(t: dict) -> str:
            name = t["label"] or t["type"] or "Tax"
            rate = f"{t['rate']}%" if t["rate"] else None
            if rate and rate in name:  # labels like "CGST 9%" already carry the rate
                rate = None
            return " ".join(p for p in (name, rate, t["amount"]) if p)

        taxes_text = "; ".join(_tax_text(t) for t in taxes)
        for li in ex.get("line_items", []):
            def v(k: str):
                return (li.get(k) or {}).get("value")

            row = {
                "document_id": d.id, "document_number": d.document_number, "vendor": d.vendor_name, "document_date": d.document_date,
                "document_status": d.status, "currency": cur, "item_id": li.get("id"), "name": v("name"), "description": v("description"),
                "sku": v("sku"), "quantity": v("quantity"), "unit": v("unit"), "rate": v("rate"), "gross_value": v("gross_value"), "discount": v("discount"),
                "net_value": v("net_value"), "tax_rate": v("tax_rate"), "tax_amount": v("tax_amount"),
                "cgst_rate": v("cgst_rate"), "cgst_amount": v("cgst_amount"), "sgst_rate": v("sgst_rate"), "sgst_amount": v("sgst_amount"),
                "igst_rate": v("igst_rate"), "igst_amount": v("igst_amount"), "line_total": v("line_total"),
                "amount": v("amount"), "category": v("category"), "status": li.get("status"),
                "taxes": taxes, "taxes_text": taxes_text,
            }
            if category and (row["category"] or "") != category:
                continue
            if status and row["status"] != status:
                continue
            if q and q.lower() not in f"{row['name'] or ''} {row['description'] or ''} {row['vendor'] or ''}".lower():
                continue
            rows.append(row)
    return rows


@router.get("/line-items", summary="All extracted line items across documents")
def line_items(q: str | None = None, category: str | None = None, currency: str | None = None, status: str | None = None,
               db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    rows = _line_rows(db, me.id, q, category, currency, status)
    return {"total": len(rows), "items": rows[:2000]}


@router.get("/line-items/export", summary="Export extracted line items (csv | xlsx | json)")
def line_items_export(format: str = Query("csv", pattern="^(csv|xlsx|json)$"), q: str | None = None, category: str | None = None,
                      currency: str | None = None, status: str | None = None, db: Session = Depends(get_db),
                      me: User = Depends(get_current_user)):
    import json

    rows = _line_rows(db, me.id, q, category, currency, status)
    headers = ["Document", "Vendor", "Date", "Item", "Description", "SKU", "Qty", "Unit", "Rate", "Gross value", "Discount", "Net value",
               "Tax %", "Tax amount", "CGST %", "CGST amount", "SGST %", "SGST amount", "IGST %", "IGST amount", "Amount", "Line total",
               "Currency", "Category", "Status", "Document taxes"]
    table = [[r["document_number"], r["vendor"], exports.dmy(r["document_date"]), r["name"], r["description"], r["sku"], r["quantity"], r["unit"],
              r["rate"], r["gross_value"], r["discount"], r["net_value"], r["tax_rate"], r["tax_amount"], r["cgst_rate"], r["cgst_amount"],
              r["sgst_rate"], r["sgst_amount"], r["igst_rate"], r["igst_amount"], r["amount"], r["line_total"], r["currency"], r["category"],
              r["status"], r["taxes_text"]] for r in rows]
    if format == "json":
        return Response(json.dumps(rows, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="line-items.json"'})
    if format == "csv":
        return Response(exports.rows_csv(headers, table), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="line-items.csv"'})
    return Response(exports.rows_xlsx("Line items", headers, table, {8, 9, 10, 11, 13, 15, 17, 19, 20, 21}),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="line-items.xlsx"'})
