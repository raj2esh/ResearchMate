"""Deterministic providers for tests: no network, no cost."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from decimal import Decimal

from researchmate.providers.base import LLMRequest, LLMResponse, Usage


class FakeLLMProvider:
    name = "fake"

    def __init__(self, responder: Callable[[LLMRequest], str] | None = None, model: str = "fake-1") -> None:
        self.model = model
        self._responder = responder or (lambda req: req.messages[-1].content)
        self.calls: list[LLMRequest] = []

    async def generate(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        text = self._responder(req)
        n_in = sum(len(m.content.split()) for m in req.messages)
        return LLMResponse(
            text=text, model=self.model, usage=Usage(input_tokens=n_in, output_tokens=len(text.split()))
        )

    def estimate_cost(self, usage: Usage) -> Decimal:
        return Decimal(0)


class FakeEmbeddingProvider:
    name = "fake"

    def __init__(self, dim: int = 8, model: str = "fake-embed-1") -> None:
        self.dim, self.model = dim, model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            digest = hashlib.sha256(t.encode()).digest()
            out.append([digest[i % len(digest)] / 255.0 for i in range(self.dim)])
        return out
