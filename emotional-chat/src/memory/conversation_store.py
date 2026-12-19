"""SQLite 기반 영구 대화 저장소

모든 대화 엔트리(사용자/어시스턴트)를 SQLite DB에 영구 저장한다.
ShortTermMemory(인메모리 deque)와 달리 서버 재시작 후에도 대화 이력이 유지된다.
"""
import logging
import sqlite3
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS conversation_entries (
    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    id        TEXT    UNIQUE NOT NULL,
    role      TEXT    NOT NULL,
    source    TEXT    NOT NULL,
    text      TEXT    NOT NULL,
    emotion   TEXT,
    timestamp INTEGER NOT NULL
)
"""


class ConversationStore:
    """SQLite 기반 대화 저장소

    Args:
        db_path: SQLite 데이터베이스 파일 경로
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        logger.info("[conv-store] init 시작 db=%s", db_path)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        logger.debug(
            "[conv-store] db tx begin table=conversation_entries op=create_table"
        )
        self._conn.execute(_CREATE_TABLE_SQL)
        self._conn.commit()
        logger.debug(
            "[conv-store] db tx commit table=conversation_entries op=create_table"
        )
        logger.info("[conv-store] init 완료 db=%s", db_path)

    def add(
        self,
        role: str,
        source: str,
        text: str,
        emotion: Optional[str] = None,
    ) -> dict:
        """대화 엔트리를 추가하고 생성된 엔트리를 dict로 반환한다.

        ID는 ``msg_{seq}`` 형식으로 AUTOINCREMENT seq 기반 단조 증가한다.

        Returns:
            {"id", "role", "source", "text", "emotion", "timestamp"}
        """
        timestamp = int(time.time() * 1000)
        start_ms = time.monotonic()

        with self._lock:
            logger.debug(
                "[conv-store] db tx begin table=conversation_entries op=add"
            )
            cursor = self._conn.execute(
                """
                INSERT INTO conversation_entries (id, role, source, text, emotion, timestamp)
                VALUES ('__placeholder__', ?, ?, ?, ?, ?)
                """,
                (role, source, text, emotion, timestamp),
            )
            seq = cursor.lastrowid
            entry_id = f"msg_{seq}"

            self._conn.execute(
                "UPDATE conversation_entries SET id = ? WHERE seq = ?",
                (entry_id, seq),
            )
            self._conn.commit()
            logger.debug(
                "[conv-store] db tx commit table=conversation_entries op=add id=%s",
                entry_id,
            )

        entry = {
            "id": entry_id,
            "role": role,
            "source": source,
            "text": text,
            "emotion": emotion,
            "timestamp": timestamp,
        }
        duration_ms = int((time.monotonic() - start_ms) * 1000)
        logger.info(
            "[conv-store] add 완료 id=%s role=%s source=%s text_len=%d duration_ms=%d",
            entry_id, role, source, len(text), duration_ms,
        )
        return entry

    def get_recent(self, limit: int = 50) -> list[dict]:
        """최근 N개 엔트리를 시간순(오래된 -> 최신)으로 반환한다."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT seq, id, role, source, text, emotion, timestamp
                FROM conversation_entries
                ORDER BY seq DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        # DESC로 가져온 뒤 뒤집어서 오래된→최신 순
        return [self._row_to_dict(r) for r in reversed(rows)]

    def get_before(
        self, before_id: Optional[str], limit: int = 50
    ) -> list[dict]:
        """특정 ID 이전의 엔트리를 시간순(오래된 -> 최신)으로 반환한다.

        Args:
            before_id: 이 ID 이전의 메시지를 조회. None이면 get_recent 위임.
            limit: 최대 반환 개수
        """
        if before_id is None:
            return self.get_recent(limit=limit)

        before_seq = self._id_to_seq(before_id)
        if before_seq is None:
            return []

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT seq, id, role, source, text, emotion, timestamp
                FROM conversation_entries
                WHERE seq < ?
                ORDER BY seq DESC
                LIMIT ?
                """,
                (before_seq, limit),
            ).fetchall()

        return [self._row_to_dict(r) for r in reversed(rows)]

    def count(self) -> int:
        """저장된 총 엔트리 수를 반환한다."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM conversation_entries"
            ).fetchone()
        return row[0]

    def has_more(self, before_id: str) -> bool:
        """해당 ID 이전에 엔트리가 더 있는지 반환한다."""
        before_seq = self._id_to_seq(before_id)
        if before_seq is None:
            return False

        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM conversation_entries WHERE seq < ?",
                (before_seq,),
            ).fetchone()
        return row[0] > 0

    def delete(self, entry_id: str) -> bool:
        """특정 대화 엔트리를 삭제한다.

        Args:
            entry_id: 삭제할 엔트리 ID (msg_N 형식)

        Returns:
            삭제 성공 시 True, 존재하지 않는 ID면 False
        """
        with self._lock:
            seq = self._id_to_seq(entry_id)
            if seq is None:
                logger.warning(
                    "[conv-store] delete 실패: 유효하지 않은 ID id=%s", entry_id
                )
                return False
            logger.debug(
                "[conv-store] db tx begin table=conversation_entries op=delete id=%s",
                entry_id,
            )
            cursor = self._conn.execute(
                "DELETE FROM conversation_entries WHERE seq = ?", (seq,)
            )
            self._conn.commit()
            deleted = cursor.rowcount > 0
            logger.debug(
                "[conv-store] db tx commit table=conversation_entries op=delete id=%s deleted=%s",
                entry_id, deleted,
            )
        if deleted:
            logger.info("[conv-store] delete 완료 id=%s", entry_id)
        else:
            logger.warning(
                "[conv-store] delete 실패: 대상 없음 id=%s", entry_id
            )
        return deleted

    def clear_all(self) -> int:
        """모든 대화 엔트리를 삭제한다.

        Returns:
            삭제된 엔트리 수
        """
        with self._lock:
            cursor = self._conn.execute(
                "SELECT COUNT(*) FROM conversation_entries"
            )
            count = cursor.fetchone()[0]
            logger.debug(
                "[conv-store] db tx begin table=conversation_entries op=clear_all"
            )
            self._conn.execute("DELETE FROM conversation_entries")
            self._conn.commit()
            logger.debug(
                "[conv-store] db tx commit table=conversation_entries op=clear_all rows=%d",
                count,
            )
        logger.info("[conv-store] clear_all 완료 deleted=%d", count)
        return count

    def close(self) -> None:
        """DB 연결을 종료한다."""
        with self._lock:
            self._conn.close()
        logger.info("[conv-store] close 완료 db=%s", self._db_path)

    # ------------------------------------------------------------------
    # 내부 헬퍼
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        """sqlite3.Row를 일반 dict로 변환한다."""
        return {
            "id": row["id"],
            "role": row["role"],
            "source": row["source"],
            "text": row["text"],
            "emotion": row["emotion"],
            "timestamp": row["timestamp"],
        }

    def _id_to_seq(self, entry_id: str) -> Optional[int]:
        """msg_N 형식의 ID에서 seq 값을 추출한다."""
        if not entry_id.startswith("msg_"):
            return None
        try:
            return int(entry_id[4:])
        except ValueError:
            return None
