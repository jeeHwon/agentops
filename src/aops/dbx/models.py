"""Model calls through Unity Gateway: `system.ai.*` model services at `/ai-gateway/mlflow/v1`.

aops itself calls a model in two places (the evaluation's answer and judge models, the content review). Both go
through the gateway rather than `/serving-endpoints`: a workspace that enforces Unity Gateway turns the
`databricks-*` pay-per-token endpoints off, and the gateway is where usage, limits and guardrails apply.
"""

from __future__ import annotations

from typing import Any

PATH = "/ai-gateway/mlflow/v1/chat/completions"


def service_name(model: str) -> str:
    """The model service a name means: `databricks-claude-sonnet-4-6` (a policy from before) is
    `system.ai.claude-sonnet-4-6`; a bare name is a system one; a full `<catalog>.<schema>.<service>` stays."""
    name = (model or "").strip()
    if name.startswith("databricks-"):
        name = name[len("databricks-"):]
    return name if "." in name else f"system.ai.{name}"


def chat_completions(w: Any, model: str, body: dict[str, Any]) -> dict[str, Any]:
    """One OpenAI-style chat completion (messages, tools, max_tokens…) through the gateway."""
    return w.api_client.do("POST", PATH, body={**body, "model": service_name(model)}) or {}


def text_of(response: dict[str, Any]) -> str:
    """The answer's text (some models return content parts)."""
    content = ((response.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if isinstance(content, list):
        content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    return str(content).strip()
