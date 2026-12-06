from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.agent.orchestrator import run_chat_turn
from backend.database import get_db
from backend.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest, db: Session = Depends(get_db)):
    return run_chat_turn(db, payload)
