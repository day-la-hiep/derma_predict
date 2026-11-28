import logging
from typing import Any

from app.context.agent_context import AgentContext
from app.dto.turn_request import TurnRequest
from app.config.settings import settings
from app.deps import get_consultation_client

logger = logging.getLogger(__name__)


async def build_context(req: TurnRequest) -> AgentContext:
    conversation = await get_consultation_client().get_conversation(req.conversation_id) or {}
    profile_id = conversation.get("patient_profile_id") or ""
    return AgentContext(
        user_id=conversation.get("user_id") or "",
        patient_profile_id=profile_id,
        conversation_id=req.conversation_id,
        message_id=req.message_id,
        image_keys=[a.storage_key for a in (req.attached_files or []) if a.content_type.startswith("image/")],
        model=settings.AGENT_MODEL_CHOICES.get(conversation.get("model") or "", ""),
        image_model=conversation.get("image_model") or settings.SKIN_CNN_DEFAULT_MODEL,
    )
