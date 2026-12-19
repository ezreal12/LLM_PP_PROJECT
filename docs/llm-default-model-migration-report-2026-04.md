# LLM 기본 모델 변경 조사 보고서

> 작성일: 2026-04-26
> 대상: EmotionalChat 프로젝트 (`emotional-chat/config/settings.json` → `llm.model`)
> 조사자: Claude Code (OpenRouter `/api/v1/models` 직접 조회 + 외부 벤치마크 종합)

## 1. 배경 및 요구사항

현재 프로젝트의 LLM 기본값은 `google/gemini-2.5-flash-lite`로 설정되어 있다 (`emotional-chat/config/settings.json` 17행). 이를 OpenRouter에서 이용 가능한 **OpenAI** 모델 중 다음 조건을 모두 만족하는 모델로 교체하고자 한다.

| 요구사항 | 기준 |
|---------|------|
| 지능 | 너무 낮으면 안 됨 (한국어/멀티모달 챗봇으로 사용 가능 수준) |
| 비용 | 너무 비싸면 안 됨 (저렴~중간 등급) |
| 이미지 입력 | **필수** (vision / multimodal input 지원) |

## 2. 조사 방법

1. OpenRouter 공식 API `GET https://openrouter.ai/api/v1/models` 직접 호출
   - `architecture.input_modalities` 필드에 `image`가 포함된 OpenAI 모델만 추출
   - `pricing.prompt`, `pricing.completion`, `context_length` 필드 추출
2. 외부 벤치마크 (LLM-Stats, Roboflow, DocsBot, KMMLU GitHub) 비교
3. 한국어 능력 평가 (KMMLU 0-shot)

상세 데이터는 `/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/openrouter-openai-vision-models-cost-comparison-2026-04.md`에 백업.

## 3. OpenAI 비전 모델 가격 비교 (1M 토큰 기준 USD)

### 3-1. 일반 모델 (Non-Reasoning) — 가성비 핵심군

| 모델 ID | Context | Prompt $/M | Completion $/M | 비고 |
|---------|--------:|-----------:|---------------:|------|
| `openai/gpt-5-nano` | 400K | **0.05** | **0.40** | 최저가 |
| `openai/gpt-4.1-nano` | 1.05M | 0.10 | 0.40 | 1M 컨텍스트 + 저가 |
| `openai/gpt-4o-mini` | 128K | 0.15 | 0.60 | 구세대 |
| **`openai/gpt-5-mini`** | **400K** | **0.25** | **2.00** | **가성비 최강 (지능↑)** |
| `openai/gpt-4.1-mini` | 1.05M | 0.40 | 1.60 | 1M 컨텍스트 |
| `openai/gpt-5` | 400K | 1.25 | 10.00 | 플래그십 |
| `openai/gpt-4.1` | 1.05M | 2.00 | 8.00 | — |
| `openai/gpt-4o` | 128K | 2.50 | 10.00 | 구세대 |
| `openai/gpt-4-turbo` | 128K | 10.00 | 30.00 | **사용 금지 (비쌈, 구형)** |

### 3-2. 추론(Reasoning) 모델

| 모델 ID | Context | Prompt $/M | Completion $/M |
|---------|--------:|-----------:|---------------:|
| `openai/o4-mini` | 200K | 1.10 | 4.40 |
| `openai/o3` | 200K | 2.00 | 8.00 |
| `openai/o3-pro` | 200K | 20.00 | 80.00 (비추) |

> 이미지 입력은 별도 `pricing.image` 단가가 0이며, 이미지 토큰이 prompt 토큰으로 환산되어 prompt 단가가 적용됨 (OpenAI 표준).

## 4. 벤치마크 / 한국어 평가 요약

### GPT-5-mini vs GPT-4.1-mini (핵심 비교)
- **GPT-5-mini가 모든 주요 벤치마크에서 우세**
  - MathVista (이미지 수학) 73.1%
  - Scale Multichallenge 69.6%
- **GPT-5-mini가 ~2배 빠름** (실측 130 t/s vs 65 t/s)
- 가격도 입력 기준 1.6배 저렴 ($0.25 vs $0.40)

### 비전(이미지) 능력
- GPT-5-mini: 멀티모달 추론, OCR, 캡션 모두 GPT-5 안전 정책 상속
- GPT-4.1-mini: 객체 이해 81.8% (9/11)
- GPT-4o, gpt-4o-mini: GPT-5/4.1 시리즈에 의해 사실상 대체됨

### 한국어 (KMMLU 0-shot)
- GPT-5.1 (medium): **83.65%** (최고)
- GPT-5 계열이 GPT-4.1/4o 대비 한국어 우위
- GPT-4.1 시리즈도 GPT-4o 대비 한국어 instruction-following +10.5%
- **결론**: 한국어 챗봇이라면 GPT-5-mini 이상 권장

