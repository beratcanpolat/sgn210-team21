import os
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class DifyAPIError(Exception):
    """Raised when the Dify Chatflow API cannot provide a valid answer."""


def call_dify_chatflow(query: str, user_id: str, approved_context: str) -> dict[str, Any]:
    base_url = os.getenv(
        "DIFY_API_BASE_URL", "https://api.dify.ai/v1"
    ).rstrip("/")
    api_key = os.getenv("DIFY_API_KEY", "").strip()

    if not api_key:
        logger.warning("Dify: missing API key")
        raise DifyAPIError("Dify API key is not configured.")

    payload = {
        "inputs": {"approved_context": approved_context},
        "query": query,
        "response_mode": "blocking",
        "user": user_id,
    }

    try:
        response = httpx.post(
            f"{base_url}/chat-messages",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=httpx.Timeout(90.0, connect=10.0),
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning("Dify: error=%s status=%s", type(exc).__name__, status)
        raise DifyAPIError("Dify request failed.") from exc

    if not isinstance(data, dict):
        logger.warning("Dify: invalid response shape")
        raise DifyAPIError("Invalid Dify response.")
    answer = data.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        logger.warning("Dify: missing or empty answer")
        raise DifyAPIError("Dify returned an empty or invalid answer.")

    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        logger.warning("Dify: invalid metadata")
        raise DifyAPIError("Invalid Dify metadata.")
    resources = metadata.get("retriever_resources", [])
    if not isinstance(resources, list):
        logger.warning("Dify: invalid references")
        raise DifyAPIError("Invalid Dify references.")

    return {
        "answer": answer.strip(),
        "resources": resources,
    }

