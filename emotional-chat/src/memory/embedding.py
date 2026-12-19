"""OpenRouter Embedding API 클라이언트

OpenRouter의 Embedding API를 사용하여 텍스트를 벡터로 변환한다.
sqlite-vec용 직렬화 유틸리티와 코사인 유사도 계산 함수를 포함한다.
"""
import logging
import math
import struct
import time
from typing import TYPE_CHECKING, Any, Optional

import httpx

if TYPE_CHECKING:
    from src.billing import CostTracker

logger = logging.getLogger(__name__)

# OpenRouter Embedding API 엔드포인트
OPENROUTER_EMBEDDING_URL = "https://openrouter.ai/api/v1/embeddings"


def serialize_f32(vector: list[float]) -> bytes:
    """float 벡터를 sqlite-vec용 바이너리(little-endian float32)로 직렬화

    Args:
        vector: float 리스트

    Returns:
        struct.pack으로 직렬화된 bytes
    """
    return struct.pack(f"<{len(vector)}f", *vector)


def deserialize_f32(data: bytes) -> list[float]:
    """sqlite-vec용 바이너리(little-endian float32)를 float 리스트로 역직렬화

    Args:
        data: serialize_f32로 직렬화된 bytes

    Returns:
        float 리스트
    """
    count = len(data) // 4  # float32 = 4 bytes
    return list(struct.unpack(f"<{count}f", data))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """두 벡터의 코사인 유사도 계산

    Args:
        a: 첫 번째 벡터
        b: 두 번째 벡터

    Returns:
        코사인 유사도 (-1.0 ~ 1.0)

    Raises:
        ValueError: 벡터 차원이 다를 때
    """
    if len(a) != len(b):
        raise ValueError(f"벡터 차원 불일치: {len(a)} != {len(b)}")

    dot_product = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    return dot_product / (norm_a * norm_b)


