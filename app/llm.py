"""Model adapter for the cost explainer. It explains numbers it is given; it changes no budget.

OfflineModel is deterministic and used for tests and the demo. BedrockModel calls Amazon Bedrock through the
Converse API when FINOPS_MODEL_PROVIDER=bedrock. Both receive the same facts, including the record ids to cite.
"""

from __future__ import annotations

from typing import Protocol

from app.config import Settings


class Explainer(Protocol):
    name: str

    def explain(self, facts: list[str]) -> str: ...


class OfflineModel:
    name = "offline-explainer-v1"

    def explain(self, facts: list[str]) -> str:
        return " ".join(facts)


class BedrockModel:
    """Explains with a Bedrock model. Needs AWS credentials; not used in tests."""

    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def explain(self, facts: list[str]) -> str:
        prompt = "Explain these cost changes in plain language. Use only these facts.\n- " + "\n- ".join(facts)
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 300, "temperature": 0},
        )
        return resp["output"]["message"]["content"][0]["text"].strip()


def build_model(settings: Settings) -> Explainer:
    return BedrockModel(settings) if settings.model_provider == "bedrock" else OfflineModel()
