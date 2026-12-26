"""One small LLM interface with three providers, chosen by LLM_PROVIDER.

ollama: local model (default, free).  api: any OpenAI-compatible endpoint.
fake: deterministic, no network; used by tests and CI.
"""

import json
import re
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from app.config import settings

Message = dict[str, str]


class LLMClient(Protocol):
    name: str

    def chat(self, messages: list[Message], json_schema: dict[str, Any] | None = None) -> str:
        """Return the reply text. With json_schema, the reply must be JSON matching it."""
        ...


class OllamaClient:
    def __init__(self, url: str, model: str) -> None:
        self.url, self.model, self.name = url.rstrip("/"), model, f"ollama:{model}"

    def chat(self, messages: list[Message], json_schema: dict[str, Any] | None = None) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0, "num_ctx": 4096},
        }
        if json_schema:
            body["format"] = json_schema  # Ollama constrains decoding to this schema
        response = httpx.post(f"{self.url}/api/chat", json=body, timeout=180)
        response.raise_for_status()
        return str(response.json()["message"]["content"])


class OpenAICompatClient:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.base_url, self.api_key, self.model, self.name = base_url.rstrip("/"), api_key, model, f"api:{model}"

    def chat(self, messages: list[Message], json_schema: dict[str, Any] | None = None) -> str:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0}
        if json_schema:
            # json_object is the most widely supported mode; the prompt describes the fields.
            body["response_format"] = {"type": "json_object"}
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=120,
        )
        response.raise_for_status()
        return str(response.json()["choices"][0]["message"]["content"])


# Canned answers for the fake provider, matched by phrases in the question.
FAKE_SQL = [
    (
        ("overdue", "past due"),
        "SELECT count(*) AS loans_90_plus FROM lending.loans WHERE days_past_due >= 90",
        ["90+ days overdue"],
    ),
    (("product",), "SELECT product, count(*) AS loans FROM lending.loans GROUP BY product ORDER BY loans DESC", []),
    (
        ("month",),
        "SELECT date_trunc('month', ordered_at)::date AS month, sum(total_inr) AS revenue FROM store.orders "
        "WHERE status <> 'cancelled' GROUP BY 1 ORDER BY 1",
        ["Revenue excludes cancelled orders"],
    ),
    (
        ("state",),
        "SELECT state, count(*) AS borrowers FROM lending.borrowers GROUP BY state ORDER BY borrowers DESC",
        [],
    ),
    (("customer",), "SELECT customer_id, full_name, city FROM store.customers ORDER BY customer_id LIMIT 20", []),
]


class FakeClient:
    """Deterministic stand-in for an LLM.

    With a script, it returns the scripted replies in order (tests use this).
    Without one, it answers a few known questions so the app works in CI and e2e tests.
    """

    name = "fake"

    def __init__(self, script: list[str] | None = None, on_call: Callable[[list[Message]], None] | None = None):
        self.script = list(script) if script is not None else None
        self.calls: list[list[Message]] = []
        self.on_call = on_call

    def chat(self, messages: list[Message], json_schema: dict[str, Any] | None = None) -> str:
        self.calls.append(list(messages))  # a copy: the caller keeps appending to its list
        if self.on_call:
            self.on_call(messages)
        if self.script is not None:
            return self.script.pop(0)
        if not json_schema:  # the summary step
            rows = re.search(r"returned (\d+) rows?", messages[-1]["content"])
            return f"The query returned {rows.group(1) if rows else 'some'} rows. See the table for details."
        question = messages[-1]["content"].lower()
        if any(w in question for w in ("failed", "rejected", "not valid json", "no sql")):  # retry turn: give up
            return json.dumps({"answerable": False, "sql": None, "assumptions": [], "clarifying_question": None})
        if "best" in question:
            return json.dumps(
                {
                    "answerable": False,
                    "sql": None,
                    "assumptions": [],
                    "clarifying_question": "Best by which measure: revenue, units sold or rating?",
                }
            )
        for phrases, sql, assumptions in FAKE_SQL:
            if any(p in question for p in phrases):
                return json.dumps(
                    {"answerable": True, "sql": sql, "assumptions": assumptions, "clarifying_question": None}
                )
        return json.dumps({"answerable": False, "sql": None, "assumptions": [], "clarifying_question": None})


def get_client(provider: str | None = None) -> LLMClient:
    provider = provider or settings.llm_provider
    if provider == "ollama":
        return OllamaClient(settings.ollama_url, settings.ollama_model)
    if provider == "api":
        return OpenAICompatClient(settings.llm_api_base_url, settings.llm_api_key, settings.llm_api_model)
    if provider == "fake":
        return FakeClient()
    raise ValueError(f"unknown LLM_PROVIDER {provider!r}")
