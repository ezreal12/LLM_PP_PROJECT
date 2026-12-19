# LLM 응답 짧음 문제 - 소스코드 구조 분석

## 조사 일시
2026-03-21

## 조사 대상 파일
| 파일 | 역할 |
|------|------|
| `src/core/orchestrator.py` | 전체 대화 흐름 오케스트레이션 |
| `src/llm/engine.py` | LLM API 호출 (OpenRouter via LangChain) |
| `src/llm/prompts.py` | 시스템 프롬프트 빌드 |
| `src/llm/response_parser.py` | LLM JSON 응답 파싱 |
| `src/core/config.py` | 설정 관리 (DEFAULT_SETTINGS 포함) |
| `config/settings.json` | 실제 런타임 설정 |
| `config/character.json` | 캐릭터 성격/말투 설정 |
| `config/persona.json` | 페르소나 설정 |
| `src/speech/tts_gemini.py` | TTS 음성 합성 |
| `src/memory/short_term.py` | 단기 기억 (대화 히스토리) |
| `src/core/proactive_handlers.py` | 선제 대화 처리 |
| `src/character/evolution.py` | 캐릭터 진화 엔진 |

---

## 1. 오케스트레이터 (orchestrator.py) - LLM 호출 흐름

### 호출 흐름 요약
```
_on_chat(text) -> _process_message(text, "text")
  1. ConversationStore에 user 저장
  2. 단기 기억에 user 메시지 추가
  3. 장기 기억에서 관련 기억 검색 (limit=5)
  4. 시스템 프롬프트 빌드
  5. LLM 호출 (engine.chat())
  6. 응답 파싱 (LLMResponse)
  7. ConversationStore에 assistant 저장
  8. BT 전송 + TTS
```

### 발견 사항
- **라인 351-355**: LLM 호출 시 `history=self._short_mem.get_history()[:-1]`로 마지막 메시지(방금 추가한 user 메시지)를 제외하고 전달. 이는 정상적 설계 (user_message 파라미터로 별도 전달하므로).
- **응답 truncate 없음**: `response.text`는 파싱 후 그대로 사용. 자르거나 제한하는 코드 없음.
- **TTS 관련 길이 제한 없음**: TTS `synthesize()`에 전달할 때 `response.text` 전체를 그대로 전달 (라인 407-408). `split_text()` 메서드가 존재하지만 호출되지 않음.

---

## 2. LLM 클라이언트 (engine.py) - API 파라미터 설정

### 핵심 발견: max_tokens = 500 (근본 원인 #1)

**파일**: `src/llm/engine.py`
**라인 37**: `self._max_tokens = llm_config.get("max_tokens", 500)`
**라인 43-51**: `ChatOpenAI` 생성 시 `max_tokens=self._max_tokens` 전달

**실제 런타임 값**: `config/settings.json` 라인 15에서 `"max_tokens": 500` 설정

#### 문제 분석
- `max_tokens=500`은 LLM이 생성할 수 있는 **최대 토큰 수**를 제한한다.
- 그러나 LLM 응답은 JSON 형식(`{"text": "...", "emotion": "...", "user_emotion": "...", "voice_settings": {...}}`)이므로, JSON 구조 자체가 상당한 토큰을 소비한다.
- JSON 오버헤드 예상: `{"text": "`, `", "emotion": "happy", "user_emotion": "neutral", "voice_settings": {"pitch_variance": 1.2, "speed": 1.1}}` = 약 50-80 토큰
- **실질적으로 텍스트에 사용 가능한 토큰**: 약 420-450 토큰
- 한국어는 토큰 효율이 영어보다 낮으므로 (1 한국어 글자 = 약 1-3 토큰), 실제 생성 가능한 한국어 텍스트는 약 150-300자 정도로 제한됨.
- **이 값 자체가 짧은 응답의 직접적 원인은 아닐 수 있으나, 긴 응답을 원할 때 물리적 한계가 됨.**

### temperature = 0.8
적절한 수준. 응답 길이에 직접적 영향은 미미함.

