# EmotionalChat 기억 검색 + 감정 시스템 설계서

> **작성일**: 2026-03-18
> **범위**: 기억 검색 시스템 전면 교체, 감정 추적, 프롬프트 개선, 코드 정리

---

## 1. 배경 및 문제 정의

`critical-review-emotional-chat-memory-system.md`에서 식별된 핵심 문제:

| 심각도 | 문제 | 영향 |
|--------|------|------|
| CRITICAL | 기억 검색이 없음 (importance 순 상위 5개 무조건 반환) | 대화 주제와 무관한 기억만 프롬프트에 포함 |
| CRITICAL | 모든 기억이 category=fact, importance=0.7로 저장 | 정렬 기준 무의미 |
| HIGH | 사용자 감정 추적 없음 | "감성형" 취지 미충족 |
| HIGH | 페르소나 필드 4개 사장 | 캐릭터 설정이 LLM에 전달 안 됨 |
| HIGH | 선제 대화 프롬프트가 히스토리 오염 | 이후 대화 맥락 꼬임 |
| MEDIUM | user_profile known_facts 무한 증가 | 프롬프트 비대화 |

## 2. 설계 결정 요약

| 항목 | 결정 |
|------|------|
| 기억 검색 기술 | FTS5 + sqlite-vec 하이브리드 (RRF 합산) |
| 임베딩 모델 | openai/text-embedding-3-large (3072차원, OpenRouter) |
| 감정 추적 | LLM 응답 JSON에 user_emotion 필드 추가 |
| 기억 추출 | LangMem 제거 → 커스텀 LLM 호출 (category + importance 차등) |
| 프로필/기억 분리 | user_profile=핵심 프로필(최대 20), memory.db=에피소드 기억 |
| 선제 대화 | 전용 처리 경로 분리 (히스토리 미오염) |

## 3. 아키텍처

### 3-1. 변경 전후 비교

```
[변경 전]
사용자 입력 → get_by_importance(5) → 무조건 상위 5개
           → LangMem → 전부 fact/0.7로 저장
           → 감정: AI emotion만

[변경 후]
사용자 입력 → MemorySearchEngine.search(text)
              ├─ FTS5 키워드 검색 (공백 분리 OR)
              ├─ sqlite-vec 벡터 KNN 검색 (임베딩 유사도)
              └─ RRF 합산 → 관련성 상위 5개
           → MemoryExtractor → category + importance 차등 저장
           → 감정: AI emotion + user_emotion + 감정 흐름 추적
```

### 3-2. 신규/변경 파일

| 파일 | 상태 | 줄 수 | 역할 |
|------|------|-------|------|
| `src/memory/embedding.py` | 신규 | 208 | OpenRouter Embedding API 클라이언트 |
| `src/memory/memory_search.py` | 신규 | 356 | FTS5 + sqlite-vec 하이브리드 검색 |
| `src/memory/memory_extractor.py` | 신규 | 523 | LangMem 대체 (추출+분류+중복검사) |
| `src/core/proactive_handlers.py` | 신규 | 139 | 선제 대화 전용 처리 경로 |
| `src/memory/long_term.py` | 수정 | 279 | DB 스키마 확장 (embedding, vec, fts) |
| `src/memory/user_profile.py` | 수정 | 143 | 핵심 프로필로 축소 (v2) |
| `src/llm/prompts.py` | 수정 | 272 | 감정/페르소나/성격 행동지침 |
| `src/llm/response_parser.py` | 수정 | 118 | user_emotion 필드 |
| `src/core/orchestrator.py` | 수정 | 593 | 전체 통합 (LangMem 제거) |
| `config/settings.json` | 수정 | — | embedding 섹션 추가 |
| `requirements.txt` | 수정 | — | sqlite-vec 추가, langmem 제거 |

## 4. 기억 검색 시스템 (MemorySearchEngine)

### 흐름
```
사용자: "오늘 초코 산책시켰어"
         │
         ├─→ FTS5: "초코 OR 산책" MATCH 검색
         │    결과: rank 1: "초코라는 강아지를 키운다"
         │          rank 2: "매일 저녁 산책한다"
         │
         ├─→ sqlite-vec: 임베딩(사용자 메시지) → KNN 검색
         │    결과: rank 1: "초코라는 강아지를 키운다" (거리 0.12)
         │          rank 2: "반려동물을 매우 좋아한다" (거리 0.28)
         │          rank 3: "매일 저녁 산책한다" (거리 0.31)
         │
         └─→ RRF 합산: score = 1/(60+rank_fts) + 1/(60+rank_vec)
              최종: 1위 "초코라는 강아지를 키운다" (합산 0.033)
                    2위 "매일 저녁 산책한다" (합산 0.032)
                    3위 "반려동물을 매우 좋아한다" (합산 0.016)
```

