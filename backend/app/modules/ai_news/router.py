"""AI assistant, RAG knowledge base, and agricultural news endpoints (API_SPECIFICATION.md §11, §12)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import not_found
from app.modules.ai_news import service
from app.modules.ai_news.models import Conversation, KnowledgeDocument, NewsArticle, NewsInsight, NewsSource
from app.modules.ai_news.schemas import (
    AssistantReplyOut,
    ConversationCreateIn,
    KnowledgeDocIn,
    MessageIn,
    NewsIngestIn,
    NewsInsightPatchIn,
    NewsSourceIn,
)
from app.modules.identity.deps import AuthContext, ensure_owner, get_auth, request_meta, require_role

router = APIRouter(tags=["ai-news"])
admin_only = require_role("admin")


@router.get("/assistant/conversations")
def list_conversations(
    ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == ctx.user.id)
        .order_by(Conversation.last_message_at.desc())
    )
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "channel": c.channel,
            "last_message_at": c.last_message_at.isoformat(),
        }
        for c in rows
    ]


@router.post("/assistant/conversations", status_code=201)
def create_conversation(
    data: ConversationCreateIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    c = Conversation(user_id=ctx.user.id, title=data.title.strip())
    db.add(c)
    db.commit()
    return {"id": str(c.id), "title": c.title, "channel": c.channel}


@router.get("/assistant/conversations/{conv_id}")
def get_conversation(
    conv_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    c = db.get(Conversation, conv_id)
    if c is None:
        raise not_found("Conversation not found.")
    ensure_owner(c.user_id, ctx, admin_can_read=False)
    return {
        "id": str(c.id),
        "title": c.title,
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "citations": m.citations,
                "created_at": m.created_at.isoformat(),
            }
            for m in c.messages
        ],
    }


@router.post("/assistant/conversations/{conv_id}/messages", response_model=AssistantReplyOut)
def send_message(
    conv_id: uuid.UUID, data: MessageIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> AssistantReplyOut:
    res = service.send_message(db, ctx, conv_id, data.content)
    return AssistantReplyOut(**res)


@router.post("/assistant/actions/{action_id}/{decision}")
def decide_action(
    action_id: uuid.UUID,
    decision: str,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if decision not in ("confirm", "cancel"):
        raise not_found("Unknown action.")
    act = service.decide_pending_action(db, ctx, action_id, decision)
    return {"id": str(act.id), "status": act.status, "result_entity": act.result_entity}


@router.get("/admin/knowledge")
def list_knowledge(
    _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()))
    return [
        {
            "id": str(d.id),
            "title": d.title,
            "publisher": d.publisher,
            "status": d.status,
            "chunk_count": d.chunk_count,
        }
        for d in rows
    ]


@router.post("/admin/knowledge", status_code=201)
def upload_knowledge(
    data: KnowledgeDocIn, ctx: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    doc = service.ingest_knowledge_document(db, ctx, data)
    return {"id": str(doc.id), "title": doc.title, "status": doc.status, "chunk_count": doc.chunk_count}


@router.post("/admin/knowledge/{doc_id}/reindex")
def reindex_knowledge(
    doc_id: uuid.UUID, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise not_found("Knowledge document not found.")
    cnt = service.reindex_knowledge_document(db, doc)
    db.commit()
    return {"id": str(doc.id), "chunk_count": cnt}


@router.get("/news")
def list_news(
    event_type: str | None = None,
    _: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    articles = list(
        db.scalars(
            select(NewsArticle)
            .where(NewsArticle.duplicate_of_id.is_(None))
            .order_by(NewsArticle.published_at.desc())
            .limit(50)
        )
    )
    out: list[dict[str, Any]] = []
    for a in articles:
        ins = db.scalar(
            select(NewsInsight)
            .where(NewsInsight.article_id == a.id, NewsInsight.is_hidden.is_(False))
            .limit(1)
        )
        if event_type and (ins is None or ins.event_type != event_type):
            continue
        out.append(
            {
                "id": str(a.id),
                "title": a.title,
                "publisher": a.publisher,
                "url": a.url,
                "published_at": a.published_at.isoformat(),
                "snippet": a.snippet,
                "insight": (
                    {
                        "id": str(ins.id),
                        "event_type": ins.event_type,
                        "price_direction": ins.price_direction,
                        "confidence": str(ins.confidence),
                        "evidence_quote": ins.evidence_quote,
                    }
                    if ins
                    else None
                ),
            }
        )
    return out


@router.get("/admin/news/sources")
def list_news_sources(
    _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    return [
        {"id": s.id, "name": s.name, "type": s.type, "url": s.url, "is_active": s.is_active}
        for s in db.scalars(select(NewsSource))
    ]


@router.post("/admin/news/sources", status_code=201)
def create_news_source(
    data: NewsSourceIn, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, Any]:
    s = service.create_news_source(db, data)
    return {"id": s.id, "name": s.name, "type": s.type}


@router.post("/admin/news/ingest")
def ingest_news(
    data: NewsIngestIn, _: AuthContext = Depends(admin_only), db: Session = Depends(get_db)
) -> dict[str, int]:
    return service.ingest_news(db, data)


@router.post("/admin/news/sync")
def sync_news(
    query: str = "agriculture OR onion OR mandi India",
    max_results: int = 5,
    _: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.sync_live_news(db, query=query, max_results=max_results)


@router.patch("/admin/news/insights/{insight_id}")
def patch_news_insight(
    insight_id: uuid.UUID,
    data: NewsInsightPatchIn,
    request: Request,
    ctx: AuthContext = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ins = service.patch_news_insight(db, ctx, insight_id, data, request_meta(request))
    return {"id": str(ins.id), "price_direction": ins.price_direction, "is_hidden": ins.is_hidden}