### 모델
`google/gemini-2.5-flash-lite` - 경량 모델로, 기본적으로 간결한 응답을 생성하는 경향이 있을 수 있음. (근본 원인 #4 후보)

---

## 3. 프롬프트 템플릿 (prompts.py) - 응답 길이 제한 지시문

### 핵심 발견: "1-3문장으로 짧고 자연스럽게" (근본 원인 #2 - 가장 심각)

**파일**: `src/llm/prompts.py`
**라인 229-250**: `_build_rules_section()` 메서드

```python
def _build_rules_section(self) -> str:
    return """# 대화 규칙
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
- 사용자의 감정에 공감한다
- 응답은 1-3문장으로 짧고 자연스럽게        <<<< 핵심 문제
- 캐릭터의 성격과 말투에 맞게 응답한다
...
```

#### 문제 분석
- **"응답은 1-3문장으로 짧고 자연스럽게"** 지시문이 LLM에게 명시적으로 짧은 응답을 요구하고 있다.
- 이 지시문은 **모든 일반 대화**의 시스템 프롬프트에 포함된다.
- LLM은 이 지시를 충실하게 따라 1-3문장(보통 1-2문장)으로 응답을 생성한다.
- **이것이 가장 직접적이고 심각한 근본 원인이다.**

### 선제 대화에서도 동일한 패턴

**파일**: `src/llm/prompts.py`
**라인 269**: `- 1-2문장으로 짧게` (build_proactive_prompt)

**파일**: `src/core/proactive_handlers.py`
**라인 65**: `자연스럽고 부담 없이 먼저 말을 걸어주세요. 1-2문장으로 짧게.`

- 선제 대화도 명시적으로 "1-2문장으로 짧게" 지시하고 있다.

### verbosity 설정이 프롬프트에 반영되지 않음 (근본 원인 #3)

**파일**: `src/llm/prompts.py`
**라인 129-145**: `_build_character_section()` 메서드

```python
style = character.get("speech_style", {})
# ...
style_desc = (
    ", ".join(f"{k}: {v}" for k, v in style.items()) if style else "미설정"
)
section += f"\n말투 스타일 (0.0~1.0): {style_desc}"
```

- `speech_style`에는 `verbosity: 0.5` 값이 있지만, 이것은 단순히 `"verbosity: 0.5"`라는 텍스트로 프롬프트에 포함될 뿐이다.
- **verbosity 값에 따른 구체적 행동 지침이 없다.** `_TRAIT_DESCRIPTIONS`에는 `warmth`, `energy`, `humor`, `empathy`, `curiosity`, `assertiveness`만 정의되어 있고, `verbosity`에 대한 설명 맵이 없다.
- 설령 verbosity를 1.0으로 올려도, "1-3문장으로 짧고 자연스럽게" 규칙이 이를 무시하게 만든다.
- `_TRAIT_DESCRIPTIONS` 맵에 verbosity가 포함되지 않은 것은 설계 누락이다.

---

## 4. 응답 후처리 (response_parser.py)

### 발견 사항: 응답 자르기/truncate 없음

**파일**: `src/llm/response_parser.py`

- `parse()` 메서드는 JSON 파싱만 수행한다.
- `text` 필드를 그대로 `LLMResponse.text`에 저장한다.
- 길이 제한, 자르기, 요약 등의 후처리가 전혀 없다.
- **이 모듈은 응답 짧음 문제의 원인이 아니다.**

---

## 5. 스트리밍 관련

### 발견 사항: 스트리밍 미사용

- `engine.py`의 `chat()` 메서드는 `self._llm.ainvoke(messages)`를 사용한다 (라인 114).
- `ainvoke`는 비스트리밍 호출이다. 전체 응답을 한 번에 수신한다.
- `astream`, `stream` 등 스트리밍 관련 코드가 없다.
- **스트리밍 조기 종료로 인한 문제는 해당 없음.**

---

## 6. TTS 관련 길이 제한

### 발견 사항: TTS에서 응답 길이를 제한하지 않음

**파일**: `src/speech/tts_gemini.py`

- `synthesize()` 메서드는 전달받은 `text` 전체를 TTS API에 전달한다 (라인 69-101).
- `split_text()` 메서드가 존재하지만 (라인 129-156), **orchestrator에서 호출되지 않는다.**
- TTS를 위해 응답 길이를 사전에 제한하는 코드가 없다.
- **TTS는 응답 짧음 문제의 원인이 아니다.**

---

## 7. 추가 발견 사항

### 7.1 시스템 프롬프트 구조의 복잡성

시스템 프롬프트가 매우 길어질 수 있다:
- 캐릭터 정보 섹션 (traits 6개 + style + interests + quirks)
- 페르소나 섹션 (identity, background, relationship 등 8개 필드)
- 사용자 정보 섹션
- 관련 기억 섹션 (최대 10개)
- 감정 흐름 섹션
- 대화 규칙 및 JSON 응답 형식 섹션

긴 시스템 프롬프트 + 대화 히스토리(최대 20개)가 컨텍스트를 많이 차지하면, max_tokens=500 내에서 실질적으로 생성 가능한 텍스트가 더 줄어들 수 있다. (단, max_tokens는 출력 토큰만 제한하므로 직접적 영향은 제한적)

### 7.2 JSON 응답 형식의 토큰 오버헤드

응답 형식이 강제 JSON이다:
```json
{"text": "대화 내용", "emotion": "neutral", "user_emotion": "neutral", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}
```

- JSON 키 이름, 괄호, 따옴표 등이 약 50-80 토큰을 소비한다.
- max_tokens=500 중 실제 텍스트에 사용 가능한 토큰은 약 420-450 토큰이다.

### 7.3 경량 모델 사용

- 현재 모델: `google/gemini-2.5-flash-lite`
- Flash Lite 모델은 빠른 응답을 위한 경량 모델로, 장황한 응답보다 간결한 응답을 선호하는 경향이 있을 수 있다.

---

## 발견된 문제점 요약

| 순위 | 심각도 | 위치 | 문제 | 영향 |
|------|--------|------|------|------|
| **1** | **치명적** | `prompts.py:235` | **"응답은 1-3문장으로 짧고 자연스럽게"** 지시문 | LLM이 의도적으로 짧은 응답 생성 |
| **2** | **높음** | `prompts.py:269`, `proactive_handlers.py:65` | **선제 대화에서도 "1-2문장으로 짧게"** | 선제 대화도 짧게 제한 |
| **3** | **중간** | `engine.py:37`, `settings.json:15` | **max_tokens=500** | JSON 오버헤드 감안 시 한국어 약 150-300자 제한 |
| **4** | **중간** | `prompts.py:125-151` | **verbosity 설정이 실질적으로 미반영** | verbosity를 올려도 "1-3문장" 규칙이 우선 |
| **5** | **낮음** | `settings.json:13` | **경량 모델(gemini-2.5-flash-lite) 사용** | 모델 특성상 간결한 응답 경향 가능성 |

---

## 근본 원인 후보 목록 (심각도 순)

### 1순위: 프롬프트의 명시적 길이 제한 지시문 (치명적)
- **위치**: `src/llm/prompts.py` 라인 235
- **내용**: `- 응답은 1-3문장으로 짧고 자연스럽게`
- **원인**: LLM은 시스템 프롬프트의 지시를 충실히 따르므로, 1-3문장이라는 명시적 제한이 있으면 아무리 max_tokens를 높여도 짧은 응답만 생성한다.
- **확신도**: 95%

### 2순위: max_tokens=500의 물리적 제한 (높음)
- **위치**: `src/llm/engine.py` 라인 37, `config/settings.json` 라인 15
- **내용**: `max_tokens: 500`
- **원인**: JSON 오버헤드(~50-80 토큰) 감안 시 실질 텍스트 토큰이 420-450개. 한국어 특성상 150-300자 내외로 물리적 제한.
- **확신도**: 80%

### 3순위: verbosity 미반영 (중간)
- **위치**: `src/llm/prompts.py` 라인 10-54 (`_TRAIT_DESCRIPTIONS`)
- **내용**: `verbosity`에 대한 설명 맵이 없어 프롬프트에 구체적 행동 지침이 포함되지 않음
- **원인**: 사용자가 verbosity를 높여도 LLM이 이를 해석하지 못함. 게다가 "1-3문장" 규칙과 충돌.
- **확신도**: 60%

### 4순위: 경량 모델의 간결 응답 경향 (낮음)
- **위치**: `config/settings.json` 라인 13
- **내용**: `"model": "google/gemini-2.5-flash-lite"`
- **원인**: Flash Lite 계열 모델이 자체적으로 짧은 응답을 선호할 가능성
- **확신도**: 30%

---

## 권장 수정사항

### 수정 1: 프롬프트의 길이 제한 지시문 변경 (최우선)

**파일**: `src/llm/prompts.py`
**라인 235**: 현재 `- 응답은 1-3문장으로 짧고 자연스럽게`

**수정안 A** (고정 길이 제거):
```python
- 응답 길이는 상황에 맞게 자연스럽게 조절한다
- 간단한 질문에는 짧게, 깊은 대화에는 충분히 길게 응답한다
```

**수정안 B** (verbosity 연동):
프롬프트 빌드 시 verbosity 값에 따라 동적으로 길이 지시를 생성:
```python
def _build_rules_section(self, verbosity: float = 0.5) -> str:
    if verbosity >= 0.8:
        length_rule = "- 풍부하고 상세하게 5-8문장으로 응답한다"
    elif verbosity >= 0.6:
        length_rule = "- 적당한 길이로 3-5문장으로 응답한다"
    elif verbosity >= 0.4:
        length_rule = "- 상황에 맞게 2-4문장으로 자연스럽게 응답한다"
    else:
        length_rule = "- 간결하게 1-2문장으로 응답한다"
```

### 수정 2: max_tokens 상향 조정

**파일**: `config/settings.json`
**현재**: `"max_tokens": 500`
**수정**: `"max_tokens": 1000` 또는 `1500`

주의: max_tokens를 올리더라도 프롬프트 지시문이 "1-3문장"이면 LLM은 여전히 짧게 응답한다. 따라서 수정 1과 함께 적용해야 효과가 있다.

### 수정 3: verbosity를 _TRAIT_DESCRIPTIONS에 추가

**파일**: `src/llm/prompts.py`
**위치**: `_TRAIT_DESCRIPTIONS` 딕셔너리 (라인 11-54)

```python
"verbosity": {
    "매우 높음": "상세하고 풍부하게 설명하며, 5문장 이상으로 이야기를 풀어간다",
    "높음": "적당히 상세하게 3-5문장으로 응답한다",
    "보통": "상황에 맞게 2-4문장으로 응답한다",
    "낮음": "간결하게 1-3문장으로 응답한다",
    "매우 낮음": "매우 짧고 핵심만 1-2문장으로 응답한다",
},
```

### 수정 4: _build_rules_section에 verbosity 파라미터 전달

현재 `_build_rules_section()`은 파라미터 없이 고정 규칙을 반환한다. `build_system_prompt()`에서 character의 `speech_style.verbosity` 값을 전달하여 동적으로 응답 길이 규칙을 생성하도록 수정한다.

### 수정 5: 선제 대화 프롬프트도 함께 수정

**파일**: `src/llm/prompts.py` 라인 269, `src/core/proactive_handlers.py` 라인 65
"1-2문장으로 짧게" -> 상황에 맞는 길이 지시로 변경

---

## 결론

**LLM 응답이 짧은 가장 직접적인 원인은 시스템 프롬프트의 `"응답은 1-3문장으로 짧고 자연스럽게"` 지시문이다.** 이 지시가 있는 한, max_tokens를 아무리 높여도 LLM은 1-3문장만 생성한다.

수정 우선순위:
1. 프롬프트 지시문 변경 (즉각적 효과)
2. max_tokens 상향 (물리적 한계 해소)
3. verbosity 연동 (사용자 제어 가능성 확보)