### 폴백 전략
1. FTS5 + 벡터 → RRF 합산
2. 벡터 실패 → FTS5만
3. FTS5 0건 → 벡터만
4. 둘 다 실패 → importance 순 폴백

## 5. 기억 추출 시스템 (MemoryExtractor)

### LangMem vs 커스텀 비교

| 항목 | LangMem (제거됨) | MemoryExtractor (신규) |
|------|-----------------|----------------------|
| 카테고리 | 전부 "fact" | fact/preference/event/summary |
| 중요도 | 전부 0.7 | 0.3~1.0 LLM 판단 |
| 중복 검사 | 없음 (항상 INSERT) | 임베딩 유사도 0.9 → UPDATE |
| 임베딩 | 없음 | 저장 시 함께 생성 |
| 의존성 | langmem 라이브러리 | 없음 (직접 LLM 호출) |

### 추출 프롬프트 카테고리별 중요도 가이드
```
0.9~1.0: 사용자 정체성 (이름, 직업, 가족)
0.7~0.8: 중요한 사실/선호도
0.5~0.6: 일시적 사건/일반 대화
0.3~0.4: 가벼운 대화 요약
```

## 6. 감정 추적 시스템

### 데이터 흐름
```
사용자: "오늘 정말 힘들었어..."
         │
         ▼
LLM 응답: {"text": "힘들었구나...",
           "emotion": "sad",
           "user_emotion": "worried",    ← 신규
           "voice_settings": {...}}
         │
         ▼
emotion_history deque(maxlen=5)에 "worried" 추가
         │
         ▼
다음 턴 시스템 프롬프트:
  "# 사용자 감정 흐름
   최근 감정 변화: neutral → happy → worried
   사용자의 감정 변화를 고려하여 적절하게 반응하라."
```

## 7. 프롬프트 개선 사항

### 성격 수치 → 행동 지침 변환
```
변경 전: "성격 특성 (0.0~1.0): warmth: 0.71, empathy: 0.82"
변경 후: "- warmth(0.7): 친근하고 따뜻한 태도로 대한다
          - empathy(0.8): 사용자의 감정을 깊이 공감하고, 감정을 먼저 인정한 뒤 반응한다"
```

### 페르소나 누락 필드 복원
- emotional_baseline, vocabulary_preferences, topics_of_interest, avoidance_topics

### JSON 응답 형식 확장
- user_emotion 필드 추가

## 8. 선제 대화 경로 분리

### 변경 전 (히스토리 오염)
```
_on_proactive_trigger()
  → build_proactive_prompt() → "사용자가 120초 동안 아무 말이 없습니다..."
  → _process_message(prompt_text, source="proactive")
  → short_mem.add_user_message(prompt_text)  ← 오염!
```

### 변경 후 (깨끗한 히스토리)
```
_on_proactive_trigger()
  → _process_proactive_message()  (전용 메서드)
  → system_prompt에 선제 대화 컨텍스트 주입
  → LLM 호출 (user_message="(먼저 말 걸기)")
  → short_mem.add_assistant_message(response.text)  ← AI 응답만 저장
```

## 9. user_profile v2

### 변경 사항
```
v1: known_facts: ["개발자", "강아지 키움", "파스타 좋아함", ...]  (무한 증가)
v2: identity_facts: ["개발자", "강아지 키움"]                     (최대 10개)
    preference_facts: ["파스타 좋아함"]                           (최대 10개)
```

- 기존 v1 프로필은 자동 마이그레이션
- `get_profile()`은 하위 호환성 유지 (known_facts = identity + preference 합침)

## 10. settings.json 추가 설정

```json
"embedding": {
  "model": "openai/text-embedding-3-large",
  "dimensions": 3072,
  "batch_size": 20
}
```

Android 앱에서 `embedding` 섹션의 model, dimensions를 수정 가능하도록 설계됨.
기존 bluetooth settings 전송 프로토콜과 동일한 방식으로 관리.

## 11. 제거된 의존성

- `langmem>=0.0.30` (requirements.txt에서 제거)
- orchestrator.py에서 langmem, langchain_openai (memory용) import 제거