## 5. 추천

### 🥇 1순위: `openai/gpt-5-mini` ⭐ **(채택 권장)**
- 가격: **$0.25 / $2.00 per 1M tokens**
- 컨텍스트: 400K
- 근거:
  - GPT-4.1-mini보다 저렴하면서 벤치마크는 더 높음
  - 비전 (MathVista 73.1%), OCR, 캡션 모두 강력
  - 한국어 능력 우수
  - 응답 속도 약 2배 빠름
  - 일반 멀티모달 챗봇 / 한국어 QA / RAG에 최적

### 🥈 2순위: `openai/gpt-4.1-mini`
- 가격: $0.40 / $1.60 per 1M tokens
- 컨텍스트: **1,047,576 (1M)** ← GPT-5-mini의 2.6배
- 권장 시나리오: 긴 PDF + 이미지 결합 분석 등 1M 컨텍스트가 반드시 필요한 경우

### 🥉 3순위(예산 극한): `openai/gpt-5-nano`
- 가격: $0.05 / $0.40 per 1M tokens (전체 OpenAI 비전 모델 중 **최저가**)
- 권장 시나리오: 대량 단순 라벨링/캡션, 토큰 사용량이 매우 많은 단순 비전 작업
- 한계: mini급보다 지능 한 단계 낮음 → 일반 대화/추론에는 비추

### ❌ 비추 모델
- `gpt-4o`, `gpt-4o-mini`: 구세대(2024년), 4.1/5에 의해 완전 대체됨
- `gpt-4-turbo`: $10/$30, 사용 금지
- `o1`, `o1-pro`, `o3-pro`: 가격 대비 효율 낮음 (o3/o4-mini가 항상 우선)

## 6. EmotionalChat 적용 가이드

### 6-1. 변경 위치
`emotional-chat/config/settings.json` 의 `llm.model` 필드:

```json
"llm": {
-  "model": "google/gemini-2.5-flash-lite",
+  "model": "openai/gpt-5-mini",
   "temperature": 0.8,
   "max_tokens": 65536
}
```

### 6-2. 비용 영향 추정
현 Gemini 2.5 Flash Lite (~$0.10/$0.40) 대비 GPT-5-mini ($0.25/$2.00)는 **prompt 2.5배, completion 5배** 증가하나, 한국어/이미지/지능 측면 향상이 큼. 비용 민감 시 폴백 모델로 `openai/gpt-4.1-nano` ($0.10/$0.40) 고려 가능.

### 6-3. 비용 추적
OpenRouter 호출 시 `usage: {include: true}` 옵션을 부여하면 응답 본문에 `usage.cost` (USD)가 자동 포함되어 별도 가격표 관리 불필요. (참고: `memory/llm-api-pricing-programmatic-fetch-feasibility-2026-04.md`)

### 6-4. `max_tokens` 설정 검토
현재 `max_tokens: 65536`은 GPT-5-mini의 출력 한계와 호환되며 변경 불필요. 다만 대화 응답 1턴에 65K 토큰을 거의 사용하지 않으므로 응답 비용 폭주 방지 차원에서 4K~16K로 낮추는 것도 검토 가능 (별도 이슈).

## 7. 빠른 의사결정 가이드

```
요구사항이...
├─ 일반 멀티모달 챗봇 (한국어 + 이미지) → gpt-5-mini  ⭐ 본 프로젝트 채택 추천
├─ 1M 컨텍스트 + 비전               → gpt-4.1-mini
├─ 단순 비전 + 대량 처리             → gpt-5-nano
├─ 추론 필요 + 저렴                  → o4-mini
├─ 최고 지능 + 비전                  → gpt-5
└─ 최고 추론 + 비전                  → o3
```

## 8. 결론

**`openai/gpt-5-mini`로 변경 권장**. 가격($0.25/$2.00)·지능(GPT-5 시리즈 벤치마크)·이미지 입력 지원·한국어 능력을 모두 균형있게 만족하는 가성비 최강 모델이다. 본 보고서는 의사결정 검토용이며, 실제 `settings.json` 변경은 사용자 승인 후 별도 커밋으로 반영한다.

---

### 부록: 데이터 출처
- OpenRouter 모델 API: https://openrouter.ai/api/v1/models (2026-04-26 직접 조회)
- 벤치마크: LLM-Stats, Roboflow Playground, DocsBot, Microsoft Foundry Model Choice Guide
- 한국어 KMMLU: https://github.com/daekeun-ml/evaluate-llm-on-korean-dataset
- 메모리 백업: `~/.claude/projects/-home-ubuntu-first/memory/openrouter-openai-vision-models-cost-comparison-2026-04.md`
