"""Provider-independent LLM and embedding interfaces (architecture §5).

Concrete paid adapters arrive in Phase 4; Phase 2 ships only the interfaces and a fake provider.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel

Role = Literal["qa", "extract_cheap", "extract_strong", "embed"]


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    messages: list[Message]
    max_output_tokens: int = 1024
    temperature: float = 0.0
    prompt_version: str


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0


class LLMResponse(BaseModel):
    text: str
    model: str
    usage: Usage


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate(self, req: LLMRequest) -> LLMResponse: ...

    def estimate_cost(self, usage: Usage) -> Decimal: ...


class EmbeddingProvider(Protocol):
    name: str
    model: str
    dim: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
