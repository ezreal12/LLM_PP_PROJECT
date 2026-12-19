# LLM 응답 짧음 문제 - 환경설정/Config 분석

> 조사일: 2026-03-21
> 조사 대상: emotional-chat 프로젝트의 모든 설정 파일 및 관련 코드

---

## 1. 설정 파일별 상세 분석

### 1.1 config/settings.json

| 항목 | 현재 값 | 기본값(코드) | 비고 |
|------|---------|------------|------|
| `llm.model` | `google/gemini-2.5-flash-lite` | `anthropic/claude-3-haiku` | **경량 모델 사용 중** |
| `llm.temperature` | `0.8` | `0.8` | 정상 범위 |
| `llm.max_tokens` | `500` | `500` | **핵심 문제: 매우 낮음** |
| `memory_llm.temperature` | `0.3` | `0.3` | 기억 추출용 (정상) |
| `memory_llm.max_tokens` | `1500` | `1500` | 기억 추출용 (정상) |
| `conversation.context_window_size` | `20` | `20` | 히스토리 최대 20개 메시지 |

**발견된 문제점:**
1. **`max_tokens: 500`** - LLM의 최대 응답 토큰이 500으로 제한되어 있음. JSON 응답 형식(`{"text": "...", "emotion": "...", "user_emotion": "...", "voice_settings": {...}}`)의 오버헤드를 고려하면 실제 대화 텍스트에 사용 가능한 토큰은 약 350~400 토큰에 불과함.
2. **`google/gemini-2.5-flash-lite` 모델** - "lite" 변형은 경량화된 모델로, 긴 응답 생성 능력이 제한적일 수 있음. 비용 최적화를 위한 선택으로 보이지만, 응답 품질/길이에 영향을 줄 수 있음.

### 1.2 config/character.json

| 항목 | 현재 값 | 기본값 | 비고 |
|------|---------|--------|------|
| `speech_style.verbosity` | `0.5` | `0.5` | **중간 수준 - 짧은 응답 유도 가능** |
| `speech_style.formality` | `0.3` | `0.5` | 캐주얼한 말투 |
| `speech_style.emotionality` | `0.7` | `0.5` | 감정 표현 높음 |

**발견된 문제점:**
1. **`verbosity: 0.5`** - 말투 수다스러움이 중간 수준. 프롬프트에 `말투 스타일 (0.0~1.0): formality: 0.3, verbosity: 0.5, emotionality: 0.7`로 전달되지만, **LLM이 이 수치를 응답 길이에 어떻게 반영해야 하는지에 대한 명시적 지침이 프롬프트에 없음**. LLM은 이 수치를 보고도 짧게 응답할 수 있음.

### 1.3 config/persona.json

| 항목 | 현재 값 | 영향도 |
|------|---------|--------|
| `identity` | "친근하고 다정한 AI 어시스턴트" | 짧은 응답 유도 없음 |
| `relationship_with_user` | "친한 친구처럼 편안하고 긍정적인 관계" | 친구 대화는 보통 짧음 |
| `vocabulary_preferences` | 긍정적 단어, 이모티콘, 공감 표현 등 | 직접적 영향 없음 |
| `catchphrases` | 짧은 표현 8개 | **짧은 패턴 학습 유도 가능** |

**발견된 문제점:**
1. **catchphrases가 모두 짧은 문장** - "만나서 반가워요!", "궁금하네요!", "정말 멋지네요!" 등 모두 한 문장 이내. LLM이 이 패턴을 학습하여 짧은 응답을 생성하는 경향이 강화될 수 있음.
2. **"친한 친구" 관계 설정** - 친구 간의 대화는 자연스럽게 짧고 캐주얼한 경향이 있어, LLM이 이를 반영하여 짧게 응답할 수 있음.

### 1.4 .env 파일

**.env 파일이 존재하지 않음.** 모든 설정은 `config/settings.json`과 코드 내 기본값으로 관리됨.
- `os.environ`, `os.getenv`, `dotenv`, `load_dotenv` 사용 없음 (sd_notify.py의 `NOTIFY_SOCKET` 제외)
- 환경변수 기반 설정 오버라이드 메커니즘 없음

### 1.5 pytest.ini

테스트 설정만 포함. LLM 응답 길이와 무관.

---

## 2. LLM 엔진 코드 분석 (src/llm/engine.py)

### 2.1 파라미터 전달 경로

```
settings.json → ConfigManager.get_all_settings() → LLMEngine.__init__()
                                                      → self._temperature = 0.8
                                                      → self._max_tokens = 500
                                                      → ChatOpenAI(max_tokens=500)
```