class EmbeddingClient:
    """OpenRouter Embedding API 클라이언트

    config dict에서 api_keys.openrouter, embedding.model, embedding.dimensions를 읽어
    텍스트를 벡터로 변환한다.

    Args:
        config: 설정 딕셔너리 (api_keys.openrouter, embedding.model, embedding.dimensions 포함)
    """

    def __init__(
        self,
        config: dict[str, Any],
        cost_tracker: Optional["CostTracker"] = None,
    ) -> None:
        api_keys = config.get("api_keys", {})
        embedding_cfg = config.get("embedding", {})

        self._api_key: str = api_keys.get("openrouter", "")
        self._model: str = embedding_cfg.get("model", "openai/text-embedding-3-large")
        self._dimensions: int = embedding_cfg.get("dimensions", 3072)
        self._batch_size: int = embedding_cfg.get("batch_size", 20)
        self._cost_tracker = cost_tracker

        if not self._api_key:
            logger.warning(
                "[memory-embed] init 경고: OpenRouter API 키 미설정 — 임베딩 기능 사용 불가"
            )

        # httpx 비동기 클라이언트 (재사용)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )

        logger.info(
            "[memory-embed] init 완료 model=%s dimensions=%d batch_size=%d",
            self._model,
            self._dimensions,
            self._batch_size,
        )

    async def embed(self, text: str) -> list[float]:
        """단일 텍스트를 임베딩 벡터로 변환

        Args:
            text: 임베딩할 텍스트

        Returns:
            임베딩 벡터 (float 리스트)

        Raises:
            httpx.HTTPStatusError: API 호출 실패 시
            ValueError: 응답 형식이 올바르지 않을 때
        """
        result = await self._request_embeddings([text])
        return result[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """여러 텍스트를 배치로 임베딩 벡터 변환

        batch_size 설정값에 따라 자동으로 분할 요청한다.

        Args:
            texts: 임베딩할 텍스트 리스트

        Returns:
            임베딩 벡터 리스트 (각 원소는 float 리스트)

        Raises:
            httpx.HTTPStatusError: API 호출 실패 시
            ValueError: 응답 형식이 올바르지 않을 때
        """
        if not texts:
            return []

        all_embeddings: list[list[float]] = []

        # batch_size 단위로 분할 요청
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            logger.debug(
                "[memory-embed] batch 요청 progress=%d/%d",
                i + len(batch), len(texts),
            )
            batch_result = await self._request_embeddings(batch)
            all_embeddings.extend(batch_result)

        return all_embeddings

    async def _request_embeddings(self, texts: list[str]) -> list[list[float]]:
        """OpenRouter Embedding API 호출

        Args:
            texts: 임베딩할 텍스트 리스트 (batch_size 이하)

        Returns:
            임베딩 벡터 리스트

        Raises:
            httpx.HTTPStatusError: API 호출 실패 시
            ValueError: 응답 파싱 실패 시
        """
        payload = {
            "model": self._model,
            "input": texts,
            "dimensions": self._dimensions,
            # OpenRouter Usage Accounting — usage.cost 필드를 응답에 포함
            "usage": {"include": True},
        }

        start_ms = time.monotonic()
        logger.debug(
            "[memory-embed] api 시작 model=%s count=%d", self._model, len(texts)
        )
        try:
            response = await self._client.post(OPENROUTER_EMBEDDING_URL, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            latency_ms = int((time.monotonic() - start_ms) * 1000)
            logger.error(
                "[memory-embed] api 실패: HTTPStatusError status=%d latency_ms=%d body=%r",
                e.response.status_code, latency_ms, e.response.text[:200],
            )
            raise
        except httpx.RequestError as e:
            latency_ms = int((time.monotonic() - start_ms) * 1000)
            logger.error(
                "[memory-embed] api 실패: RequestError %s latency_ms=%d",
                str(e), latency_ms,
            )
            raise

        latency_ms = int((time.monotonic() - start_ms) * 1000)
        data = response.json()

        # 응답에서 임베딩 벡터 추출
        if "data" not in data:
            logger.error(
                "[memory-embed] api 실패: 응답 'data' 필드 없음 preview=%r",
                str(data)[:200],
            )
            raise ValueError("임베딩 API 응답 형식 오류: 'data' 필드 없음")

        # index 순서대로 정렬하여 반환
        sorted_items = sorted(data["data"], key=lambda x: x.get("index", 0))
        embeddings = [item["embedding"] for item in sorted_items]

        logger.debug(
            "[memory-embed] api 완료 count=%d dims=%d latency_ms=%d",
            len(embeddings),
            len(embeddings[0]) if embeddings else 0,
            latency_ms,
        )

        # 비용 추적 — 외부 API 흐름 보호를 위해 예외 흡수
        await self._record_cost(data)

        return embeddings

    async def _record_cost(self, data: dict[str, Any]) -> None:
        """OpenRouter 임베딩 응답에서 cost/토큰을 추출하여 CostTracker에 기록.

        cost_tracker 미주입 또는 임의 예외 → 무음 무시 (로그만).
        """
        if self._cost_tracker is None:
            return
        try:
            usage = data.get("usage") or {}
            input_tokens = int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
            cost_raw = usage.get("cost")
            cost_usd: Optional[float]
            if cost_raw is None:
                cost_usd = None
            else:
                try:
                    cost_usd = float(cost_raw)
                except (TypeError, ValueError):
                    cost_usd = None

            request_id = data.get("id")
            await self._cost_tracker.record_embedding(
                model=self._model,
                input_tokens=input_tokens,
                cost_usd=cost_usd,
                request_id=str(request_id) if request_id else None,
            )
        except Exception as e:
            logger.warning("[memory-embed] cost record 실패 (무시): %s", e)

    async def close(self) -> None:
        """httpx 클라이언트 종료"""
        await self._client.aclose()
        logger.debug("[memory-embed] close 완료")
