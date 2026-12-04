"""Persist assistant turns and authorize replay against current access."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from auth import CurrentUser, require_user
from models import AssistantTurn, Dossier
from permissions import accessible_dossiers, can_manage_department, visible_documents
from storage import database

router = APIRouter(prefix="/api/assistant/chats")
SignedInUser = Annotated[CurrentUser, Depends(require_user)]


def _access(db, user):
    # Some application answers summarize the library or list a roster without
    # citations. Require the original access footprint to remain available.
    return {
        "roles": [user.role],
        "documents": list(db.scalars(visible_documents(user))),
        "dossiers": list(db.scalars(select(Dossier.id).where(accessible_dossiers(user)))),
        "managed": list(db.scalars(select(Dossier.id).where(can_manage_department(user, Dossier.department_id)))),
    }


def capture_access(chat_id, user):
    with database() as db:
        if chat_id != "new" and not db.scalar(select(AssistantTurn.id).where(
            AssistantTurn.user_id == user.id, AssistantTurn.chat_id == chat_id,
        ).limit(1)):
            raise HTTPException(404, "Conversation not found.")
        return _access(db, user)


def save_turn(query, user, mode, result, access):
    scope = f"dossier:{query.dossier_id}" if query.dossier_id else str(query.document_id or "")
    chat_id = uuid4() if query.chat_id == "new" else query.chat_id
    cited = {source["document_id"] for source in result.get("sources", []) + result.get("fallback_passages", [])}
    access["documents"] = sorted(set(access["documents"]) | cited)
    with database() as db:
        db.add(AssistantTurn(
            user_id=user.id, chat_id=chat_id, question=query.question, mode=mode,
            scope=scope, result=result, access=access,
        ))
    return {**result, "chat_id": chat_id}


@router.get("")
def list_chats(user: SignedInUser):
    chats = (
        select(AssistantTurn.chat_id, AssistantTurn.question, AssistantTurn.id)
        .where(AssistantTurn.user_id == user.id)
        .distinct(AssistantTurn.chat_id)
        .order_by(AssistantTurn.chat_id, AssistantTurn.id)
        .subquery()
    )
    with database() as db:
        return [
            {"id": chat_id, "title": title}
            for chat_id, title in db.execute(select(chats.c.chat_id, chats.c.question).order_by(chats.c.id.desc()))
        ]


@router.get("/{chat_id}")
def read_chat(chat_id: UUID, user: SignedInUser):
    with database() as db:
        turns = db.scalars(
            select(AssistantTurn)
            .where(AssistantTurn.user_id == user.id, AssistantTurn.chat_id == chat_id)
            .order_by(AssistantTurn.id)
        ).all()
        if not turns:
            raise HTTPException(404, "Conversation not found.")
        current = {key: set(values) for key, values in _access(db, user).items()}
        return [
            {
                "question": turn.question, "mode": turn.mode, "scope": turn.scope,
                "result": turn.result if all(current[key].issuperset(values)
                                             for key, values in turn.access.items()) else None,
            }
            for turn in turns
        ]
