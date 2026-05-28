import logging
from openai import OpenAI

logger = logging.getLogger(__name__)

_BASE_URL = "https://models.inference.ai.azure.com"


class CopilotClient:
    def __init__(self, github_pat: str):
        self._client = OpenAI(
            base_url=_BASE_URL,
            api_key=github_pat,
        )

    def chat(self, messages: list[dict], model: str, max_tokens: int = 16384) -> str:
        logger.info("Calling GitHub Models API (model=%s, messages=%d)", model, len(messages))
        response = self._client.chat.completions.create(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.2,
        )
        return response.choices[0].message.content