- `ChatOpenAI`의 `max_tokens` 파라미터는 **모델이 생성할 수 있는 최대 토큰 수의 하드 리미트**로 작동함.
- OpenRouter를 통해 API 호출하므로, OpenRouter의 추가적인 토큰 제한은 없음.

### 2.2 LLM 호출 시 전달되는 파라미터

```python
ChatOpenAI(
    model="google/gemini-2.5-flash-lite",
    openai_api_key="sk-or-v1-...",
    openai_api_base="https://openrouter.ai/api/v1",
    temperature=0.8,
    max_tokens=500,       # ← 핵심 제한
)
```

- `top_p`, `frequency_penalty`, `presence_penalty` 등의 파라미터는 **설정되지 않음** (LangChain/API 기본값 사용).
- `frequency_penalty` 미설정 → 반복 패턴 억제 없음 (짧은 응답의 직접적 원인은 아님)

---

## 3. 프롬프트 분석 (src/llm/prompts.py)

### 3.1 핵심 문제: 대화 규칙의 "1-3문장" 제한

```python
def _build_rules_section(self) -> str:
    return """# 대화 규칙
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
- 사용자의 감정에 공감한다
- 응답은 1-3문장으로 짧고 자연스럽게        # ← 핵심 원인
- 캐릭터의 성격과 말투에 맞게 응답한다
...
```

**이것이 가장 큰 원인이다.** "1-3문장으로 짧고 자연스럽게"라는 지시가 LLM에게 명시적으로 짧은 응답을 요구함.

### 3.2 선제 대화 프롬프트도 동일

```python
def build_proactive_prompt(...):
    ...
    규칙:
    - 자연스럽고 부담 없는 대화 시작
    - 캐릭터의 성격에 맞게
    - 1-2문장으로 짧게                      # ← 선제 대화도 짧게 제한
```

### 3.3 verbosity 수치의 미활용

`character.json`의 `speech_style.verbosity: 0.5` 값이 프롬프트에 숫자로만 전달됨:
```
말투 스타일 (0.0~1.0): formality: 0.3, verbosity: 0.5, emotionality: 0.7
```

**LLM에게 verbosity 수치가 응답 길이에 어떻게 영향을 미쳐야 하는지 설명이 없음.** verbosity가 0.5(중간)임에도 불구하고, 위의 "1-3문장" 규칙이 우선 적용되어 항상 짧게 응답함.

### 3.4 JSON 응답 형식의 토큰 오버헤드

응답 형식이 JSON이므로 추가 토큰이 소비됨:
```json
{"text": "대화 내용", "emotion": "neutral", "user_emotion": "neutral", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}
```
이 JSON 구조 자체가 약 50~100 토큰을 소비하며, `max_tokens: 500`에서 실제 대화 텍스트에 할당되는 토큰이 더욱 줄어듦.

---

## 4. 응답 파서 분석 (src/llm/response_parser.py)

응답 파서(`ResponseParser`)는 응답 길이를 변경하거나 잘라내지 않음. JSON 파싱만 수행하므로 응답 길이 문제의 원인은 아님.

---

## 5. 근본 원인 후보 목록 (심각도 순)

### 🔴 심각도 높음 (High)

| # | 원인 | 위치 | 현재 값 | 영향 |
|---|------|------|---------|------|
| **1** | **프롬프트의 "1-3문장" 길이 제한 지시** | `src/llm/prompts.py:235` | "응답은 1-3문장으로 짧고 자연스럽게" | LLM에게 명시적으로 짧은 응답 생성을 강제함. **가장 결정적인 원인** |
| **2** | **max_tokens 500 제한** | `config/settings.json:15` | `500` | JSON 오버헤드 감안 시 실제 텍스트 토큰 350~400. 긴 응답 물리적 불가 |
| **3** | **경량 모델(gemini-2.5-flash-lite) 사용** | `config/settings.json:13` | `google/gemini-2.5-flash-lite` | lite 모델은 응답이 짧고 단순한 경향 |

### 🟡 심각도 중간 (Medium)

| # | 원인 | 위치 | 현재 값 | 영향 |
|---|------|------|---------|------|
| **4** | **verbosity 수치가 프롬프트에서 활용되지 않음** | `src/llm/prompts.py:144` | 숫자만 전달 | LLM이 verbosity를 응답 길이 조절에 반영하지 못함 |
| **5** | **catchphrases가 모두 짧은 패턴** | `config/persona.json:23-31` | 1문장 이내 표현들 | LLM이 짧은 응답 패턴 학습 |
| **6** | **선제 대화 "1-2문장" 제한** | `src/llm/prompts.py:269` | "1-2문장으로 짧게" | 선제 대화도 짧음 |

