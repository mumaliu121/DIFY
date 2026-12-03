"""
Chat / Q&A API — SSE streaming endpoint
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.database import get_db, async_session_factory
from app.models.user import User
from app.models.conversation import Conversation
from app.models.message import Message
from app.core.dependencies import get_current_user
from app.schemas.chat import MessageCreate
from app.rag.chain import stream_rag_response
from typing import List
import json

router = APIRouter(prefix="/api/conversations", tags=["聊天"])


async def _load_chat_history(db: AsyncSession, conv_id: int, limit: int = 10) -> List:
    """Load recent chat history for context window"""
    q = (
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(desc(Message.created_at))
        .limit(limit)
    )
    result = await db.execute(q)
    messages = list(reversed(result.scalars().all()))
    return [
        ("human" if m.role == "user" else "ai", m.content)
        for m in messages
    ]


async def _auto_generate_title(question: str) -> str:
    title = question.strip().replace("\n", " ")[:30]
    if len(question.strip()) > 30:
        title += "..."
    return title if title else "新对话"


@router.post("/{conv_id}/messages")
async def send_message(
    conv_id: int,
    body: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Send message and stream answer via SSE"""
    # 1. Validate conversation ownership
    result = await db.execute(select(Conversation).where(Conversation.id == conv_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    if conv.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问此会话")

    # 2. Load chat history (must load BEFORE saving user message so it doesn't include itself)
    chat_history = await _load_chat_history(db, conv_id)

    # 3. Save user message + auto-title
    user_msg = Message(conversation_id=conv_id, role="user", content=body.content)
    db.add(user_msg)

    is_first_message = len(chat_history) == 0
    if is_first_message:
        conv.title = await _auto_generate_title(body.content)
        db.add(conv)

    await db.flush()

    # 4. SSE generator — uses its own DB session to avoid dependency lifecycle issues
    conv_id_saved = conv_id
    question_saved = body.content
    history_saved = chat_history

    async def event_stream():
        full_response = ""
        sources = []
        citation = {}
        kg_subgraph = {}
        meta = {}

        try:
            async for event in stream_rag_response(question_saved, history_saved):
                etype = event.get("type")

                if etype == "token":
                    full_response += event["content"]
                    yield f"event: token\ndata: {json.dumps({'token': event['content']}, ensure_ascii=False)}\n\n"

                elif etype == "sources":
                    sources = event["sources"]
                    yield f"event: sources\ndata: {json.dumps({'sources': sources}, ensure_ascii=False)}\n\n"

                # 图谱子图（GraphRAG）：此前被丢弃，前端拿不到可视化数据
                elif etype == "kg_subgraph":
                    kg_subgraph = event.get("subgraph") or {}
                    payload = {
                        "kg_context": event.get("kg_context", ""),
                        "subgraph": kg_subgraph,
                        "intent": event.get("intent"),
                    }
                    yield f"event: kg_subgraph\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

                # 引用校验（剂量/PHI 溯源）：此前被丢弃，前端校验面板永远为空
                elif etype == "citation":
                    citation = event.get("citation") or {}
                    yield f"event: citation\ndata: {json.dumps({'citation': citation}, ensure_ascii=False)}\n\n"

                elif etype == "answer_meta":
                    meta = event.get("meta") or {}
                    yield f"event: answer_meta\ndata: {json.dumps({'meta': meta}, ensure_ascii=False)}\n\n"

                elif etype == "done":
                    # Persist assistant message in a SEPARATE session to guarantee commit
                    async with async_session_factory() as save_db:
                        assistant_msg = Message(
                            conversation_id=conv_id_saved,
                            role="assistant",
                            content=full_response,
                            sources=json.dumps(sources, ensure_ascii=False),
                            token_count=len(full_response),
                        )
                        save_db.add(assistant_msg)
                        await save_db.commit()
                        await save_db.refresh(assistant_msg)
                        msg_id = assistant_msg.id

                    done_payload = {
                        "message_id": msg_id,
                        "token_count": len(full_response),
                        "risk_level": meta.get("risk_level"),
                        "citation_ok": citation.get("ok"),
                    }
                    yield f"event: done\ndata: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

        except Exception as e:
            if full_response:
                async with async_session_factory() as save_db:
                    assistant_msg = Message(
                        conversation_id=conv_id_saved,
                        role="assistant",
                        content=full_response + f"\n\n[回答中断: {str(e)}]",
                        sources=json.dumps(sources, ensure_ascii=False),
                    )
                    save_db.add(assistant_msg)
                    await save_db.commit()

            yield f"event: error\ndata: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
