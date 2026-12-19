"""장기 기억 (SQLite 기반)

대화에서 추출한 핵심 정보를 SQLite에 영구 저장한다.
카테고리: fact, preference, event, summary
sqlite-vec 벡터 검색 및 FTS5 전문 검색을 지원한다.
"""
import logging
import sqlite3
import time
from datetime import datetime
from typing import Optional

import sqlite_vec

logger = logging.getLogger(__name__)


class LongTermMemory:
    """SQLite 기반 장기 기억 저장소

    sqlite-vec 확장을 로드하여 벡터 유사도 검색을 지원하고,
    FTS5 가상 테이블로 전문 검색을 지원한다.

    Args:
        db_path: SQLite 데이터베이스 파일 경로
        embedding_dimensions: 임베딩 벡터 차원 수 (기본값 3072)
    """

    def __init__(self, db_path: str, embedding_dimensions: int = 3072) -> None:
        self._db_path = db_path
        self._embedding_dimensions = embedding_dimensions
        logger.info(
            "[memory-long] init 시작 db=%s dims=%d",
            db_path, embedding_dimensions,
        )
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._load_extensions()
        self._create_tables()
        self._migrate_tables()
        logger.info("[memory-long] init 완료 db=%s", db_path)

    def _load_extensions(self) -> None:
        """sqlite-vec 확장 로드"""
        try:
            self._conn.enable_load_extension(True)
            sqlite_vec.load(self._conn)
            self._conn.enable_load_extension(False)
            logger.debug("[memory-long] sqlite-vec 로드 완료")
        except Exception as e:
            logger.error("[memory-long] sqlite-vec 로드 실패: %s", str(e))
            raise

    def _create_tables(self) -> None:
        """기본 테이블 생성"""
        # memories 기본 테이블
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                importance REAL DEFAULT 0.5,
                embedding BLOB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_accessed TIMESTAMP,
                access_count INTEGER DEFAULT 0
            )
        """)
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_importance ON memories(importance DESC)"
        )

        # sqlite-vec 벡터 가상 테이블
        self._conn.execute(f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_memories USING vec0(
                memory_id INTEGER PRIMARY KEY,
                embedding float[{self._embedding_dimensions}]
            )
        """)

        # FTS5 전문 검색 가상 테이블
        self._conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_memories USING fts5(
                content,
                content_rowid=id,
                tokenize='unicode61'
            )
        """)

        self._conn.commit()
        logger.debug(
            "[memory-long] db tx commit table=memories,vec_memories,fts_memories op=create_tables"
        )

    def _migrate_tables(self) -> None:
        """기존 DB 마이그레이션 (embedding 컬럼 추가)

        memories 테이블에 embedding 컬럼이 없으면 ALTER TABLE로 추가한다.
        """
        cursor = self._conn.execute("PRAGMA table_info(memories)")
        columns = {row[1] for row in cursor.fetchall()}

        if "embedding" not in columns:
            logger.info(
                "[memory-long] migrate 시작 table=memories col=embedding"
            )
            logger.debug(
                "[memory-long] db tx begin table=memories op=add_column col=embedding"
            )
            self._conn.execute("ALTER TABLE memories ADD COLUMN embedding BLOB")
            self._conn.commit()
            logger.debug(
                "[memory-long] db tx commit table=memories op=add_column col=embedding"
            )
            logger.info(
                "[memory-long] migrate 완료 table=memories col=embedding"
            )

    def store(
        self,
        category: str,
        content: str,
        importance: float = 0.5,
        embedding: Optional[bytes] = None,
    ) -> int:
        """기억 저장

        memories 테이블에 기억을 저장하고, embedding이 제공되면
        vec_memories와 fts_memories에도 함께 저장한다.

        Args:
            category: fact, preference, event, summary
            content: 기억 내용
            importance: 중요도 (0.0~1.0)
            embedding: 직렬화된 임베딩 벡터 (serialize_f32 결과, Optional)

        Returns:
            저장된 기억의 ID
        """
        start_ms = time.monotonic()
        logger.debug(
            "[memory-long] db tx begin table=memories op=store category=%s",
            category,
        )
        cursor = self._conn.execute(
            "INSERT INTO memories (category, content, importance, embedding) VALUES (?, ?, ?, ?)",
            (category, content, importance, embedding),
        )
        mem_id = cursor.lastrowid

        # 임베딩이 있으면 벡터 검색 테이블에도 저장
        if embedding is not None:
            try:
                self._conn.execute(
                    "INSERT INTO vec_memories (memory_id, embedding) VALUES (?, ?)",
                    (mem_id, embedding),
                )
                logger.debug(
                    "[memory-long] vec index 저장 완료 memory_id=%d", mem_id
                )
            except Exception as e:
                logger.warning(
                    "[memory-long] vec_memories 저장 실패: %s memory_id=%d",
                    str(e), mem_id,
                )

        # FTS5 전문 검색 테이블에도 저장
        try:
            self._conn.execute(
                "INSERT INTO fts_memories (rowid, content) VALUES (?, ?)",
                (mem_id, content),
            )
            logger.debug(
                "[memory-long] fts index 저장 완료 memory_id=%d", mem_id
            )
        except Exception as e:
            logger.warning(
                "[memory-long] fts_memories 저장 실패: %s memory_id=%d",
                str(e), mem_id,
            )

        self._conn.commit()
        logger.debug(
            "[memory-long] db tx commit table=memories op=store id=%d", mem_id
        )
        duration_ms = int((time.monotonic() - start_ms) * 1000)
        logger.info(
            "[memory-long] store 완료 id=%d category=%s importance=%.2f duration_ms=%d",
            mem_id, category, importance, duration_ms,
        )
        return mem_id

    def get_by_importance(self, limit: int = 10) -> list[dict]:
        """중요도 순으로 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories ORDER BY importance DESC, last_accessed DESC LIMIT ?",
            (limit,),
        )
        rows = cursor.fetchall()
        # 접근 시 last_accessed 업데이트
        for row in rows:
            self._conn.execute(
                "UPDATE memories SET last_accessed = ?, access_count = access_count + 1 WHERE id = ?",
                (datetime.now().isoformat(), row["id"]),
            )
        self._conn.commit()
        return [dict(row) for row in rows]

    def get_by_category(self, category: str, limit: int = 20) -> list[dict]:
        """카테고리별 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories WHERE category = ? ORDER BY importance DESC LIMIT ?",
            (category, limit),
        )
        return [dict(row) for row in cursor.fetchall()]

    def get_all(self, limit: int = 100) -> list[dict]:
        """모든 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories ORDER BY importance DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def get_by_id(self, memory_id: int) -> dict | None:
        """특정 ID의 기억 조회

        access_count/last_accessed를 갱신하지 않고 단순 조회만 수행한다.

        Args:
            memory_id: 조회할 기억 ID

        Returns:
            기억 딕셔너리 또는 None (존재하지 않는 경우)
        """
        row = self._conn.execute(
            "SELECT id, category, content, importance, created_at, "
            "last_accessed, access_count FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()
        if not row:
            logger.debug(
                "[memory-long] get_by_id miss id=%d", memory_id
            )
            return None
        logger.debug(
            "[memory-long] get_by_id 완료 id=%d category=%s",
            memory_id, row["category"],
        )
        return {
            "id": row["id"],
            "category": row["category"],
            "content": row["content"],
            "importance": row["importance"],
            "created_at": row["created_at"],
            "last_accessed": row["last_accessed"],
            "access_count": row["access_count"],
        }

    def get_stats(self) -> dict:
        """기억 통계 반환

        Returns:
            total: 전체 기억 수
            by_category: 카테고리별 기억 수
            avg_importance: 평균 중요도 (소수점 3자리)
        """
        total = self._conn.execute(
            "SELECT COUNT(*) FROM memories"
        ).fetchone()[0]
        avg_imp = self._conn.execute(
            "SELECT AVG(importance) FROM memories"
        ).fetchone()[0] or 0.0
        rows = self._conn.execute(
            "SELECT category, COUNT(*) FROM memories GROUP BY category"
        ).fetchall()
        by_category = {row[0]: row[1] for row in rows}
        logger.debug(
            "[memory-long] stats 완료 total=%d categories=%s",
            total, list(by_category.keys()),
        )
        return {
            "total": total,
            "by_category": by_category,
            "avg_importance": round(avg_imp, 3),
        }

    def update(
        self,
        memory_id: int,
        content: str,
        importance: float,
        embedding: Optional[bytes] = None,
    ) -> None:
        """기존 기억 업데이트

        memories 테이블의 content, importance, embedding을 갱신하고,
        embedding이 제공되면 vec_memories도 갱신한다.

        Args:
            memory_id: 업데이트할 기억 ID
            content: 새 내용
            importance: 새 중요도
            embedding: 직렬화된 임베딩 벡터 (Optional)
        """
        logger.debug(
            "[memory-long] db tx begin table=memories op=update id=%d", memory_id
        )
        self._conn.execute(
            "UPDATE memories SET content = ?, importance = ?, embedding = ?, "
            "last_accessed = CURRENT_TIMESTAMP WHERE id = ?",
            (content, importance, embedding, memory_id),
        )

        # 벡터 검색 테이블도 갱신
        if embedding is not None:
            try:
                # 기존 벡터 삭제 후 재삽입 (sqlite-vec는 UPDATE 미지원)
                self._conn.execute(
                    "DELETE FROM vec_memories WHERE memory_id = ?", (memory_id,)
                )
                self._conn.execute(
                    "INSERT INTO vec_memories (memory_id, embedding) VALUES (?, ?)",
                    (memory_id, embedding),
                )
                logger.debug(
                    "[memory-long] vec index 갱신 완료 memory_id=%d", memory_id
                )
            except Exception as e:
                logger.warning(
                    "[memory-long] vec_memories 갱신 실패: %s memory_id=%d",
                    str(e), memory_id,
                )

        # FTS5 테이블 갱신
        try:
            self._conn.execute(
                "DELETE FROM fts_memories WHERE rowid = ?", (memory_id,)
            )
            self._conn.execute(
                "INSERT INTO fts_memories (rowid, content) VALUES (?, ?)",
                (memory_id, content),
            )
            logger.debug(
                "[memory-long] fts index 갱신 완료 memory_id=%d", memory_id
            )
        except Exception as e:
            logger.warning(
                "[memory-long] fts_memories 갱신 실패: %s memory_id=%d",
                str(e), memory_id,
            )

        self._conn.commit()
        logger.debug(
            "[memory-long] db tx commit table=memories op=update id=%d", memory_id
        )
        logger.debug(
            "[memory-long] update 완료 id=%d importance=%.2f preview=%r",
            memory_id, importance, content[:30],
        )

    def delete(self, memory_id: int) -> None:
        """기억 삭제

        memories, vec_memories, fts_memories 테이블에서 모두 삭제한다.
        """
        logger.debug(
            "[memory-long] db tx begin table=memories op=delete id=%d", memory_id
        )
        # 벡터 검색 테이블에서 삭제
        try:
            self._conn.execute(
                "DELETE FROM vec_memories WHERE memory_id = ?", (memory_id,)
            )
        except Exception as e:
            logger.warning(
                "[memory-long] vec_memories 삭제 무시 가능 오류: %s id=%d",
                str(e), memory_id,
            )

        # FTS 테이블에서 삭제
        try:
            self._conn.execute(
                "DELETE FROM fts_memories WHERE rowid = ?", (memory_id,)
            )
        except Exception as e:
            logger.warning(
                "[memory-long] fts_memories 삭제 무시 가능 오류: %s id=%d",
                str(e), memory_id,
            )

        # 기본 테이블에서 삭제
        self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self._conn.commit()
        logger.debug(
            "[memory-long] db tx commit table=memories op=delete id=%d", memory_id
        )
        logger.info("[memory-long] delete 완료 id=%d", memory_id)

    def clear_all(self) -> None:
        """모든 기억 삭제"""
        logger.debug(
            "[memory-long] db tx begin table=memories,vec_memories,fts_memories op=clear_all"
        )
        self._conn.execute("DELETE FROM vec_memories")
        self._conn.execute("DELETE FROM fts_memories")
        self._conn.execute("DELETE FROM memories")
        self._conn.commit()
        logger.debug(
            "[memory-long] db tx commit table=memories,vec_memories,fts_memories op=clear_all"
        )
        logger.info("[memory-long] clear_all 완료")

    def close(self) -> None:
        """DB 연결 종료"""
        self._conn.close()
        logger.info("[memory-long] close 완료 db=%s", self._db_path)