### 🟢 심각도 낮음 (Low)

| # | 원인 | 위치 | 현재 값 | 영향 |
|---|------|------|---------|------|
| **7** | **"친한 친구" 관계 설정** | `config/persona.json:5` | "친한 친구처럼 편안하고 긍정적인 관계" | 친구 대화 패턴 = 짧고 캐주얼 |
| **8** | **top_p, frequency_penalty 미설정** | `src/llm/engine.py` | 기본값 | 간접적 영향만 |

---

## 6. 권장 수정사항 (구체적 설정값 변경 제안)

### 6.1 [필수] 프롬프트의 응답 길이 지시 수정

**파일**: `src/llm/prompts.py` (235행)

**현재:**
```python
- 응답은 1-3문장으로 짧고 자연스럽게
```

**권장 변경안:**
```python
- 응답은 상황에 맞는 적절한 길이로 자연스럽게 (짧은 인사는 1-2문장, 일반 대화는 2-4문장, 깊은 대화/조언은 3-6문장)
- verbosity 수치에 따라 길이를 조절한다 (0.0=매우 간결, 0.5=보통, 1.0=상세하고 풍부하게)
```

### 6.2 [필수] max_tokens 증가

**파일**: `config/settings.json` (15행)

**현재:**
```json
"max_tokens": 500
```

**권장 변경안:**
```json
"max_tokens": 1024
```

**이유**: JSON 오버헤드(~100 토큰)를 감안해도 실제 대화 텍스트에 약 900 토큰 확보. 한국어 기준 약 300~450자 응답 가능.

**참고**: `config.py`의 `DEFAULT_SETTINGS`도 동일하게 변경 필요 (20행).

### 6.3 [권장] verbosity 수치의 프롬프트 활용 강화

**파일**: `src/llm/prompts.py`

`_build_character_section()` 또는 `_build_rules_section()`에서 verbosity 수치를 응답 길이 가이드로 변환:

```python
# verbosity 수치에 따른 응답 길이 가이드 추가
verbosity = style.get("verbosity", 0.5)
if verbosity >= 0.8:
    length_guide = "상세하고 풍부하게 응답한다 (4-6문장)"
elif verbosity >= 0.6:
    length_guide = "적절한 길이로 응답한다 (3-5문장)"
elif verbosity >= 0.4:
    length_guide = "보통 길이로 응답한다 (2-4문장)"
elif verbosity >= 0.2:
    length_guide = "간결하게 응답한다 (1-3문장)"
else:
    length_guide = "매우 간결하게 응답한다 (1-2문장)"
```

### 6.4 [선택] 모델 업그레이드 검토

**현재**: `google/gemini-2.5-flash-lite`
**대안**: `google/gemini-2.5-flash` (lite가 아닌 일반 버전)

lite 모델은 비용 효율적이지만 응답 품질과 길이에서 제한이 있을 수 있음. 응답 품질이 우선이라면 일반 버전 사용 검토.

### 6.5 [선택] 선제 대화 길이 제한 완화

**파일**: `src/llm/prompts.py` (269행)

**현재:**
```
- 1-2문장으로 짧게
```

**권장 변경안:**
```
- 자연스러운 길이로 (1-3문장)
```

---

## 7. 요약

| 순위 | 핵심 원인 | 영향도 | 수정 난이도 |
|------|----------|--------|-----------|
| **1** | 프롬프트 "1-3문장" 길이 제한 | 🔴 최고 | 쉬움 (프롬프트 텍스트 변경) |
| **2** | max_tokens=500 하드 리미트 | 🔴 높음 | 쉬움 (설정값 변경) |
| **3** | gemini-2.5-flash-lite 경량 모델 | 🟡 중간 | 쉬움 (모델명 변경) |
| **4** | verbosity 수치 미활용 | 🟡 중간 | 보통 (프롬프트 로직 추가) |
| **5** | 짧은 catchphrases 패턴 | 🟢 낮음 | 쉬움 (다양한 길이 추가) |

**결론**: **원인 1번(프롬프트의 "1-3문장" 지시)과 2번(max_tokens=500)을 동시에 수정하면 즉각적인 개선 효과를 기대할 수 있다.** 프롬프트에서 응답 길이를 상황에 따라 유연하게 조절하도록 변경하고, max_tokens를 1024로 증가시키는 것이 우선 권장 사항이다.
