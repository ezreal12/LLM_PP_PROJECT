# LLM 응답 길이 개선 설계

## 날짜: 2026-03-21

## 문제
LLM 채팅 응답이 너무 짧음 (중앙값 ~75자, 28~222자 범위)

## 근본 원인
1. `prompts.py:235` — "응답은 1-3문장으로 짧고 자연스럽게" 하드코딩
2. `max_tokens=500` — 물리적 상한 부족
3. `verbosity` 설정이 프롬프트에 미반영 (숫자만 전달)
4. 선제 대화도 "1-2문장으로 짧게" 동일 패턴

## 설계 결정사항

### 방향: 컨텍스트 기반 LLM 자율 판단
- 하드코딩된 문장 수 제한 완전 제거
- LLM이 사용자 입력/대화 깊이에 따라 자율적으로 응답 길이 판단
- 핵심 지시: "사용자의 요청을 이해하고, 사용자가 충분히 만족할 수 있을 답변을 제시할 것"
- 음성/텍스트 구분 없이 동일 적용

### verbosity 완전 제거
- server config, 소스코드, Android 앱에서 verbosity 관련 코드 전부 삭제
- speech_style에서 formality, emotionality만 유지

### max_tokens = 65,536
- 기본값 500 → 65,536으로 변경
- Android 앱 설정 화면에서 "최대 응답 길이" 숫자 입력 필드로 조정 가능
- 기존 슬라이더(100~4000) → 숫자 직접 입력 필드로 변경

### 로깅 개선
- engine.py에 finish_reason, 토큰 사용량 로깅 추가

---

## 변경 대상 파일

### Server (emotional-chat)
| 파일 | 변경 내용 |
|------|----------|
| `src/llm/prompts.py` | "1-3문장" 제거, 자율 판단 프롬프트, speech_style에서 verbosity 제외 |
| `src/core/proactive_handlers.py` | "1-2문장으로 짧게" 제거 |
| `config/settings.json` | max_tokens: 500 → 65536 |
| `config/character.json` | speech_style에서 verbosity 제거 |
| `src/core/config.py` | DEFAULT_SETTINGS max_tokens 변경, DEFAULT_CHARACTER verbosity 제거 |
| `src/llm/engine.py` | finish_reason/토큰 사용량 로깅 추가 |
| `src/character/evolution.py` | verbosity 참조 있으면 제거 |

### Android
| 파일 | 변경 내용 |
|------|----------|
| `Constants.kt` | DEFAULT_LLM_MAX_TOKENS = 65536 |
| `AppSettings.kt` | llmMaxTokens 기본값 65536 |
| `SettingsScreen.kt` | 슬라이더 → 숫자 입력 필드, 라벨 "최대 응답 길이" |
