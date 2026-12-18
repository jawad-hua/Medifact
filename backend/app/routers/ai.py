from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import (
    AgentRun,
    AIConversation,
    AIMessage,
    AIMessageSource,
    User,
    utcnow,
)
from ..schemas import AIAskRequest
from ..security import iso, require_patient
from ..services.agents import answer_patient_question, groq_available
from ..services.patient_data import get_owned_family

router = APIRouter(prefix="/api/ai", tags=["ai"])

AGENT_CATALOG = [
    {"name": "Orchestrator", "role": "Coordinates the agent workflow for document processing, retrieval and safety review; logs execution metadata without medical content."},
    {"name": "RecordsAgent", "role": "Classifies and organizes uploaded medical documents and retrieves the patient's own records for questions."},
    {"name": "PrescriptionAgent", "role": "Extracts prescription fields and medicine instructions as an unverified proposal for patient review."},
    {"name": "MedicationAgent", "role": "Deterministic scheduling: creates schedules only from verified prescription instructions and tracks adherence. Never uses an LLM."},
    {"name": "LaboratoryAgent", "role": "Extracts laboratory values and explains recorded results with their units, reference ranges and flags as printed."},
    {"name": "PersonalAssistantAgent", "role": "Answers patient questions from the authenticated patient's own records (or a family profile they own) with sources and dates."},
    {"name": "DoctorAssistantAgent", "role": "Organizes authorized patient information into a consultation brief for clinician review; never diagnoses or prescribes."},
    {"name": "SafetyAgent", "role": "Flags uncertain extraction fields, blocks unsafe LLM output, enforces review rules and escalates emergency keywords."},
]


def _conversation_dict(c: AIConversation) -> dict:
    return {"id": c.id, "title": c.title, "role_context": c.role_context, "created_at": iso(c.created_at),
            "updated_at": iso(c.updated_at), "message_count": len(c.messages)}


def _message_dict(m: AIMessage) -> dict:
    return {
        "id": m.id, "sender": m.sender, "content": m.content, "language": m.language, "mode": m.mode,
        "agent_trace": m.agent_trace, "safety_flags": m.safety_flags, "disclaimer": m.disclaimer,
        "created_at": iso(m.created_at),
        "sources": [
            {"id": s.id, "source_type": s.source_type, "source_id": s.source_id, "record_id": s.record_id,
             "label": s.label, "date": s.source_date} for s in m.sources
        ],
    }


@router.get("/conversations")
def list_conversations(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rows = db.query(AIConversation).filter(AIConversation.user_id == user.id, AIConversation.role_context == "patient").order_by(
        AIConversation.updated_at.desc()).all()
    return {"items": [_conversation_dict(c) for c in rows]}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    c = db.get(AIConversation, conversation_id)
    if not c or c.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {**_conversation_dict(c), "messages": [_message_dict(m) for m in c.messages]}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    c = db.get(AIConversation, conversation_id)
    if not c or c.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(c)
    db.commit()
    return {"ok": True}


@router.post("/assistant")
def ask_assistant(body: AIAskRequest, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    if body.family_profile_id:
        get_owned_family(db, user.id, body.family_profile_id)
    conv = None
    if body.conversation_id:
        conv = db.get(AIConversation, body.conversation_id)
        if not conv or conv.user_id != user.id or conv.role_context != "patient":
            raise HTTPException(status_code=404, detail="Conversation not found.")
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    result = answer_patient_question(db, user, question, language=body.language, family_profile_id=body.family_profile_id)

    if conv is None:
        conv = AIConversation(user_id=user.id, role_context="patient", title=question[:80])
        db.add(conv)
        db.flush()
    conv.updated_at = utcnow()
    user_msg = AIMessage(conversation_id=conv.id, sender="user", content=question, language=body.language)
    db.add(user_msg)
    db.flush()
    assistant_msg = AIMessage(
        conversation_id=conv.id, sender="assistant", content=result["answer"], language=body.language,
        mode=result["mode"], agent_trace=result["agent_trace"], safety_flags=result["safety_flags"],
        disclaimer=result["disclaimer"],
    )
    db.add(assistant_msg)
    db.flush()
    for s in result["sources"]:
        db.add(AIMessageSource(
            message_id=assistant_msg.id, record_id=s.get("record_id") if s.get("source_type") in ("medical_record", "lab_report", "prescription") else s.get("record_id"),
            source_type=s["source_type"], source_id=s.get("source_id"), label=s["label"][:300],
            source_date=str(s.get("date"))[:30] if s.get("date") else None,
        ))
    db.commit()
    return {
        "conversation_id": conv.id,
        "user_message": _message_dict(user_msg),
        "message": _message_dict(assistant_msg),
        "answer": result["answer"],
        "sources": result["sources"],
        "mode": result["mode"],
        "mode_note": result.get("mode_note"),
        "safety_flags": result["safety_flags"],
        "disclaimer": result["disclaimer"],
        "agent_trace": result["agent_trace"],
        "retrieved_count": result["retrieved_count"],
        "is_emergency": result["is_emergency"],
    }


@router.get("/agents/status")
def agents_status(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    runs = db.query(AgentRun).filter(AgentRun.user_id == user.id).order_by(AgentRun.created_at.desc()).limit(40).all()
    return {
        "mode": "groq" if groq_available() else "local_retrieval",
        "groq_enabled": groq_available(),
        "note": "Groq is optional. When it is not configured, extraction uses deterministic parsers and the assistant answers "
                "from your records using deterministic retrieval - no fake AI responses are generated.",
        "agents": AGENT_CATALOG,
        "recent_runs": [
            {"id": r.id, "agent": r.agent_name, "status": r.status, "mode": r.mode, "duration_ms": r.duration_ms,
             "detail": r.detail, "created_at": iso(r.created_at)}
            for r in runs
        ],
    }
