"""The API: a health check and the store support agent.

`/chat` has no spending cap or rate limit yet; those arrive with #4, before the
example is deployed anywhere public (#9).
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.agent import AgentReply, StoreAgent
from app.llm import ChatClient, LLMError
from app.store import load_store

app = FastAPI(title="launchpad example agent")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    email: str | None = Field(default=None, max_length=254)


@cache
def get_agent() -> StoreAgent:
    """Built on first use, so the app starts (and /health answers) without a model key."""
    return StoreAgent(ChatClient.from_env(), load_store())


def agent_dependency() -> StoreAgent:
    try:
        return get_agent()
    except LLMError as error:
        raise HTTPException(status_code=503, detail=f"model not configured: {error}") from None


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check for the host and for `docker compose`."""
    return {"status": "ok"}


@app.post("/chat")
async def chat(
    request: ChatRequest, agent: Annotated[StoreAgent, Depends(agent_dependency)]
) -> AgentReply:
    today = datetime.now(UTC).date()
    try:
        return await agent.answer(request.message, request.email, today)
    except LLMError as error:
        raise HTTPException(status_code=502, detail=f"model call failed: {error}") from None
