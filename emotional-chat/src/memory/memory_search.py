"""FTS5 + sqlite-vec 하이브리드 기억 검색 엔진

FTS5 키워드 검색과 sqlite-vec 벡터 KNN 검색을 결합하여
RRF(Reciprocal Rank Fusion)로 최종 순위를 결정한다.

검색 실패 시 단계적 폴백을 적용하여 서비스 중단을 방지한다:
    1. FTS5 + 벡터 검색 → RRF 합산
    2. FTS5만 사용 (벡터 검색 실패 시)
    3. 벡터 검색만 사용 (FTS5 결과 0건일 때)
    4. get_by_importance 폴백 (둘 다 실패 시)
"""
import logging
import time
from typing import Any

from src.memory.embedding import EmbeddingClient, serialize_f32
from src.memory.long_term import LongTermMemory

logger = logging.getLogger(__name__)


class MemorySearchEngine:
    """FTS5 + sqlite-vec 하이브리드 기억 검색 엔진

    LongTermMemory의 SQLite 커넥션에 직접 접근하여
    FTS5 전문 검색과 sqlite-vec 벡터 KNN 검색을 수행하고,
    RRF(Reciprocal Rank Fusion)로 두 결과를 합산한다.

    Args:
        long_term_memory: LongTermMemory 인스턴스 (_conn 속성 사용)
        embedding_client: EmbeddingClient 인스턴스 (벡터 검색용)
    """

    def __init__(
        self,
        long_term_memory: LongTermMemory,
        embedding_client: EmbeddingClient,
    ) -> None:
        self._long_mem = long_term_memory
        self._embedding_client = embedding_client
        logger.info("[memory-search] init 완료")

    # ------------------------------------------------------------------
    # 공개 API
    # ------------------------------------------------------------------

    async def search(self, query_text: str, limit: int = 5) -> list[dict]:
        """사용자 메시지를 기반으로 관련 기억을 검색한다.

        1단계: FTS5 키워드 검색 (query_text를 공백으로 분리하여 OR 검색)
        2단계: sqlite-vec 벡터 검색 (query_text를 임베딩하여 KNN 검색)
        3단계: RRF(Reciprocal Rank Fusion)로 두 결과를 합산
        4단계: 최종 점수 상위 limit개 반환

        검색 실패 시 단계적 폴백을 적용한다.

        Args:
            query_text: 검색할 텍스트 (사용자 메시지)
            limit: 반환할 최대 기억 수

        Returns:
            기억 dict 리스트 (id, category, content, importance, rrf_score 포함)
        """
        if not query_text or not query_text.strip():
            logger.debug("[memory-search] search skip: 빈 검색어 → importance 폴백")
            return self._fallback_by_importance(limit)

        query_text = query_text.strip()
        start_ms = time.monotonic()
        logger.debug(
            "[memory-search] search 시작 query_len=%d limit=%d",
            len(query_text), limit,
        )

        # 1단계: FTS5 키워드 검색
        fts_results = self._fts5_search(query_text, limit=20)
        logger.debug("[memory-search] fts5 결과 count=%d", len(fts_results))

        # 2단계: sqlite-vec 벡터 검색
        vec_results: list[dict] = []
        vec_failed = False
        try:
            vec_results = await self._vec_search(query_text, limit=20)
            logger.debug("[memory-search] vec 결과 count=%d", len(vec_results))
        except Exception as e:
            logger.warning(
                "[memory-search] vec 실패 (FTS5만 사용): %s", e
            )
            vec_failed = True

        # 3단계: 폴백 분기 + RRF 합산
        if not fts_results and not vec_results:
            # 둘 다 결과 없음 → importance 폴백
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            logger.info(
                "[memory-search] search 완료 strategy=importance count=0 duration_ms=%d",
                duration_ms,
            )
            return self._fallback_by_importance(limit)

        if not fts_results:
            # FTS5 결과 0건 → 벡터 검색 결과만 사용
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            result = self._to_result_list(vec_results, limit)
            logger.info(
                "[memory-search] search 완료 strategy=vec_only count=%d duration_ms=%d",
                len(result), duration_ms,
            )
            return result

        if not vec_results:
            # 벡터 검색 실패 또는 결과 0건 → FTS5 결과만 사용
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            result = self._to_result_list(fts_results, limit)
            strategy = "fts_only_vec_failed" if vec_failed else "fts_only_vec_empty"
            logger.info(
                "[memory-search] search 완료 strategy=%s count=%d duration_ms=%d",
                strategy, len(result), duration_ms,
            )
            return result

        # 4단계: RRF 합산
        merged = self._rrf_merge(fts_results, vec_results)
        duration_ms = int((time.monotonic() - start_ms) * 1000)
        logger.info(
            "[memory-search] search 완료 strategy=rrf merged=%d returned=%d duration_ms=%d",
            len(merged), min(limit, len(merged)), duration_ms,
        )
        return merged[:limit]

    # ------------------------------------------------------------------
    # FTS5 키워드 검색
    # ------------------------------------------------------------------

    def _fts5_search(self, query_text: str, limit: int = 20) -> list[dict]:
        """FTS5 키워드 검색. BM25 랭킹 사용.

        query_text를 공백으로 분리하고 OR로 연결하여 검색한다.
        예: "초코 산책" → "초코 OR 산책"

        Args:
            query_text: 검색할 텍스트
            limit: 최대 반환 건수

        Returns:
            검색 결과 dict 리스트 (id, category, content, importance, fts_rank 포함)
        """
        try:
            match_query = self._build_fts_match_query(query_text)
            if not match_query:
                return []

            conn = self._long_mem._conn
            cursor = conn.execute(
                """
                SELECT m.id, m.category, m.content, m.importance, fts.rank
                FROM fts_memories fts
                JOIN memories m ON m.id = fts.rowid
                WHERE fts_memories MATCH ?
                ORDER BY fts.rank
                LIMIT ?
                """,
                (match_query, limit),
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": row["id"],
                    "category": row["category"],
                    "content": row["content"],
                    "importance": row["importance"],
                    "fts_rank": row["rank"],
                }
                for row in rows
            ]

        except Exception as e:
            logger.warning("[memory-search] fts5 오류: %s", e)
            return []

    def _build_fts_match_query(self, query_text: str) -> str:
        """FTS5 MATCH 쿼리 문자열 생성.

        공백으로 분리한 토큰을 OR로 연결한다.
        FTS5 특수문자를 이스케이프하여 쿼리 오류를 방지한다.

        Args:
            query_text: 원본 검색 텍스트

        Returns:
            FTS5 MATCH 쿼리 문자열 (예: "초코 OR 산책")
        """
        # FTS5 특수문자 제거 (쌍따옴표는 이스케이프)
        cleaned = query_text.replace('"', '""')
        tokens = cleaned.split()
        # 빈 토큰 제거
        tokens = [t.strip() for t in tokens if t.strip()]
        if not tokens:
            return ""

        # 각 토큰을 쌍따옴표로 감싸서 안전하게 처리
        safe_tokens = [f'"{token}"' for token in tokens]
        return " OR ".join(safe_tokens)

    # ------------------------------------------------------------------
    # sqlite-vec 벡터 KNN 검색
    # ------------------------------------------------------------------

    async def _vec_search(self, query_text: str, limit: int = 20) -> list[dict]:
        """sqlite-vec 벡터 KNN 검색. 코사인 거리 사용.

        query_text를 임베딩하여 serialize_f32()로 직렬화한 뒤
        vec_memories 가상 테이블에서 KNN 검색을 수행한다.

        Args:
            query_text: 검색할 텍스트
            limit: 최대 반환 건수

        Returns:
            검색 결과 dict 리스트 (id, category, content, importance, vec_distance 포함)

        Raises:
            Exception: 임베딩 API 호출 실패 등
        """
        # 쿼리 텍스트를 임베딩 벡터로 변환
        query_vector = await self._embedding_client.embed(query_text)
        query_bytes = serialize_f32(query_vector)

        conn = self._long_mem._conn
        cursor = conn.execute(
            """
            SELECT v.memory_id, v.distance, m.category, m.content, m.importance
            FROM vec_memories v
            JOIN memories m ON m.id = v.memory_id
            WHERE v.embedding MATCH ?
              AND k = ?
            ORDER BY v.distance
            """,
            (query_bytes, limit),
        )
        rows = cursor.fetchall()
        return [
            {
                "id": row["memory_id"],
                "category": row["category"],
                "content": row["content"],
                "importance": row["importance"],
                "vec_distance": row["distance"],
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # RRF (Reciprocal Rank Fusion) 합산
    # ------------------------------------------------------------------

    def _rrf_merge(
        self,
        fts_results: list[dict],
        vec_results: list[dict],
        k: int = 60,
        weight_fts: float = 1.0,
        weight_vec: float = 1.0,
    ) -> list[dict]:
        """RRF(Reciprocal Rank Fusion)로 두 검색 결과를 합산.

        각 검색 결과의 순위(rank, 1부터 시작)를 기반으로 점수를 계산한다:
            score = weight_fts * 1/(k + fts_rank) + weight_vec * 1/(k + vec_rank)

        두 결과에 모두 있는 항목은 합산, 하나에만 있으면 해당 점수만 부여한다.
        최종 점수 내림차순으로 정렬하여 반환한다.

        Args:
            fts_results: FTS5 검색 결과 (순위순)
            vec_results: 벡터 검색 결과 (순위순)
            k: RRF 상수 (기본 60)
            weight_fts: FTS5 가중치
            weight_vec: 벡터 검색 가중치

        Returns:
            RRF 점수 내림차순 정렬된 기억 dict 리스트 (rrf_score 포함)
        """
        # memory_id → 기억 정보 매핑 (중복 방지용)
        memory_map: dict[int, dict[str, Any]] = {}
        # memory_id → RRF 점수
        score_map: dict[int, float] = {}

        # FTS5 결과 처리 (rank = 1-based 순위)
        for rank, item in enumerate(fts_results, start=1):
            mem_id = item["id"]
            memory_map[mem_id] = {
                "id": mem_id,
                "category": item["category"],
                "content": item["content"],
                "importance": item["importance"],
            }
            score_map[mem_id] = weight_fts / (k + rank)

        # 벡터 검색 결과 처리
        for rank, item in enumerate(vec_results, start=1):
            mem_id = item["id"]
            if mem_id not in memory_map:
                memory_map[mem_id] = {
                    "id": mem_id,
                    "category": item["category"],
                    "content": item["content"],
                    "importance": item["importance"],
                }
            # 기존 FTS 점수에 벡터 점수 합산
            score_map[mem_id] = score_map.get(mem_id, 0.0) + weight_vec / (
                k + rank
            )

        # 점수 내림차순 정렬
        sorted_ids = sorted(score_map, key=lambda mid: score_map[mid], reverse=True)

        results: list[dict] = []
        for mem_id in sorted_ids:
            entry = memory_map[mem_id].copy()
            entry["rrf_score"] = round(score_map[mem_id], 6)
            results.append(entry)

        return results

    # ------------------------------------------------------------------
    # 폴백 및 유틸리티
    # ------------------------------------------------------------------

    def _fallback_by_importance(self, limit: int) -> list[dict]:
        """FTS5·벡터 검색 모두 실패 시 중요도 기반 폴백.

        LongTermMemory.get_by_importance()를 사용하여 중요도순 기억을 반환한다.

        Args:
            limit: 반환할 최대 건수

        Returns:
            기억 dict 리스트
        """
        try:
            memories = self._long_mem.get_by_importance(limit)
            logger.debug(
                "[memory-search] importance fallback 완료 count=%d",
                len(memories),
            )
            return memories
        except Exception as e:
            logger.error("[memory-search] importance fallback 실패: %s", e)
            return []

    def _to_result_list(
        self, results: list[dict], limit: int
    ) -> list[dict]:
        """단일 검색 결과를 표준 형식으로 변환.

        FTS5 또는 벡터 검색 결과만 사용할 때,
        rrf_score 없이 원래 순위를 유지하여 반환한다.

        Args:
            results: 검색 결과 리스트
            limit: 반환할 최대 건수

        Returns:
            표준화된 기억 dict 리스트
        """
        output: list[dict] = []
        for item in results[:limit]:
            entry = {
                "id": item["id"],
                "category": item["category"],
                "content": item["content"],
                "importance": item["importance"],
            }
            # FTS5 결과인 경우 fts_rank 포함
            if "fts_rank" in item:
                entry["fts_rank"] = item["fts_rank"]
            # 벡터 결과인 경우 vec_distance 포함
            if "vec_distance" in item:
                entry["vec_distance"] = item["vec_distance"]
            output.append(entry)
        return output
