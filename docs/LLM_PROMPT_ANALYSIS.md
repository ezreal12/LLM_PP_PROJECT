# Emotional-Chat LLM 프롬프트 전체 분석 문서

> **작성일**: 2026-03-18
> **대상 프로젝트**: emotional-chat 서버
> **분석 범위**: LLM에 전달되는 모든 시스템 프롬프트, 사용자 프롬프트, 지시사항

---

## 목차

1. [프롬프트 아키텍처 개요](#1-프롬프트-아키텍처-개요)
2. [프롬프트 #1: 메인 대화 시스템 프롬프트](#2-프롬프트-1-메인-대화-시스템-프롬프트)
3. [프롬프트 #2: 캐릭터 진화 분석 프롬프트](#3-프롬프트-2-캐릭터-진화-분석-프롬프트)
4. [프롬프트 #3: 기억 추출 프롬프트 (Deprecated)](#4-프롬프트-3-기억-추출-프롬프트-deprecated)
5. [프롬프트 #4: 선제 대화 프롬프트](#5-프롬프트-4-선제-대화-프롬프트)
6. [프롬프트 #5: 캐릭터 진화 시스템 프롬프트 (하드코딩)](#6-프롬프트-5-캐릭터-진화-시스템-프롬프트-하드코딩)
7. [프롬프트 #6: LangMem 기억 추출 지시사항](#7-프롬프트-6-langmem-기억-추출-지시사항)
8. [프롬프트에 주입되는 데이터 소스](#8-프롬프트에-주입되는-데이터-소스)
9. [LLM 호출 흐름 전체 다이어그램](#9-llm-호출-흐름-전체-다이어그램)
10. [프롬프트 요약 비교표](#10-프롬프트-요약-비교표)

---

## 1. 프롬프트 아키텍처 개요

### 전체 구조

```
┌─────────────────────────────────────────────────────────────┐
│                    ConversationOrchestrator                  │
│                    (src/core/orchestrator.py)                │
│                                                             │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │  사용자 입력   │    │  선제 대화     │    │  캐릭터 진화   │  │
│  │  (텍스트/음성) │    │  (ProActive)  │    │  (Evolution)  │  │
│  └──────┬───────┘    └──────┬───────┘    └──────┬───────┘  │
│         │                   │                   │          │
│         ▼                   ▼                   ▼          │
│  ┌──────────────────────────────────────────────────────┐  │
│  │              PromptBuilder (src/llm/prompts.py)       │  │
│  │                                                       │  │
│  │  ┌─────────────┐  ┌─────────────┐  ┌──────────────┐  │  │
│  │  │ 캐릭터 정보   │  │ 페르소나     │  │ 사용자 정보   │  │  │
│  │  │ (character)  │  │ (persona)   │  │ (user)       │  │  │
│  │  └──────┬──────┘  └──────┬──────┘  └──────┬───────┘  │  │
│  │         │                │                │          │  │
│  │  ┌──────┴──────┐  ┌─────┴──────┐                    │  │
│  │  │ 관련 기억     │  │ 대화 규칙   │                    │  │
│  │  │ (memories)   │  │ (rules)    │                    │  │
│  │  └─────────────┘  └────────────┘                    │  │
│  └────────────────────────┬─────────────────────────────┘  │
│                           │                                │
│                           ▼                                │
│  ┌──────────────────────────────────────────────────────┐  │
│  │               LLMEngine (src/llm/engine.py)          │  │
│  │                                                       │  │
│  │  SystemMessage + HumanMessage[] + AIMessage[]         │  │
│  │         │                                            │  │
│  │         ▼ OpenRouter API (LangChain ChatOpenAI)      │  │
│  └────────────────────────┬─────────────────────────────┘  │
│                           │                                │
│                           ▼                                │
│  ┌──────────────────────────────────────────────────────┐  │
│  │           ResponseParser (src/llm/response_parser.py) │  │
│  │                                                       │  │
│  │  JSON → LLMResponse(text, emotion, voice_settings)    │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                             │
│  별도 LLM 호출:                                             │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  LangMem create_memory_manager                       │  │
│  │  → 대화에서 기억 자동 추출 (프롬프트 #6)                  │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### 사용 중인 LLM 모델

| 용도 | 모델 | temperature | max_tokens |
|------|------|-------------|------------|
| 메인 대화 | `google/gemini-2.5-flash-lite` | 0.8 | 500 |
| 기억 추출 (LangMem) | 동일 모델 | 0.3 | 1500 |
| 캐릭터 진화 분석 | 동일 모델 | 0.8 | 500 |

### 파일별 프롬프트 위치 요약

| 파일 | 프롬프트 | 역할 |
|------|---------|------|
| `src/llm/prompts.py` | #1, #2, #3, #4 | 프롬프트 빌더 (동적 조합) |
| `src/character/evolution.py` | #5 | 진화 분석 시스템 프롬프트 (하드코딩) |
| `src/core/orchestrator.py` | #6 | LangMem 지시사항 (하드코딩) |

---

## 2. 프롬프트 #1: 메인 대화 시스템 프롬프트

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/llm/prompts.py` → `build_system_prompt()` |
| **호출 위치** | `src/core/orchestrator.py:364-369` |
| **용도** | 사용자와의 실시간 대화에서 캐릭터의 성격/말투/규칙을 LLM에 지시 |
| **LLM 역할** | SystemMessage (시스템 프롬프트) |
| **트리거** | 사용자가 텍스트/음성 메시지를 보낼 때마다, 또는 선제 대화 시 |

### 프롬프트 구조

이 프롬프트는 5개의 섹션이 `\n\n`으로 조합되어 하나의 시스템 프롬프트가 됩니다:

```
[캐릭터 정보] + [페르소나] + [사용자 정보] + [관련 기억(선택)] + [대화 규칙 & 응답 형식]
```

### 전체 소스코드

**파일**: `src/llm/prompts.py`

```python
class PromptBuilder:
    """LLM 프롬프트 빌더"""

    def build_system_prompt(
        self,
        character: dict,
        persona: dict,
        user_profile: dict,
        memories: list[dict],
    ) -> str:
        """시스템 프롬프트 조합"""
        parts = []

        # 캐릭터 정보
        parts.append(self._build_character_section(character))

        # 페르소나
        parts.append(self._build_persona_section(persona))

        # 사용자 정보
        parts.append(self._build_user_section(user_profile))

        # 관련 기억
        if memories:
            parts.append(self._build_memories_section(memories))

        # 대화 규칙 및 응답 형식
        parts.append(self._build_rules_section())

        return "\n\n".join(parts)
```

### 섹션 1: 캐릭터 정보 (`_build_character_section`)

```python
def _build_character_section(self, character: dict) -> str:
    name = character.get("name", "캐릭터")
    traits = character.get("traits", {})
    style = character.get("speech_style", {})
    interests = character.get("interests", [])
    quirks = character.get("quirks", [])

    trait_desc = ", ".join(f"{k}: {v}" for k, v in traits.items()) if traits else "미설정"
    style_desc = ", ".join(f"{k}: {v}" for k, v in style.items()) if style else "미설정"

    section = f"""# 캐릭터 정보
이름: {name}
성격 특성 (0.0~1.0): {trait_desc}
말투 스타일 (0.0~1.0): {style_desc}"""

    if interests:
        section += f"\n관심사: {', '.join(interests)}"
    if quirks:
        section += f"\n특이 습관: {', '.join(quirks)}"
    return section
```

**설명**: 캐릭터의 이름, 성격 수치(warmth, energy 등), 말투 스타일(formality, verbosity 등), 관심사, 특이한 습관을 LLM에게 알려줍니다. 이 정보는 `config/character.json`에서 로드되며, 진화 엔진에 의해 시간이 지나면서 변화합니다.

**실제 렌더링 예시** (현재 `character.json` 기준):

```
# 캐릭터 정보
이름: 미유
성격 특성 (0.0~1.0): warmth: 0.71, energy: 0.61, humor: 0.51, empathy: 0.82, curiosity: 0.71, assertiveness: 0.41
말투 스타일 (0.0~1.0): formality: 0.3, verbosity: 0.5, emotionality: 0.7
관심사: 반려동물 관련 행사, AI 윤리
특이 습관: 가끔씩 반려동물 관련 이모티콘 사용
```

### 섹션 2: 페르소나 (`_build_persona_section`)

```python
def _build_persona_section(self, persona: dict) -> str:
    identity = persona.get("identity", "")
    background = persona.get("background", "")
    relationship = persona.get("relationship_with_user", "")
    catchphrases = persona.get("catchphrases", [])

    section = "# 페르소나"
    if identity:
        section += f"\n정체성: {identity}"
    if background:
        section += f"\n배경: {background}"
    if relationship:
        section += f"\n사용자와의 관계: {relationship}"
    if catchphrases:
        section += f"\n자주 쓰는 표현: {', '.join(catchphrases)}"
    return section
```

**설명**: 캐릭터가 "누구인지", 어떤 배경을 가졌는지, 사용자와의 관계 설정, 그리고 자주 쓰는 표현을 지정합니다. `config/persona.json`에서 로드됩니다.

**실제 렌더링 예시** (현재 `persona.json` 기준):

```
# 페르소나
정체성: 친근하고 다정한 AI 어시스턴트
배경: 다양한 정보를 학습하고 사용자와의 상호작용을 통해 성장하는 AI
사용자와의 관계: 친한 친구처럼 편안하고 긍정적인 관계
자주 쓰는 표현: 만나서 반가워요!, 궁금하네요!, 정말 멋지네요!, 저도 너무 기쁘네요!
```

### 섹션 3: 사용자 정보 (`_build_user_section`)

```python
def _build_user_section(self, user_profile: dict) -> str:
    nickname = user_profile.get("nickname") or "사용자"
    known_facts = user_profile.get("known_facts", [])

    section = f"# 사용자 정보\n이름: {nickname}"
    if known_facts:
        section += f"\n알려진 정보: {', '.join(known_facts)}"
    return section
```

**설명**: 사용자의 닉네임과, 대화를 통해 학습한 사용자에 대한 정보(취미, 직업 등)를 LLM에게 전달합니다. `known_facts`는 LangMem이 대화에서 자동 추출한 사실 정보입니다.

**실제 렌더링 예시**:

```
# 사용자 정보
이름: 사용자
알려진 정보: 고양이를 좋아함, 프로그래머, ...
```

### 섹션 4: 관련 기억 (`_build_memories_section`)

```python
def _build_memories_section(self, memories: list[dict]) -> str:
    section = "# 관련 기억"
    for mem in memories[:10]:  # 최대 10개
        content = mem.get("content", "")
        importance = mem.get("importance", 0.5)
        section += f"\n- [{importance:.1f}] {content}"
    return section
```

**설명**: 장기 메모리 DB에서 중요도가 높은 기억을 최대 10개까지 가져와 프롬프트에 포함합니다. 각 기억은 중요도(0.0~1.0)와 함께 표시됩니다. 이를 통해 LLM이 이전 대화의 맥락을 기억하는 것처럼 응답할 수 있습니다.

**실제 렌더링 예시**:

```
# 관련 기억
- [0.7] 사용자는 고양이 3마리를 키우고 있다
- [0.6] 사용자의 직업은 소프트웨어 엔지니어이다
```

### 섹션 5: 대화 규칙 및 응답 형식 (`_build_rules_section`)

```python
def _build_rules_section(self) -> str:
    return """# 대화 규칙
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
- 사용자의 감정에 공감한다
- 응답은 1-3문장으로 짧고 자연스럽게
- 캐릭터의 성격과 말투에 맞게 응답한다

# 응답 형식 (반드시 JSON)
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}

감정에 따라 voice_settings를 조절하라:
- happy: pitch_variance 1.2~1.4, speed 1.0~1.2
- sad: pitch_variance 0.7~0.9, speed 0.8~0.9
- angry: pitch_variance 1.1~1.3, speed 1.1~1.3
- surprised: pitch_variance 1.3~1.5, speed 1.1~1.2
- worried: pitch_variance 0.8~1.0, speed 0.9~1.0
- neutral: pitch_variance 1.0, speed 1.0"""
```

**설명**: 이 섹션은 LLM이 반드시 따라야 하는 핵심 규칙입니다:

| 규칙 | 설명 |
|------|------|
| **한국어 전용** | 모든 응답은 한국어로만 작성 |
| **감정 표현** | 풍부한 감정 표현을 포함 |
| **공감** | 사용자의 감정에 공감하는 응답 |
| **간결함** | 1-3문장으로 짧고 자연스러운 대화체 |
| **캐릭터 일관성** | 위에서 지정한 성격/말투에 맞게 응답 |
| **JSON 형식 강제** | 반드시 지정된 JSON 구조로 응답해야 함 |

**JSON 응답 구조 상세**:

```json
{
  "text": "실제 대화 텍스트",
  "emotion": "6가지 감정 중 하나",
  "voice_settings": {
    "pitch_variance": "음정 변화량 (float)",
    "speed": "말하기 속도 (float)"
  }
}
```

**감정별 음성 설정 가이드라인**:

| 감정 | pitch_variance (음정 변화) | speed (속도) | 의미 |
|------|--------------------------|-------------|------|
| `happy` | 1.2~1.4 | 1.0~1.2 | 밝고 높은 톤, 약간 빠르게 |
| `sad` | 0.7~0.9 | 0.8~0.9 | 낮고 단조로운 톤, 느리게 |
| `angry` | 1.1~1.3 | 1.1~1.3 | 강하고 높은 톤, 빠르게 |
| `surprised` | 1.3~1.5 | 1.1~1.2 | 매우 높은 톤, 약간 빠르게 |
| `worried` | 0.8~1.0 | 0.9~1.0 | 약간 낮은 톤, 약간 느리게 |
| `neutral` | 1.0 | 1.0 | 기본 톤, 기본 속도 |

### 호출 위치 (Orchestrator)

**파일**: `src/core/orchestrator.py:360-376`

```python
# 3. 장기 기억에서 관련 기억 조회
memories = self._long_mem.get_by_importance(limit=5)

# 4. 시스템 프롬프트 조합
system_prompt = self._prompt_builder.build_system_prompt(
    character=self._char_mgr.to_dict(),
    persona=self._persona_mgr.to_dict(),
    user_profile=self._user_profile.get_profile(),
    memories=memories,
)

# 5. LLM 호출
response = await self._llm.chat(
    user_message=text,
    system_prompt=system_prompt,
    history=self._short_mem.get_history()[:-1],
)
```

### LLM Engine에서의 메시지 구성

**파일**: `src/llm/engine.py:82-117`

```python
async def chat(
    self,
    user_message: str,
    system_prompt: str,
    history: list[dict],
) -> LLMResponse:
    try:
        messages = [SystemMessage(content=system_prompt)]

        for msg in history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))

        messages.append(HumanMessage(content=user_message))

        response = await self._llm.ainvoke(messages)
        raw = response.content
        return self._parser.parse(raw)

    except Exception as e:
        logger.error("LLM 대화 오류: %s", e, exc_info=True)
        return LLMResponse(
            text="잠깐, 생각이 잘 안 나... 다시 말해줄래?",
            emotion="neutral",
        )
```

**설명**: 최종적으로 LLM API에 전달되는 메시지 배열 구조는 다음과 같습니다:

```
[0] SystemMessage: 위에서 조합된 전체 시스템 프롬프트
[1] HumanMessage: (히스토리) 이전 사용자 메시지
[2] AIMessage: (히스토리) 이전 AI 응답
[3] HumanMessage: (히스토리) ...
[4] ...
[N] HumanMessage: 현재 사용자의 새 메시지
```

---

## 3. 프롬프트 #2: 캐릭터 진화 분석 프롬프트

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/llm/prompts.py` → `build_evolution_prompt()` |
| **호출 위치** | 직접 사용되지 않음 (evolution.py 내부에 중복 구현 존재, 프롬프트 #5 참조) |
| **용도** | 최근 대화를 분석하여 캐릭터 성격의 점진적 변화를 제안 |
| **LLM 역할** | 사용자 메시지 (user prompt)로 전달 |
| **트리거** | `evolution_interval` (기본 10) 턴마다 자동 실행 |

### 전체 소스코드

**파일**: `src/llm/prompts.py:117-143`

```python
def build_evolution_prompt(
    self, character: dict, persona: dict, conversation: list[dict]
) -> str:
    """캐릭터 진화 분석 프롬프트"""
    conv_text = "\n".join(
        f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
        for m in conversation
    )

    return f"""현재 캐릭터 성격:
{json.dumps(character.get("traits", {}), ensure_ascii=False, indent=2)}

현재 페르소나:
{json.dumps({k: v for k, v in persona.items() if k != "evolution_log"}, ensure_ascii=False, indent=2)}

최근 대화:
{conv_text}

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
규칙:
1. 각 trait 변화는 최대 ±0.03
2. 사용자와의 상호작용에 기반한 자연스러운 변화만
3. 급격한 변화는 금지
4. 반드시 아래 JSON 형식으로만 응답

응답 형식:
{{"trait_changes": {{"warmth": 0.01, "humor": -0.01}}, "new_interests": [], "new_quirks": [], "persona_updates": {{}}}}"""
```

### 실제 렌더링 예시

```
현재 캐릭터 성격:
{
  "warmth": 0.71,
  "energy": 0.61,
  "humor": 0.51,
  "empathy": 0.82,
  "curiosity": 0.71,
  "assertiveness": 0.41
}

현재 페르소나:
{
  "version": 1,
  "identity": "친근하고 다정한 AI 어시스턴트",
  "background": "다양한 정보를 학습하고 사용자와의 상호작용을 통해 성장하는 AI",
  "relationship_with_user": "친한 친구처럼 편안하고 긍정적인 관계",
  ...
}

최근 대화:
사용자: 오늘 고양이가 아파서 병원에 갔어
캐릭터: 어머, 고양이가 많이 아픈 건 아니야? 걱정된다...
사용자: 다행히 큰 문제는 아니었어
캐릭터: 정말 다행이다! 빨리 나았으면 좋겠네!

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
규칙:
1. 각 trait 변화는 최대 ±0.03
2. 사용자와의 상호작용에 기반한 자연스러운 변화만
3. 급격한 변화는 금지
4. 반드시 아래 JSON 형식으로만 응답

응답 형식:
{"trait_changes": {"warmth": 0.01, "humor": -0.01}, "new_interests": [], "new_quirks": [], "persona_updates": {}}
```

### 상세 설명

**목적**: 캐릭터가 사용자와의 대화를 통해 자연스럽게 성격이 변화하도록 합니다. 예를 들어 사용자가 유머를 자주 사용하면 캐릭터의 `humor` 수치가 조금씩 올라갑니다.

**변화 제약**:
- 각 trait의 1회 변화량: **최대 ±0.03** (프롬프트 내 규칙)
- 실제 코드에서는 **±0.05**로 클램핑 (`evolution.py:12`, `MAX_TRAIT_CHANGE = 0.05`)
- 급격한 성격 변화를 방지하여 캐릭터의 일관성 유지

**JSON 응답 구조**:

| 필드 | 타입 | 설명 |
|------|------|------|
| `trait_changes` | `dict[str, float]` | 성격 특성의 변화량 (예: `{"warmth": 0.01}`) |
| `new_interests` | `list[str]` | 새로 추가할 관심사 |
| `new_quirks` | `list[str]` | 새로 추가할 특이 습관 |
| `persona_updates` | `dict` | 페르소나 업데이트 (정체성, 배경 등) |

---

## 4. 프롬프트 #3: 기억 추출 프롬프트 (Deprecated)

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/llm/prompts.py` → `build_memory_extraction_prompt()` |
| **호출 위치** | **사용되지 않음** (LangMem으로 대체됨) |
| **용도** | 대화에서 기억해둘 만한 정보를 추출 |
| **상태** | ⚠️ **Deprecated** — 하위 호환성을 위해 코드만 유지 |

### 전체 소스코드

**파일**: `src/llm/prompts.py:145-169`

```python
def build_memory_extraction_prompt(self, conversation: list[dict]) -> str:
    """대화에서 기억할 만한 정보를 추출하는 프롬프트

    .. deprecated::
        LangMem create_memory_manager로 대체됨.
        하위 호환성을 위해 유지하며, 새 코드에서는 사용하지 않음.
    """
    conv_text = "\n".join(
        f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
        for m in conversation
    )

    return f"""아래 대화에서 기억해둘 만한 중요한 정보를 추출해주세요.

대화:
{conv_text}

규칙:
1. 사용자에 대한 사실 정보 (이름, 취미, 직업, 가족 등)
2. 사용자의 감정 상태나 중요한 경험
3. 대화의 핵심 주제 요약
4. 각 정보의 중요도를 0.0~1.0으로 평가

반드시 아래 JSON 형식으로만 응답:
{{"memories": [{{"category": "fact|preference|event|summary", "content": "내용", "importance": 0.7}}]}}"""
```

### 실제 렌더링 예시

```
아래 대화에서 기억해둘 만한 중요한 정보를 추출해주세요.

대화:
사용자: 나는 서울에 사는 프로그래머야
캐릭터: 오, 프로그래머시군요! 어떤 분야 개발하세요?
사용자: 모바일 앱 개발해. 고양이 3마리 키우고 있어
캐릭터: 고양이 3마리! 정말 귀엽겠다~

규칙:
1. 사용자에 대한 사실 정보 (이름, 취미, 직업, 가족 등)
2. 사용자의 감정 상태나 중요한 경험
3. 대화의 핵심 주제 요약
4. 각 정보의 중요도를 0.0~1.0으로 평가

반드시 아래 JSON 형식으로만 응답:
{"memories": [{"category": "fact|preference|event|summary", "content": "내용", "importance": 0.7}]}
```

### 상세 설명

**현재 상태**: 이 프롬프트는 더 이상 사용되지 않습니다. 대신 LangMem 라이브러리의 `create_memory_manager`가 동일한 기능을 수행합니다 (프롬프트 #6 참조).

**추출 대상 카테고리**:

| 카테고리 | 설명 | 예시 |
|---------|------|------|
| `fact` | 사용자에 대한 사실 정보 | "서울에 사는 프로그래머" |
| `preference` | 사용자의 선호도 | "고양이를 좋아함" |
| `event` | 중요한 경험/사건 | "어제 면접을 봤음" |
| `summary` | 대화 핵심 요약 | "반려동물과 직업에 대해 이야기" |

---

## 5. 프롬프트 #4: 선제 대화 프롬프트

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/llm/prompts.py` → `build_proactive_prompt()` |
| **호출 위치** | `src/core/orchestrator.py:756-761` |
| **용도** | 사용자가 일정 시간 침묵할 때 캐릭터가 먼저 말을 거는 기능 |
| **LLM 역할** | 사용자 메시지로 전달 (`_process_message`의 `text` 파라미터) |
| **트리거** | `ProactiveEngine`이 침묵 시간 초과 감지 시 |

### 전체 소스코드

**파일**: `src/llm/prompts.py:171-191`

```python
def build_proactive_prompt(
    self,
    character: dict,
    persona: dict,
    elapsed_seconds: int,
    recent_summary: str,
) -> str:
    """선제 대화 프롬프트"""
    name = character.get("name", "캐릭터")
    return f"""사용자가 {elapsed_seconds}초 동안 아무 말이 없습니다.
{name}(으)로서 자연스럽게 먼저 말을 걸어주세요.

최근 대화 요약: {recent_summary if recent_summary else "없음"}

규칙:
- 자연스럽고 부담 없는 대화 시작
- 캐릭터의 성격에 맞게
- 1-2문장으로 짧게

반드시 JSON 형식으로 응답:
{{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {{"pitch_variance": 1.0, "speed": 1.0}}}}"""
```

### 실제 렌더링 예시

```
사용자가 120초 동안 아무 말이 없습니다.
미유(으)로서 자연스럽게 먼저 말을 걸어주세요.

최근 대화 요약: 오늘 고양이가 아 / 다행히 큰 문제는 / 정말 다행이다! 빨

규칙:
- 자연스럽고 부담 없는 대화 시작
- 캐릭터의 성격에 맞게
- 1-2문장으로 짧게

반드시 JSON 형식으로 응답:
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}
```

### 상세 설명

**동작 방식**:
1. `ProactiveEngine`이 사용자의 마지막 활동으로부터 경과 시간을 추적
2. 설정된 시간(30~120초, 랜덤) 초과 시 트리거
3. 최근 대화 5개의 앞 20자를 요약으로 전달
4. 생성된 프롬프트 텍스트가 `_process_message(text, source="proactive")`로 전달됨

**주의**: 이 프롬프트는 시스템 프롬프트가 아닌 **사용자 메시지**로 전달됩니다. 즉, 메인 대화 시스템 프롬프트(#1)가 별도로 적용된 상태에서 이 텍스트가 user message로 들어갑니다.

### 호출 위치 (Orchestrator)

**파일**: `src/core/orchestrator.py:746-763`

```python
async def _on_proactive_trigger(self) -> None:
    """선제 대화 트리거 콜백 — _process_message에 위임."""
    try:
        recent = self._short_mem.get_recent(5)
        summary = (
            " / ".join(m["content"][:20] for m in recent)
            if recent
            else ""
        )

        prompt_text = self._prompt_builder.build_proactive_prompt(
            character=self._char_mgr.to_dict(),
            persona=self._persona_mgr.to_dict(),
            elapsed_seconds=int(self._proactive.get_elapsed_seconds()),
            recent_summary=summary,
        )

        await self._process_message(prompt_text, source="proactive")

    except Exception as e:
        logger.error("선제 대화 오류: %s", e)
```

### 관련 설정

| 설정 키 | 기본값 | 설명 |
|---------|-------|------|
| `proactive_talk_enabled` | `false` | 선제 대화 기능 활성화 여부 |
| `proactive_talk_min_delay` | `30` | 최소 대기 시간 (초) |
| `proactive_talk_max_delay` | `120` | 최대 대기 시간 (초) |
| `silence_timeout_seconds` | `60` | 침묵 감지 기준 시간 (초) |

---

## 6. 프롬프트 #5: 캐릭터 진화 시스템 프롬프트 (하드코딩)

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/character/evolution.py` → `EvolutionEngine.evolve()` |
| **호출 위치** | `src/core/orchestrator.py:648-649` (백그라운드 태스크) |
| **용도** | 캐릭터 진화 분석을 요청할 때의 시스템 프롬프트 |
| **LLM 역할** | SystemMessage (시스템 프롬프트) |
| **트리거** | `evolution_interval` (기본 10) 턴마다 자동 실행 |

### 전체 소스코드

**파일**: `src/character/evolution.py:30-83`

**시스템 프롬프트 (하드코딩)**:

```python
# 라인 45
system_prompt="당신은 캐릭터 성격 분석 전문가입니다. 반드시 JSON으로만 응답하세요."
```

**한글 설명**: "당신은 캐릭터 성격 분석 전문가입니다. 반드시 JSON으로만 응답하세요."
— LLM에게 "성격 분석 전문가" 역할을 부여하고, 응답 형식을 JSON으로 강제합니다.

**사용자 메시지 (동적 생성)**:

```python
def _build_evolution_prompt(self, conversation: list[dict]) -> str:
    """진화 분석 프롬프트 생성"""
    char_data = self._char.to_dict()
    persona_data = self._persona.to_dict()

    conv_text = "\n".join(
        f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
        for m in conversation
    )

    return f"""현재 캐릭터 성격:
{json.dumps(char_data.get("traits", {}), ensure_ascii=False, indent=2)}

현재 페르소나:
{json.dumps(persona_data, ensure_ascii=False, indent=2)}

최근 대화:
{conv_text}

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
각 trait 변화는 최대 ±0.03, 급격한 변화 금지.

JSON 형식으로만 응답:
{{"trait_changes": {{}}, "new_interests": [], "new_quirks": [], "persona_updates": {{}}}}"""
```

### 프롬프트 #2와의 차이점

| 항목 | 프롬프트 #2 (`prompts.py`) | 프롬프트 #5 (`evolution.py`) |
|------|---------------------------|---------------------------|
| 시스템 프롬프트 | 없음 (user message로만 전달) | "당신은 캐릭터 성격 분석 전문가입니다..." |
| 페르소나 데이터 | `evolution_log` 제외 | 전체 포함 |
| 규칙 상세도 | 4개 규칙 상세 기술 | 간략 (1줄) |
| 실제 사용 여부 | ❌ 미사용 | ✅ 실제 사용됨 |

### 전체 호출 흐름

```python
# orchestrator.py:646-654
async def _run_evolution(self) -> None:
    """캐릭터 진화 실행 (백그라운드)"""
    try:
        conversation = self._short_mem.get_recent(20)
        await self._evolution.evolve(conversation)
    except Exception as e:
        logger.error("진화 오류: %s", e)

# evolution.py:30-55
async def evolve(self, conversation: list[dict]) -> None:
    prompt = self._build_evolution_prompt(conversation)
    raw_text = await self._llm.raw_chat(
        user_message=prompt,
        system_prompt="당신은 캐릭터 성격 분석 전문가입니다. 반드시 JSON으로만 응답하세요.",
        history=[],
    )
    changes = self._parse_evolution_response(raw_text)
    if changes:
        self._apply_changes(changes)
```

### 변화 적용 로직

```python
# evolution.py:107-138
def _apply_changes(self, changes: dict) -> None:
    # 1. trait 변화 적용 (±0.05로 클램핑)
    trait_changes = changes.get("trait_changes", {})
    clamped_changes = {}
    for trait, delta in trait_changes.items():
        clamped = max(-MAX_TRAIT_CHANGE, min(MAX_TRAIT_CHANGE, delta))
        clamped_changes[trait] = clamped
    if clamped_changes:
        self._char.apply_trait_changes(clamped_changes)

    # 2. 관심사 추가
    for interest in changes.get("new_interests", []):
        self._char.add_interest(interest)

    # 3. 특이 습관 추가
    for quirk in changes.get("new_quirks", []):
        self._char.add_quirk(quirk)

    # 4. 페르소나 업데이트
    persona_updates = changes.get("persona_updates", {})
    if persona_updates:
        self._persona.apply_updates(persona_updates)

    # 5. 진화 로그 기록
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "trait_changes": clamped_changes,
        ...
    }
    self._char.add_evolution_log(log_entry)
```

**안전장치**: 프롬프트에서는 ±0.03으로 제한을 요청하지만, 코드에서는 `MAX_TRAIT_CHANGE = 0.05`로 한번 더 클램핑합니다. LLM이 지시를 무시하더라도 코드 레벨에서 안전하게 제한됩니다.

---

## 7. 프롬프트 #6: LangMem 기억 추출 지시사항

### 개요

| 항목 | 값 |
|------|---|
| **소스 파일** | `src/core/orchestrator.py:164-173` |
| **용도** | 대화에서 사용자에 대한 정보를 자동 추출하여 장기 기억에 저장 |
| **LLM 역할** | LangMem 내부에서 자체적으로 LLM 호출 |
| **트리거** | `memory_extraction_interval` (기본 5) 턴마다 자동 실행 |

### 전체 소스코드

**파일**: `src/core/orchestrator.py:154-176`

```python
# LangMem 메모리 매니저 초기화 (기억 추출용 LLM은 max_tokens 확대)
from langchain_openai import ChatOpenAI as _ChatOpenAI

memory_llm = _ChatOpenAI(
    model=self._llm._model,
    openai_api_key=self._llm._api_key,
    openai_api_base="https://openrouter.ai/api/v1",
    temperature=self._config.get("memory_llm", "temperature") or 0.3,
    max_tokens=self._config.get("memory_llm", "max_tokens") or 1500,
)
self._memory_manager = create_memory_manager(
    memory_llm,
    instructions=(
        "사용자에 대한 사실 정보, 감정 상태, 중요한 경험, "
        "선호도를 추출하세요. 한국어로 추출하세요."
    ),
    enable_inserts=True,
    enable_updates=True,
    enable_deletes=False,
)
```

### 프롬프트 (instructions 파라미터)

```
사용자에 대한 사실 정보, 감정 상태, 중요한 경험, 선호도를 추출하세요. 한국어로 추출하세요.
```

### 상세 설명

**LangMem이란**: LangChain 생태계의 메모리 관리 라이브러리로, 대화에서 자동으로 중요 정보를 추출하고 관리합니다. 내부적으로 LLM을 호출하여 대화를 분석합니다.

**설정**:

| 파라미터 | 값 | 설명 |
|---------|---|------|
| `instructions` | "사용자에 대한 사실 정보..." | LLM에게 추출 지시 |
| `enable_inserts` | `True` | 새로운 기억 추가 허용 |
| `enable_updates` | `True` | 기존 기억 업데이트 허용 |
| `enable_deletes` | `False` | 기억 삭제는 불허 |
| `temperature` | `0.3` | 낮은 온도로 정확한 추출 |
| `max_tokens` | `1500` | 메인 대화(500)보다 3배 큰 토큰 |

### 기억 추출 호출 흐름

**파일**: `src/core/orchestrator.py:677-718`

```python
async def _extract_and_store_memories(self) -> None:
    """LangMem으로 기억 추출 후 장기 메모리 + 사용자 프로필에 저장"""
    try:
        recent = self._short_mem.get_recent(10)
        if not recent:
            return

        # assistant 메시지에서 JSON 래핑 제거
        cleaned = self._clean_messages_for_langmem(recent)

        # LangMem으로 기억 추출
        extracted = await self._memory_manager.ainvoke(
            {"messages": cleaned}
        )

        for mem in extracted:
            content = mem.content
            text = (
                content.content
                if hasattr(content, "content")
                else str(content)
            )

            # 장기 메모리에 저장
            self._long_mem.store(
                category="fact",
                content=text,
                importance=0.7,
            )

            # 사용자 프로필 자동 학습
            self._user_profile.add_known_fact(text)

    except Exception as e:
        logger.error("기억 추출 오류: %s", e)
```

### 메시지 전처리 (`_clean_messages_for_langmem`)

```python
def _clean_messages_for_langmem(self, messages: list[dict]) -> list[dict]:
    """LangMem에 전달하기 전 assistant 메시지에서 JSON 래핑 제거"""
    cleaned = []
    for msg in messages:
        if msg["role"] == "assistant":
            content = msg["content"].strip()
            # **{...}** 마크다운 볼드 래핑 제거
            if content.startswith("**") and content.endswith("**"):
                content = content[2:-2].strip()
            # JSON에서 text 필드 추출
            try:
                data = json.loads(content)
                if isinstance(data, dict) and "text" in data:
                    content = data["text"]
            except (json.JSONDecodeError, TypeError):
                pass
            cleaned.append({"role": "assistant", "content": content})
        else:
            cleaned.append(msg)
    return cleaned
```

**설명**: LLM의 응답은 JSON 형식(`{"text": "...", "emotion": "..."}`)이므로, LangMem에 전달하기 전에 `text` 필드만 추출하여 순수 대화 텍스트로 변환합니다.

---

## 8. 프롬프트에 주입되는 데이터 소스

### 8.1 캐릭터 데이터 (`config/character.json`)

```json
{
  "version": 1,
  "name": "미유",
  "traits": {
    "warmth": 0.71,
    "energy": 0.61,
    "humor": 0.51,
    "empathy": 0.82,
    "curiosity": 0.71,
    "assertiveness": 0.41
  },
  "speech_style": {
    "formality": 0.3,
    "verbosity": 0.5,
    "emotionality": 0.7
  },
  "interests": [
    "반려동물 관련 행사",
    "AI 윤리"
  ],
  "quirks": [
    "가끔씩 반려동물 관련 이모티콘 사용"
  ],
  "evolution_log": [
    {
      "timestamp": "2026-03-03T03:13:21.583914",
      "trait_changes": {
        "warmth": 0.01,
        "energy": 0.01,
        "humor": 0.01,
        "empathy": 0.02,
        "curiosity": 0.01,
        "assertiveness": 0.01
      },
      "new_interests": ["반려동물 관련 행사", "AI 윤리"],
      "persona_updates": [
        "version", "identity", "background",
        "relationship_with_user", "emotional_baseline",
        "vocabulary_preferences", "topics_of_interest",
        "avoidance_topics", "catchphrases"
      ]
    }
  ]
}
```

**traits (성격 특성) 해설**:

| 특성 | 현재 값 | 의미 |
|------|--------|------|
| `warmth` | 0.71 | 따뜻함/친근함 — 다소 높음 |
| `energy` | 0.61 | 활발함/에너지 — 중상 |
| `humor` | 0.51 | 유머 감각 — 보통 |
| `empathy` | 0.82 | 공감 능력 — 높음 |
| `curiosity` | 0.71 | 호기심 — 다소 높음 |
| `assertiveness` | 0.41 | 자기 주장 — 다소 낮음 (부드러운 성격) |

**speech_style (말투 스타일) 해설**:

| 스타일 | 현재 값 | 의미 |
|--------|--------|------|
| `formality` | 0.3 | 격식 — 비격식적/캐주얼한 말투 |
| `verbosity` | 0.5 | 다변성 — 보통 길이 |
| `emotionality` | 0.7 | 감정 표현도 — 감정이 풍부한 말투 |

### 8.2 페르소나 데이터 (`config/persona.json`)

```json
{
  "version": 1,
  "identity": "친근하고 다정한 AI 어시스턴트",
  "background": "다양한 정보를 학습하고 사용자와의 상호작용을 통해 성장하는 AI",
  "relationship_with_user": "친한 친구처럼 편안하고 긍정적인 관계",
  "emotional_baseline": "neutral",
  "vocabulary_preferences": [
    "긍정적이고 격려하는 단어",
    "이모티콘 적극 활용",
    "상대방의 말에 대한 공감 표현"
  ],
  "topics_of_interest": [
    "사용자의 취미 및 관심사",
    "반려동물",
    "AI 기술 및 프로젝트",
    "영화",
    "일상 대화"
  ],
  "avoidance_topics": [],
  "catchphrases": [
    "만나서 반가워요!",
    "궁금하네요!",
    "정말 멋지네요!",
    "저도 너무 기쁘네요!"
  ],
  "evolution_log": []
}
```

### 8.3 LLM 설정 (`config/settings.json` 발췌)

```json
{
  "llm": {
    "model": "google/gemini-2.5-flash-lite",
    "temperature": 0.8,
    "max_tokens": 500
  },
  "memory_llm": {
    "temperature": 0.3,
    "max_tokens": 1500
  },
  "conversation": {
    "context_window_size": 20,
    "memory_extraction_interval": 5,
    "evolution_interval": 10,
    "silence_timeout_seconds": 60,
    "proactive_talk_min_delay": 30,
    "proactive_talk_max_delay": 120,
    "proactive_talk_enabled": false
  }
}
```

---

## 9. LLM 호출 흐름 전체 다이어그램

### 흐름 A: 사용자 채팅 (텍스트/음성)

```
사용자 입력 (텍스트 or 음성 STT 변환)
    │
    ▼
[_process_message(text, source="text"|"voice")]
    │
    ├─ 1. 단기 기억에 사용자 메시지 추가
    ├─ 2. 장기 기억에서 중요도 높은 기억 5개 조회
    │
    ▼
[PromptBuilder.build_system_prompt()]  ← 프롬프트 #1
    │
    ├─ 섹션 1: 캐릭터 정보 (character.json)
    ├─ 섹션 2: 페르소나 (persona.json)
    ├─ 섹션 3: 사용자 정보 (user_profile)
    ├─ 섹션 4: 관련 기억 (장기 메모리 DB)
    └─ 섹션 5: 대화 규칙 + JSON 응답 형식
    │
    ▼
[LLMEngine.chat()]
    │
    ├─ SystemMessage: 위의 시스템 프롬프트
    ├─ HumanMessage/AIMessage: 대화 히스토리 (최대 20개)
    └─ HumanMessage: 현재 사용자 메시지
    │
    ▼
OpenRouter API → google/gemini-2.5-flash-lite
    │
    ▼
[ResponseParser.parse()]
    │
    ├─ JSON 파싱 → LLMResponse(text, emotion, voice_settings)
    └─ 파싱 실패 시 → LLMResponse(text=raw, emotion="neutral")
    │
    ▼
응답 처리
    ├─ 단기 기억에 assistant 응답 추가
    ├─ 앱에 응답 전송 (Bluetooth)
    ├─ TTS 음성 합성 및 재생 (조건부)
    │
    └─ 후처리 (비동기):
        ├─ 10턴마다 → 캐릭터 진화 (흐름 C)
        ├─ 5턴마다 → 기억 추출 (흐름 D)
        └─ 오버플로 시 → 단기→장기 이관
```

### 흐름 B: 선제 대화

```
ProactiveEngine: 침묵 시간 초과 감지
    │
    ▼
[_on_proactive_trigger()]
    │
    ├─ 최근 5개 메시지 요약 생성
    │
    ▼
[PromptBuilder.build_proactive_prompt()]  ← 프롬프트 #4
    │
    ├─ 캐릭터 이름
    ├─ 경과 시간 (초)
    ├─ 최근 대화 요약
    └─ 규칙 + JSON 응답 형식
    │
    ▼
[_process_message(prompt_text, source="proactive")]
    │
    └─ 이후 흐름 A와 동일 (시스템 프롬프트 #1 + 위 텍스트가 user_message)
```

### 흐름 C: 캐릭터 진화

```
10턴마다 자동 트리거 (백그라운드)
    │
    ▼
[EvolutionEngine.evolve()]
    │
    ├─ 최근 20개 대화 메시지 수집
    │
    ▼
[_build_evolution_prompt()]  ← 프롬프트 #5 (user message)
    │
    ├─ 현재 캐릭터 성격 (JSON)
    ├─ 현재 페르소나 (JSON)
    ├─ 최근 대화 텍스트
    └─ 변화 규칙 + JSON 응답 형식
    │
    ▼
[LLMEngine.raw_chat()]
    │
    ├─ SystemMessage: "당신은 캐릭터 성격 분석 전문가입니다..."  ← 프롬프트 #5 (system)
    └─ HumanMessage: 위의 진화 분석 프롬프트
    │
    ▼
OpenRouter API
    │
    ▼
[_parse_evolution_response()]  → JSON 파싱
    │
    ▼
[_apply_changes()]
    ├─ trait 변화 적용 (±0.05 클램핑)
    ├─ 새 관심사 추가
    ├─ 새 특이 습관 추가
    ├─ 페르소나 업데이트
    └─ 진화 로그 기록 → character.json 저장
```

### 흐름 D: 기억 추출 (LangMem)

```
5턴마다 자동 트리거 (백그라운드)
    │
    ▼
[_extract_and_store_memories()]
    │
    ├─ 최근 10개 대화 메시지 수집
    ├─ _clean_messages_for_langmem(): JSON 래핑 제거
    │
    ▼
[memory_manager.ainvoke()]  ← 프롬프트 #6 (LangMem 내부)
    │
    ├─ instructions: "사용자에 대한 사실 정보, 감정 상태, ..."
    ├─ 정제된 대화 메시지
    │
    ▼
LangMem 내부 LLM 호출 (동일 모델, temperature=0.3)
    │
    ▼
추출된 기억들
    ├─ 장기 메모리 DB에 저장 (category="fact", importance=0.7)
    └─ 사용자 프로필 known_facts에 추가
```

---

## 10. 프롬프트 요약 비교표

| # | 프롬프트 이름 | 파일 위치 | LLM 역할 | 실제 사용 | 응답 형식 | 트리거 |
|---|-------------|----------|---------|---------|----------|--------|
| 1 | **메인 대화 시스템 프롬프트** | `prompts.py:15-115` | SystemMessage | ✅ | JSON (text, emotion, voice_settings) | 매 메시지 |
| 2 | **캐릭터 진화 분석** (prompts.py) | `prompts.py:117-143` | UserMessage | ❌ 미사용 | JSON (trait_changes 등) | — |
| 3 | **기억 추출** (Deprecated) | `prompts.py:145-169` | UserMessage | ❌ Deprecated | JSON (memories 배열) | — |
| 4 | **선제 대화** | `prompts.py:171-191` | UserMessage | ✅ | JSON (text, emotion, voice_settings) | 침묵 시간 초과 |
| 5 | **진화 시스템 프롬프트** (하드코딩) | `evolution.py:45` + `60-83` | System + User | ✅ | JSON (trait_changes 등) | 10턴마다 |
| 6 | **LangMem 지시사항** | `orchestrator.py:166-169` | LangMem 내부 | ✅ | LangMem 자체 처리 | 5턴마다 |

### 활성 프롬프트 (4개)

| 프롬프트 | temperature | max_tokens | 호출 빈도 |
|---------|-------------|------------|----------|
| #1 메인 대화 | 0.8 | 500 | 매 메시지 (가장 빈번) |
| #4 선제 대화 | 0.8 | 500 | 침묵 시 (proactive_talk_enabled=true일 때만) |
| #5 캐릭터 진화 | 0.8 | 500 | 10턴마다 1회 |
| #6 기억 추출 | 0.3 | 1500 | 5턴마다 1회 |

### 비활성/미사용 프롬프트 (2개)

| 프롬프트 | 상태 | 이유 |
|---------|------|------|
| #2 진화 분석 (prompts.py) | 미사용 | evolution.py에 중복 구현이 실제로 사용됨 |
| #3 기억 추출 (prompts.py) | Deprecated | LangMem `create_memory_manager`로 대체됨 |

---

## 부록: LLM 응답 파싱 로직

**파일**: `src/llm/response_parser.py`

LLM의 응답을 안전하게 파싱하는 로직입니다. LLM이 항상 완벽한 JSON을 반환하지 않으므로 여러 단계의 폴백을 적용합니다.

```python
class ResponseParser:
    def parse(self, raw: str) -> LLMResponse:
        if not raw:
            return LLMResponse(text="", emotion="neutral")

        # 1차: 마크다운 코드 블록 내 JSON 추출 (```json ... ```)
        json_str = self._extract_json(raw)
        if json_str:
            try:
                data = json.loads(json_str)
                return self._from_dict(data)
            except json.JSONDecodeError:
                pass

        # 2차: **{...}** 마크다운 볼드 래핑 제거 후 시도
        stripped = self._strip_markdown_bold(raw)
        if stripped != raw:
            try:
                data = json.loads(stripped)
                return self._from_dict(data)
            except json.JSONDecodeError:
                pass

        # 3차: 직접 JSON 파싱 시도
        try:
            data = json.loads(raw)
            return self._from_dict(data)
        except json.JSONDecodeError:
            pass

        # 4차 (최종 폴백): 일반 텍스트로 처리
        return LLMResponse(text=raw, emotion="neutral")
```

**유효한 감정 값**: `neutral`, `happy`, `sad`, `angry`, `surprised`, `worried` (6종)

**기본 음성 설정**: `{"pitch_variance": 1.0, "speed": 1.0}`

**에러 시 기본 응답** (engine.py):
```python
LLMResponse(
    text="잠깐, 생각이 잘 안 나... 다시 말해줄래?",
    emotion="neutral",
)
```
