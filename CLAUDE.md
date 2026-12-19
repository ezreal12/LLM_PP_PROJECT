## 필수 규칙: 모든 업무는 Claude Code Skills 기반 개발 필수
**사용자가 한국인임을 고려하여 모든 답변은 한국어로 작성합니다.**
### 🔴 **강력한 강조 사항**

#### **1️⃣ 모든 업무 시작 전 스킬 탐색 필수**

```
✅ 올바른 방식:
  1. 업무 분석 (무엇을 해야 하는가?)
  2. 서브 에이전트로 나누어서 동시 작업이 가능한가?
  3. 스킬 탐색 (관련된 Claude Code 스킬이 있는가?)
  4. 스킬 사용 (스킬이 있으면 반드시 사용)
  5. 업무 실행

❌ 잘못된 방식:
  1. 업무 분석
  2. 바로 코드 작성/수정 (스킬 확인 없음)

규칙: "No skill search, no task start"
      스킬 탐색 없이는 업무 시작 금지
      동시 작업 가능한 작업은 스킬을 이용하여 서브 에이전트 운용
```

#### **2️⃣ 핵심 3가지 스킬 필수 사용**

| 스킬 | 강제성 | 사용 시점 |
|------|-------|---------|
| **dispatching-parallel-agents** | 🔴 **필수** | 병렬 가능한 모든 작업 (단계/모듈 분리 가능한 경우) |
| **subagent-driven-development** | 🔴 **필수** | 순차적으로 작업해야 하는 경우 |
| **using-superpowers** | 🔴 **필수** | 모든 업무 시작 전 + 업무 단계 변화 시 (스킬 탐색) |

#### **3️⃣ 서브 에이전트도 동일하게 스킬 탐색 필수**

```
서브 에이전트 생성 시 반드시 포함할 지시사항:

"이 작업을 시작하기 전에:
 1. using-superpowers 스킬로 관련된 Claude Code 스킬 확인
 2. 찾은 스킬 전부 사용
 3. 스킬 사용 결과를 명확히 보고
 4. 그 후에 실제 작업 수행"
```

**예시**: dispatching-parallel-agents로 3개 버그 수정 시
```
Task 1 (버그 1 수정):
  → "이 버그 수정 전에 using-superpowers로 스킬 찾기"
  → 적절한 스킬 적용 (systematic-debugging, devtools-mcp-testing 등)
  → 스킬 사용 결과 보고 후 버그 수정

Task 2 (버그 2 수정):
  → "이 버그 수정 전에 using-superpowers로 스킬 찾기"
  → 적절한 스킬 적용
  → 스킬 사용 결과 보고 후 버그 수정

Task 3 (버그 3 수정):
  → "이 버그 수정 전에 using-superpowers로 스킬 찾기"
  → 적절한 스킬 적용
  → 스킬 사용 결과 보고 후 버그 수정
```

---

#### **4️⃣ 웹 검색은 Tavily MCP 전용 + memory 디렉토리 우선 확인**

웹 검색이 필요한 모든 상황에서 반드시 아래 순서를 따릅니다:

```
✅ 올바른 웹 검색 순서:
  1. memory 디렉토리에서 관련 내용 먼저 확인
     → Glob 도구로 memory/*.md 파일 목록 확인 + Read 도구로 내용 조회
  2. 메모리에 관련 내용이 없는 경우에만 웹 검색 수행
     → mcp__tavily__ 도구만 사용 (search/extract/research/crawl 등)
  3. 웹 검색으로 알게된 내용은 즉시 memory 디렉토리에 백업
     → Write 도구로 memory/ 디렉토리에 나중에도 찾기 쉬운 자세한 제목의 .md 파일로 저장

❌ 잘못된 방식:
  - memory 디렉토리 확인 없이 바로 웹 검색 수행
  - Claude 기본 WebSearch/WebFetch 도구 사용 (tavily MCP 대신)
  - 검색 결과를 memory 디렉토리에 저장하지 않고 넘어감

규칙: "Memory first, Tavily second, Always backup"
      memory 디렉토리 확인 → tavily 검색 → memory 디렉토리 백업
```

**이 규칙은 메인 에이전트와 서브 에이전트 모두 예외 없이 강제 적용됩니다.**

---

### 📋 **스킬 탐색 체크리스트** (모든 업무마다 필수)

- [ ] **Step 1**: 업무 유형 파악 (새 기능? 버그? 리팩토링? 등)
- [ ] **Step 2**: `using-superpowers` 개념으로 관련 스킬 탐색
- [ ] **Step 3**: 찾은 모든 스킬 나열
- [ ] **Step 4**: 각 스킬 사용 순서 결정
- [ ] **Step 5**: **병렬 가능한 작업 분석** (이 단계가 가장 중요!)
  - 업무를 세부 단계/모듈로 분리할 수 있는가?
  - 각 단계/모듈이 독립적으로 수행 가능한가?
  - 병렬 수행 가능한 부분이 있는가?
  - → 있으면 `dispatching-parallel-agents` + 각 에이전트에서 Step 1-7 반복
- [ ] **Step 6**: 스킬 사용 시작 (사용 공지 필수)
- [ ] **Step 7**: 스킬 적용 결과 명확히 보고
- [ ] **Step 8**: 실제 업무 수행

---

### ⚡ **중요: 업무 단계 변화 시 필수 검토** (이 규칙이 최우선!)

**모든 업무 단계가 바뀌거나 새로운 업무를 지시받을 때마다 다음 2가지를 반드시 검토하세요:**

#### **검토 1️⃣: 현재 단계에 적합한 스킬이 있는가?**

```
업무 단계 변화 시:
  1. 현재 단계 분석
  2. using-superpowers로 적합한 스킬 탐색 필수
  3. 스킬이 있으면 반드시 사용
  4. 없으면 코드 수행

❌ 잘못된 예:
  "이 단계는 간단하니까 스킬 없이 진행"

✅ 올바른 예:
  "이 단계 전에 스킬 탐색"
  → systematic-debugging 또는 devtools-mcp-testing 발견 → 사용
```

#### **검토 2️⃣: 현재 단계를 병렬로 수행할 수 있는 방법이 있는가?**

```
업무 단계 변화 시:
  1. 현재 단계를 세부 작업으로 분리할 수 있는가?
  2. 각 작업이 독립적인가?
  3. 병렬 수행이 가능한가?

❌ 잘못된 생각:
  "3개 이상의 독립적 버그가 아니니까 순차로 진행"
  → 2개의 독립적 부분도 병렬 가능!

✅ 올바른 생각:
  "이 단계를 세부 작업으로 나누면?"
  → 2개의 독립적 부분 발견 → dispatching-parallel-agents
  → 각 에이전트에서 Step 1-8 반복
```

**구체적 예시**:

```
무거운 업무: "배너 기능 개발"

❌ 잘못된 처리:
  "이건 1개 업무니까 순차로 진행"
  1. DB 스키마 설계 → API 구현 → UI 개발 → 통합 테스트

✅ 올바른 처리:
  1. 업무 분석 → 3개 독립 단계 발견
     - 단계 A: DB 스키마 설계
     - 단계 B: API 구현
     - 단계 C: UI 개발

  2. using-superpowers로 각 단계의 스킬 탐색

  3. 병렬 가능성 검토 → A, B 병렬 가능 (C는 B 완료 후)

  4. dispatching-parallel-agents 사용:
     - 에이전트 1: 단계 A 수행 (DB 스킬 탐색 → TDD 적용)
     - 에이전트 2: 단계 B 수행 (API 스킬 탐색 → TDD 적용)
     [A, B 동시 실행]

  5. A, B 완료 후 에이전트 3:
     - 단계 C 수행 (UI 스킬 탐색 → TDD 적용)

  6. 통합 테스트 (verification-before-completion)
```

---

### 🎯 **기본 시나리오별 스킬 사용**

**새 기능 개발 (백엔드)**:
```
using-superpowers
→ brainstorming (스킬 확인)
→ writing-plans (스킬 확인)
→ verification-before-completion (필수)
```

**새 기능 개발 (프론트엔드)**:
```
using-superpowers
→ brainstorming (스킬 확인)
→ writing-plans (스킬 확인)
→ devtools-mcp-testing (필수!) ← 프론트엔드 테스트
   - Phase 1: UI 상호작용 준비
   - Phase 2: UI 상호작용 실행
   - Phase 3: 실시간 검증
   - Phase 4: 에러 처리 (필요시)
   - Phase 5: JavaScript 실행 (필요시)
   - Verification Checklist: 7항목 모두 통과
→ verification-before-completion (필수)
```

**버그 수정 (3+ 독립적)**:
```
using-superpowers
→ dispatching-parallel-agents (필수)
→ 각 에이전트에서:
   - using-superpowers 다시 실행
   - systematic-debugging 또는 devtools-mcp-testing 적용
   - 결과 보고
→ verification-before-completion (필수)
```

**버그 수정 (의존성 있는)**:
```
using-superpowers
→ subagent-driven-development (필수)
→ 각 단계마다:
   - using-superpowers 다시 실행
   - systematic-debugging 또는 devtools-mcp-testing 적용
   - 코드 리뷰
   - 결과 보고
→ verification-before-completion (필수)
```

**🔴 중요: 프론트엔드 UI 기능 테스트 MUST-DO**

**프론트엔드가 포함된 모든 기능의 경우:**
```
❌ 이렇게 하지 마세요:
  1. 코드 수정 완료
  2. "작업 완료!" 선언
  3. (브라우저 테스트 없음)

✅ 이렇게 하세요:
  1. 코드 수정 완료
  2. devtools-mcp-testing 스킬 로드
  3. Phase 1-5 워크플로우 실행
  4. 7항목 Verification Checklist 통과 ← 매우 중요!
  5. "작업 완료!" 선언
```

**검증 체크리스트 (프론트엔드)**:
```
☑️ Visual Verification: 스크린샷으로 확인
☑️ No JavaScript Errors: 콘솔 에러 없음
☑️ API Calls Correct: 올바른 API 호출
☑️ Data Rendering: 올바른 데이터 표시
☑️ User Flow Complete: 모든 작업 완료
☑️ Edge Cases Tested: 예외 상황 테스트
☑️ Repeated 2-3 Times: 일관된 동작

→ 모두 통과 = 작업 진정한 "완료"
```

---

## 🎯 전체 프로젝트 공통 규칙

### 🔴 0. 서버 실행 및 시스템 명령어: sudo 필수

**emotional-chat 서버(main.py)는 반드시 `sudo` 권한으로 실행해야 합니다.**

Wi-Fi 설정 변경(`nmcli`), 블루투스 RFCOMM 소켓 등 시스템 자원 접근에 root 권한이 필요합니다.

```
✅ 올바른 실행 방법:
  sudo python3 main.py
  sudo python3 -m pytest tests/ -v

❌ 잘못된 실행 방법:
  python3 main.py          ← PermissionError 발생
  python3 -m pytest tests/ ← 시스템 자원 접근 실패 가능

sudo 비밀번호는 문서에 기록하지 않습니다.
```

**적용 대상:**
- `main.py` 서버 실행
- `nmcli` Wi-Fi 명령어 테스트
- 블루투스 RFCOMM 서버 시작
- 로그 파일 접근 시 root 소유 파일이 있을 경우 `chown` 으로 권한 변경

**로그 파일 권한 규칙:**
- `logs/` 디렉토리의 파일이 root 소유인 경우 → `sudo chown ubuntu:ubuntu <파일>` 로 변경 후 진행
- 새로 생성되는 로그 파일도 sudo 실행 시 root 소유가 되므로, 테스트 후 권한 복원 필요

### 1. 소스코드 관리
- 각 소스코드 파일은 최대 **600줄** 유지
- 파일 길어지면 별도 파일로 분리
- 재사용 가능한 코드는 모듈화

### 2. 테스트 및 검증

#### ⚠️ 작업 완료 조건 (CRITICAL)
**프론트엔드/UI 기능 수정 후 반드시 Chrome DevTools MCP로 검증을 완료해야 "작업 완료"로 간주합니다.**
- ❌ 코드 수정만으로는 작업 미완료
- ❌ 터미널 테스트(curl)만으로는 작업 미완료
- ✅ Chrome DevTools MCP로 실제 브라우저에서 동작 확인 **필수**
- ✅ 스크린샷 증거 수집 **필수** (UI 검증)

#### 🔴 **필수 스킬: `devtools-mcp-testing`**

**모든 프론트엔드 기능 테스트 시 반드시 `devtools-mcp-testing` 스킬을 사용하세요.**

이 스킬은 DevTools MCP를 이용한 엄격한 UI 테스트 및 검증 방법론을 제공합니다:

**적용 범위** (다음의 경우 필수):
- ✅ 프론트엔드 UI 컴포넌트 구현
- ✅ 프론트엔드와 백엔드 통합 기능
- ✅ UI 관련 버그 수정
- ✅ 프론트엔드만 개발된 기능
- ✅ "프론트엔드가 연동되어 있거나, 프론트엔드만 개발된 모든 기능"

**제외 범위** (이 스킬을 사용하지 않음):
- ❌ 백엔드 API만 존재하고 프론트엔드 없는 기능

**스킬의 5-Phase 워크플로우**:

| Phase | 설명 | 주요 검증 |
|-------|------|---------|
| **Phase 1** | UI 상호작용 준비 | HTML 구조 캡처, 요소 UID 식별 |
| **Phase 2** | UI 상호작용 실행 | 클릭, 입력, 키 입력 등 사용자 작업 |
| **Phase 3** | 실시간 검증 | 스크린샷, JS 콘솔, 네트워크 모니터링 |
| **Phase 4** | 에러 처리 & 디버깅 | 타임아웃, 요소 미찾음, JS 에러, 잘못된 상태 |
| **Phase 5** | JavaScript 실행 | 최후 수단: 직접 DOM 조작 |

**스킬의 검증 체크리스트** (모두 통과해야 "완료"):
1. ✅ **Visual Verification**: 스크린샷으로 UI 변화 확인
2. ✅ **No JavaScript Errors**: `list_console_messages()` 오류 없음
3. ✅ **API Calls Correct**: 올바른 엔드포인트, 상태 코드 200
4. ✅ **Data Rendering**: 폼 필드/표시에 올바른 값
5. ✅ **User Flow Complete**: 모든 의도된 작업 완료
6. ✅ **Edge Cases Tested**: 잘못된 입력, 빈 상태, 오류 상태
7. ✅ **Repeated 2-3 Times**: 일관된 동작, 간헐적 아님

**사용 방법**:
```
1. using-superpowers로 스킬 확인
   → devtools-mcp-testing 발견

2. devtools-mcp-testing 스킬 로드
   → SKILL.md 로드

3. Core Testing Workflow (Phase 1-5) 실행
   → 각 Phase별 구체적 가이드 제공

4. Verification Checklist 검증
   → 7항목 모두 통과 시 "작업 완료"
```

**상세 가이드**: `.claude/skills/devtools-mcp-testing/SKILL.md`
- `references/devtools-mcp-workflow.md`: 19개 메소드 상세 레퍼런스
- `references/troubleshooting.md`: 5가지 이슈별 해결책

#### 검증 도구별 규칙
- 수정 후 즉시 테스트 수행
- **백엔드**: `curl` 도구만 사용 (또는 단독 테스트 필요 시만 사용)
- **프론트엔드**: Chrome DevTools MCP만 사용 (권장) - **필수 검증**
- **Chrome DevTools MCP 규칙** (devtools-mcp-testing 스킬에서 상세히 다룸):
  - ✅ **클릭, 텍스트 입력, 그외 등 UI와 상호작용을 하기 전에 반드시 html,xpath를 확인하는 등 실제 상호작용할 UI 정보를 알아낸 다음 상호작용 시도**
  - ✅ 타임아웃 값: **최소 5초 이상** 설정 (최대 100초까지 확대 가능)
  - ✅ **MCP 오류 대응 규칙** (devtools-mcp-testing 스킬 참조):
    - 타임아웃 오류 반복 시: 타임아웃값을 100초 이상의 최대값으로 증대
    - xpath/html을 재확인하여 올바른 선택자 검증
    - 그래도 실패하면 evaluate_script()로 JavaScript 직접 실행
    - 마지막 수단: close_page() → new_page()로 브라우저 재시작
    - 자세한 가이드: devtools-mcp-testing 스킬 → troubleshooting.md
  - ✅ 프론트엔드 테스트 우선: curl은 백엔드 단독 검증 시만 사용
  - ✅ 모든 API 기능: DevTools MCP로 검증 (클릭, 입력, 렌더링, API 호출 추적)
  - ✅ 스크린샷 기반 비교: UI/UX 검증 시 스크린샷 수집 **필수**
- 문제 발견 시 상세 브리핑 후 근본 원인 파악 (devtools-mcp-testing 스킬 Phase 4 참조)

### 3. 데이터 진실성
- 실제 데이터만 사용 (Virtual, Mock, Fake 금지)
- 모든 결과 보고/에러 추적은 로그 기반

### 4. 개발 프로세스
- 순차적 단계별 개발
- 각 단계 도구는 웹 검색 필수 → **반드시 아래 "6. 웹 검색 규칙" 준수**
- 가장 중요한 작업부터 시작
- 테스트 완료 후 사용자 승인 대기

### 5. 로깅 및 에러 처리
- 상세한 로그 작성 (에러 발생 시 즉시 추적 가능)
- 에러 발생 시 웹 검색으로 정보 수집 → **반드시 아래 "6. 웹 검색 규칙" 준수**
- 하드코딩된 예외 처리 금지
- 에러 메시지 정상 출력이 표준

### 5-A. 안드로이드 빌드 검증 (APK 컨텐츠 검증 필수)

> 본 섹션은 2026-04 세션에서 발견된 "BUILD SUCCESSFUL인데 .kt 코드가 dex에 0개 포함" 사고의 재발 방지를 위한 강제 규칙입니다. 안드로이드/Compose 모듈(`/home/ubuntu/first/android/`)을 수정하는 모든 Wave/태스크에 예외 없이 적용됩니다.

#### 🔴 핵심 원칙: "BUILD SUCCESSFUL ≠ 변경 코드 컴파일 통과"

Gradle/AGP는 `compileDebugKotlin` 태스크가 등록되지 않아도 .kt 파일을 **침묵 누락**한 채 SUCCESS로 종료합니다. 따라서 **빌드 성공 자체는 코드 반영 증거가 될 수 없습니다.**

```
❌ 잘못된 완료 선언:
  "./gradlew assembleDebug → BUILD SUCCESSFUL 떴으니 작업 완료"

✅ 올바른 완료 선언:
  1. compileDebugKotlin 태스크 등록 사전 확인
  2. clean assembleDebug 실행
  3. APK dex strings로 신규/변경 클래스 존재 검증
  4. 폰 설치 + Mobile MCP 동작 확인
  → 모두 통과 시에만 "완료"
```

#### ✅ 사전 점검 (코드 수정 전·환경 변경 후 즉시)

`AGP/Kotlin/JDK/Compose BOM` 버전이 바뀌었거나 `gradle/libs.versions.toml`·`build.gradle.kts`를 손댄 직후에는 반드시 아래를 수행:

```bash
cd /home/ubuntu/first/android
./gradlew :app:tasks --all | grep -i compileDebugKotlin
# 출력 없음 → kotlin-android plugin 누락. .kt 파일이 컴파일되지 않는 상태.
```

- AGP 8.x (현 8.7.3): `org.jetbrains.kotlin.android` plugin **적용 필수** (`libs.versions.toml [plugins]` + root/app `build.gradle.kts` 모두)
- AGP 9.0+: built-in Kotlin → 위 plugin **제거 필요**
- `kotlin.plugin.compose`는 Compose 컴파일러만 주입할 뿐 KotlinCompile task를 등록하지 않음 (단독 사용 금지)
- 상세 진단/복구 절차: `memory/android-compose-kotlin-android-plugin-requirement-and-recovery-2026-04.md`

#### ✅ Java/Kotlin jvmTarget 일치 강제 (현재 둘 다 11)

```kotlin
// app/build.gradle.kts
android {
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
}
kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_11) }
}
```

- JDK 21 환경에서 Kotlin 컴파일러는 jvmTarget 기본값을 21로 잡으려 함 → Java(11)와 불일치 시 `Inconsistent JVM-target compatibility` 에러로 빌드 실패
- 변경 시 둘을 **반드시 동시에** 수정. 한쪽만 바꾸면 컴파일 단계에서 멈춤

#### ✅ standalone JVM 테스트의 한계 인지

`kotlin-compiler-embeddable + JUnit4` 우회 테스트(memory: `android-aarch64-aapt2-broken-junit-standalone-verification-workaround.md`)는 **AAPT2 망가진 aarch64 환경의 임시 우회 수단**일 뿐입니다.

| 검증 항목 | standalone JVM | 실 APK assembleDebug |
|---------|----------------|---------------------|
| Kotlin 문법 오류 | ✅ 일부 | ✅ 전부 |
| Kotlin 2.0 실험 기능 (예: `?: run { break }` 인라인 람다) | ❌ | ✅ |
| Java/Kotlin jvmTarget 불일치 | ❌ | ✅ |
| Compose Compiler/Android 리소스 통합 | ❌ | ✅ |
| `compileDebugKotlin` 태스크 등록 누락 | ❌ | ✅ |

```
원칙: standalone JVM 테스트는 보조 수단. 모든 Wave는 실 APK 빌드 + 설치 + Mobile MCP 검증까지 가야 "완료".
```

#### ✅ 환경 변경 시 클린 빌드 + 캐시 비우기 강제

AGP/Kotlin/JDK/플러그인 버전 변경, `libs.versions.toml`·`build.gradle.kts` 수정 시:

```bash
cd /home/ubuntu/first/android
./gradlew --stop
rm -rf ~/.gradle/caches/build-cache-1 ~/.gradle/caches/transforms-* app/build .gradle
./gradlew :app:assembleDebug --no-build-cache --rerun-tasks
```

**왜 캐시를 비워야 하는가**: `~/.gradle/caches/build-cache-1/`은 외부 머신(예: RPi5)에서 만들어진 산출물도 FROM-CACHE로 복원합니다. 본 RPi에는 없는 산출물이 캐시 히트되어 "정상 빌드된 양 통과"하는 환영을 만들 수 있음 (2026-04 세션에서 포렌식으로 확인됨).

#### ✅ APK 컨텐츠 검증 (dex strings로 신규 클래스 존재 확인)

```bash
APK=/home/ubuntu/first/android/app/build/outputs/apk/debug/app-debug.apk

# 1) APK 내 dex 파일 목록
unzip -l "$APK" | grep '\.dex'

# 2) 신규 추가한 클래스/함수 이름이 dex에 들어있는지
unzip -p "$APK" classes.dex | strings | grep -i "CostScreen\|WifiPhase\|<바뀐 심볼>"
# 또는
$ANDROID_HOME/build-tools/<ver>/aapt list "$APK" | grep classes
$ANDROID_HOME/build-tools/<ver>/dexdump -l plain classes.dex | grep -i "<클래스명>"

# 3) 0건이면 → kotlin-android plugin 누락 또는 캐시 오염 의심
```

#### ✅ 외부 머신 빌드 / 사이드로드 신호 식별

폰에 설치된 APK가 본 머신에서 빌드된 것인지 확인:

```bash
# 본 머신의 debug keystore 인증서 SHA-1
keytool -list -v -keystore ~/.android/debug.keystore -storepass android -keypass android | grep SHA1

# 폰에 설치된 APK 인증서 SHA-1
adb shell pm list packages -f | grep emotionalchat   # APK 경로 확인
adb pull <APK 경로> /tmp/installed.apk
keytool -printcert -jarfile /tmp/installed.apk | grep SHA1
```

- SHA-1 불일치 → 외부 머신에서 빌드/설치된 APK. 본 세션의 변경분과 무관한 산출물일 수 있음
- 일치 확인 후에만 Mobile MCP 회귀 테스트 신뢰 가능

#### 📋 안드로이드 작업 완료 체크리스트

```
☑️ ./gradlew :app:tasks --all | grep compileDebugKotlin → 라인 1+개 출력
☑️ Java sourceCompatibility == Kotlin jvmTarget (현재 11)
☑️ AGP 8.x → kotlin-android plugin 적용 / AGP 9.0+ → 미적용
☑️ 환경 변경 시 build-cache-1 삭제 후 --no-build-cache --rerun-tasks
☑️ 빌드 로그에 Task :app:compileDebugKotlin 라인 표시
☑️ APK dex strings에 신규/변경 심볼 검출
☑️ 폰 설치 APK signing key SHA-1이 본 머신 debug keystore와 일치
☑️ Mobile MCP로 실제 화면 동작 확인 (스크린샷 증거 수집)

→ 모두 통과 = "안드로이드 작업 완료"
```

관련 메모리:
- `memory/android-compose-kotlin-android-plugin-requirement-and-recovery-2026-04.md`
- `memory/llm-pp-android-apk-content-verification-must-do-checklist-2026-04.md`
- `memory/android-aarch64-aapt2-broken-junit-standalone-verification-workaround.md`
- `memory/debian-trixie-aarch64-android-apk-build-environment-setup.md`

### 5-B. Mobile MCP / DevTools MCP 클릭 직전 좌표 재확인 강제

> 본 섹션은 2026-04 세션에서 발견된 "이전 시도의 좌표를 그대로 재사용해 빈 영역 클릭 → BT 연결 실패" 사고의 재발 방지를 위한 강제 규칙입니다. Mobile MCP(`mobile_click_on_screen_at_coordinates`) 및 Chrome DevTools MCP의 좌표 기반 클릭 전부에 적용됩니다.

#### 🔴 핵심 원칙: "좌표를 기억하지 말고, 매번 새로 측정하라"

화면은 에러 메시지 추가, 페이지 전환, 다이얼로그 출현, 스크롤, 리스트 갱신 등으로 **같은 요소의 좌표가 시도마다 바뀝니다.** 이전 성공 좌표를 재사용하면 빈 영역을 클릭하게 됩니다.

```
❌ 잘못된 방식:
  1차 시도: list_elements_on_screen → (300, 1595) 클릭 성공
  2차 시도: 좌표 (300, 1595) 그대로 재사용 또는 추정 좌표 (510, 1500) 클릭
            → 화면 갱신으로 빈 영역 클릭 → 실패

✅ 올바른 방식:
  매 클릭 직전:
    1. mobile_take_screenshot (또는 DevTools take_screenshot)
    2. mobile_list_elements_on_screen (또는 take_snapshot)
    3. 대상 요소의 fresh 좌표/UID 추출
    4. 그 좌표로 mobile_click_on_screen_at_coordinates 호출
```

#### ✅ 강제 규칙

1. **`mobile_click_on_screen_at_coordinates` 호출 직전마다 `mobile_list_elements_on_screen`으로 좌표 재확인 필수** — 예외 없음
2. 직전 클릭이 실패했거나 화면이 변경된 직후에는 `take_screenshot` + `list_elements_on_screen` **한 세트로 다시 식별**
3. 좌표를 변수/메모로 "기억"해서 재사용 금지 — 매 상호작용 직전에 fresh 측정
4. DevTools MCP의 `click(uid=...)` 사용 시에도 마찬가지로 직전 `take_snapshot`으로 UID를 다시 얻을 것 (UID는 스냅샷마다 무효화됨)

관련 메모리:
- `memory/mobile-mcp-click-coordinate-must-refresh-rule-2026-04.md`

### 6. 웹 검색 규칙 (Tavily MCP 전용)

#### 🔴 핵심 원칙: "Memory first, Tavily second, Always backup"

웹 검색이 필요한 모든 경우, 아래 3단계를 **반드시** 순서대로 따릅니다.
**이 규칙은 메인 에이전트와 서브 에이전트 모두 예외 없이 강제 적용됩니다.**

**memory 디렉토리 경로**: `/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/`

#### Step 1: memory 디렉토리 우선 확인

웹 검색 전, memory 디렉토리의 파일을 먼저 조회하여 불필요한 Tavily API 호출을 방지합니다:

```
1. Glob 도구로 memory 디렉토리의 *.md 파일 목록 확인
   → Glob(pattern="*.md", path="/home/ubuntu/.claude/projects/-home-ubuntu-first/memory")
2. 관련 파일이 있으면 Read 도구로 내용 조회
   → Read(file_path="/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/파일명.md")
3. 내용이 충분하면 → 웹 검색 불필요, 메모리 활용
4. 내용이 부족하거나 없으면 → Step 2로 진행
```

#### Step 2: Tavily MCP로만 웹 검색

메모리에 없는 경우에만 웹 검색을 수행하며, **오직 Tavily MCP만** 사용합니다:

| 사용 가능 (Tavily MCP) | 사용 금지 |
|----------------------|---------|
| ✅ `mcp__tavily__tavily_search` | ❌ Claude 기본 `WebSearch` |
| ✅ `mcp__tavily__tavily_extract` | ❌ Claude 기본 `WebFetch` |
| ✅ `mcp__tavily__tavily_crawl` | ❌ `mcp__tavily__tavily_research` (사용 금지) |
| | ❌ 기타 모든 검색 도구 |

#### Step 3: 검색 결과 즉시 memory 디렉토리에 백업

Tavily MCP로 웹 검색을 1회라도 수행한 경우, 알게된 내용을 **즉시** memory 디렉토리에 저장합니다:

```
- Write 도구로 memory 디렉토리에 .md 파일 저장
  → Write(file_path="/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/파일명.md", content="...")
- 메모리 파일 제목 규칙:
  ✅ 좋은 예: "python-asyncio-event-loop-debugging-patterns.md"
              "fastapi-websocket-connection-handling-guide.md"
              "react-18-concurrent-rendering-best-practices.md"
  ❌ 나쁜 예: "search_result.md", "web_info.md", "temp.md"
- 기술 스택/주제/상황을 조합하여 언제든 찾기 쉬운 자세한 이름으로 작성
```

#### 올바른 웹 검색 흐름 예시

```
시나리오: "FastAPI WebSocket 연결 유지 방법" 필요

memory 디렉토리 경로: /home/ubuntu/.claude/projects/-home-ubuntu-first/memory/

✅ 올바른 순서 (메모리 히트):
  1. Glob(pattern="*websocket*", path="memory 경로")
     → "fastapi-websocket-connection-handling-guide.md" 발견
  2. Read(file_path="memory 경로/fastapi-websocket-connection-handling-guide.md")
     → 관련 내용 있음 → 웹 검색 없이 메모리 활용

✅ 올바른 순서 (메모리 미스):
  1. Glob(pattern="*websocket*", path="memory 경로") → 관련 파일 없음
  2. mcp__tavily__tavily_search(query="FastAPI WebSocket keep-alive handling")
     → 검색 결과 획득
  3. Write(file_path="memory 경로/fastapi-websocket-connection-keep-alive-handling.md", content="...")
     → 즉시 메모리 백업 완료

❌ 잘못된 방식:
  - memory 디렉토리 확인 없이 바로 WebSearch/WebFetch 사용
  - memory 디렉토리 확인 없이 바로 tavily_search 사용
  - tavily 검색 후 memory 디렉토리 저장 생략
```

#### 서브 에이전트 지시사항에 반드시 포함

서브 에이전트 생성 시 웹 검색 관련 아래 지시사항을 반드시 포함합니다:

```
"웹 검색이 필요한 경우:
 memory 디렉토리 경로: /home/ubuntu/.claude/projects/-home-ubuntu-first/memory/
 1. Glob 도구로 memory 디렉토리의 관련 .md 파일 확인 + Read 도구로 내용 조회
 2. 메모리에 없을 때만 mcp__tavily__ 도구로 검색 (WebSearch/WebFetch 절대 금지)
 3. 검색 완료 즉시 Write 도구로 memory 디렉토리에 .md 파일로 백업
    (파일 제목은 기술 스택/주제 조합으로 나중에 찾기 쉬운 자세한 이름)"
```

---

## 📱 EmotionalChat 앱 사용 프로세스 및 E2E 테스트 시나리오

### 🔴 핵심 규칙
- **모든 블루투스 연결/페어링은 반드시 앱 내부 UI만 사용**
- **시스템 설정 → 블루투스 화면에서 직접 페어링 절대 금지**
- **E2E 테스트는 Mobile MCP로 스크린샷+로그 기반 검증**

### 사전 준비
| 항목 | 요구사항 |
|------|---------|
| **서버** | emotional-chat 서버 실행 중 (`python main.py`) |
| **블루투스** | 폰의 블루투스 활성화 |
| **페어링** | 폰과 서버 디바이스가 블루투스 페어링 완료 (앱 최초 실행 전, 시스템 설정에서 1회만 허용) |
| **앱 설치** | EmotionalChat APK 빌드 및 설치 완료 |

### 화면 구조 (Navigation Flow)
```
[디바이스 연결] ──연결 성공──→ [채팅] ──⚙ 탭──→ [설정]
(device_selection)              (chat)    ←뒤로──  (settings)
   시작 화면                                        Wi-Fi 기능 포함
```

### 1단계: 디바이스 연결 (DeviceSelectionScreen)

| 순서 | 사용자 행동 | 예상 결과 |
|------|-----------|----------|
| 1 | 앱 실행 | "디바이스 연결" 화면 + 블루투스 권한 요청 팝업 |
| 2 | 권한 수락 | 페어링된 디바이스 목록 표시 |
| 3 | "EmotionalChat" 디바이스 카드 탭 | "연결 중..." + 로딩 인디케이터 |
| 4 | 연결 성공 | 자동으로 채팅 화면(ChatScreen)으로 전환 |

**에러 시나리오:**
- 블루투스 OFF → "블루투스가 꺼져 있습니다 / 설정에서 블루투스를 켜주세요" 메시지
- 페어링 디바이스 없음 → "페어링된 디바이스가 없습니다. 기기 설정에서 먼저 페어링해 주세요."
- 연결 실패 → "연결에 실패했습니다. 다시 시도해 주세요." (빨간색) + 재시도 가능
- 새로고침 → 상단 우측 🔄 아이콘 탭 → 디바이스 목록 다시 로드

**UI 요소 식별 (Mobile MCP용):**
- TopAppBar 제목: "디바이스 연결"
- 새로고침 버튼: contentDescription="새로고침"
- 디바이스 카드: 블루투스 아이콘 + 이름 + MAC 주소
- 로딩: CircularProgressIndicator + "연결 중..."

### 2단계: 채팅 (ChatScreen)

| 순서 | 사용자 행동 | 예상 결과 |
|------|-----------|----------|
| 1 | 연결 성공 후 자동 진입 | 상단에 연결 상태 표시, 빈 메시지 목록 |
| 2 | 텍스트 입력 + 전송 버튼 탭 | 메시지가 목록에 추가, 서버 응답 수신 |
| 3 | 마이크 버튼 탭 | 마이크 ON/OFF 토글 (서버에 mic_control 전송) |
| 4 | ⚙ (설정 아이콘) 탭 | 설정 화면(SettingsScreen)으로 이동 |

**UI 요소 식별 (Mobile MCP용):**
- 설정 아이콘: contentDescription="설정"
- 마이크 버튼: contentDescription="마이크 끄기" 또는 "마이크 켜기"
- 텍스트 입력: placeholder="메시지를 입력하세요"
- 전송 버튼: contentDescription="전송"
- 글자 수 표시: "0 / 4000" 형식

### 3단계: 설정 - Wi-Fi 기능 (SettingsScreen)

| 순서 | 사용자 행동 | 예상 결과 |
|------|-----------|----------|
| 1 | 설정 화면 진입 | Wi-Fi 상태 카드에 현재 Wi-Fi 정보 표시 (SSID, IP, 연결 상태) |
| 2 | "Wi-Fi 스캔" 버튼 탭 | 스캔 중 로딩 표시 → 주변 네트워크 목록 표시 |
| 3 | 네트워크 카드 탭 | 비밀번호 입력 다이얼로그 표시 |
| 4 | 비밀번호 입력 + "연결" 탭 | 연결 진행 상태 실시간 표시 (scanning→connecting→authenticating→obtaining_ip→testing_internet→connected) |
| 5 | 연결 성공 | "연결 완료" 상태 + IP/인터넷 여부 표시 |
| 6 | 뒤로 가기 | 채팅 화면으로 복귀 |

**Wi-Fi 연결 진행 단계 (WifiConnectPhase):**
```
AwaitingAck → InProgress(scanning) → InProgress(connecting) → InProgress(authenticating)
→ InProgress(obtaining_ip) → InProgress(testing_internet) → Connected(ip, internet)
또는 어느 단계에서든 → Failed(errorCode, message)
```

**Wi-Fi 에러 코드 7종:**
`AUTH_FAIL`, `TIMEOUT`, `DHCP_FAIL`, `NO_INTERNET`, `AP_NOT_FOUND`, `ALREADY_CONNECTED`, `UNKNOWN`

### E2E 테스트 시나리오 (Mobile MCP)

#### TC-01: 블루투스 연결 플로우
```
1. 앱 실행 → 스크린샷 (디바이스 연결 화면)
2. 디바이스 목록에 "EmotionalChat" 확인
3. "EmotionalChat" 탭 → 스크린샷 (연결 중)
4. 연결 성공 → 스크린샷 (채팅 화면 진입 확인)
```

#### TC-02: 채팅 기본 동작
```
1. 텍스트 입력 "안녕하세요"
2. 전송 버튼 탭
3. 스크린샷 (메시지 전송 + 응답 확인)
```

#### TC-03: Wi-Fi 상태 카드 확인
```
1. 채팅 화면 → ⚙ 탭 → 설정 화면
2. Wi-Fi 상태 카드 영역 스크린샷
3. 현재 Wi-Fi SSID, IP, 연결 상태 확인
```

#### TC-04: Wi-Fi 스캔
```
1. "Wi-Fi 스캔" 버튼 탭
2. 스캔 중 로딩 스크린샷
3. 스캔 결과 네트워크 목록 스크린샷
4. 네트워크 이름, 신호 강도, 보안 여부 확인
```

#### TC-05: Wi-Fi 연결
```
1. 네트워크 카드 탭 → 비밀번호 다이얼로그 스크린샷
2. 비밀번호 입력 + "연결" 탭
3. 각 진행 단계별 스크린샷 (connecting, authenticating, ...)
4. 최종 결과 스크린샷 (Connected 또는 Failed)
```

#### TC-06: 기존 기능 회귀 테스트
```
1. 설정 화면에서 다른 설정값 변경
2. 저장 버튼 탭 → 저장 상태 확인
3. 채팅 화면으로 복귀
4. 채팅 기능 정상 동작 확인
```

---

## 🚀 Claude Code Skills 기반 개발 (병렬/서브 에이전트 중심)

### 📊 설치 현황
**27개 스킬 설치 완료** - 병렬 에이전트, TDD, 검증 기반 개발 방법론

---

### ⭐ 핵심 3가지 스킬

| 스킬 | 사용 시점 | 특징 |
|------|---------|------|
| **dispatching-parallel-agents** | 3+ 독립적 문제 | 병렬 실행 (동시 다중 에이전트) |
| **subagent-driven-development** | 단계별 순차 개발 | 순차 실행 (각 단계마다 리뷰) |
| **using-superpowers** | 모든 작업 전 | 관련 스킬 확인 (필수) |

**선택 기준**:
- **3+ 독립적 문제 + 공유 상태 없음** → `dispatching-parallel-agents` (병렬)
- **단계별 순차 + 코드 리뷰 필요** → `subagent-driven-development` (순차)

---

### 🔴 필수 규칙 3가지

**Rule 1**: 모든 작업 전 `using-superpowers` 실행 (스킬 확인 필수)

**Rule 2**: 프로덕션 코드 작성 전 반드시 계획/설계 수행 (writing-plans 스킬 참조)
- 구현 전 전략 수립
- 아키텍처/구조 설계
- 단계별 실행 계획 수립

**Rule 3**: 작업 완료 주장 전 반드시 실제 검증 수행 (증거 필수)
- 테스트 결과, 빌드 성공, UI 스크린샷, 버그 재현 등 증거 포함
- 프론트엔드: devtools-mcp-testing 스킬로 검증 필수

---

### 📋 빠른 가이드

**새 기능 개발 (백엔드)**:
```
using-superpowers → brainstorming → writing-plans
→ requesting-code-review → verification-before-completion
```

**새 기능 개발 (프론트엔드) ⭐ MUST-USE devtools-mcp-testing**:
```
using-superpowers → brainstorming → writing-plans
→ 🔴 devtools-mcp-testing (필수!) - Phase 1-5 워크플로우
→ requesting-code-review → verification-before-completion
```

**버그 수정 (3+ 독립적)**:
```
dispatching-parallel-agents (각 버그마다 에이전트)
→ systematic-debugging 또는 devtools-mcp-testing
→ verification-before-completion (모든 버그 확인)
```

**버그 수정 (의존성 있는)**:
```
subagent-driven-development (단계별 순차)
→ systematic-debugging + devtools-mcp-testing
→ verification-before-completion
```

**🔴 핵심: 프론트엔드 기능 = devtools-mcp-testing 필수**

프론트엔드/UI 기능이 조금이라도 포함되면 반드시 `devtools-mcp-testing` 스킬을 사용하세요:
- ✅ Phase 1-5 워크플로우
- ✅ 7항목 Verification Checklist
- ✅ 4가지 에러 처리 시나리오
- ✅ 5가지 이슈별 트러블슈팅

**스킬 위치**: `.claude/skills/devtools-mcp-testing/SKILL.md`

---

## 🎯 **devtools-mcp-testing 스킬** (프론트엔드 필수)

### 📍 스킬 위치
`.claude/skills/devtools-mcp-testing/SKILL.md`

### 📋 스킬 구성
1. **SKILL.md** - 핵심 가이드 (217줄)
   - Phase 1-5 워크플로우
   - 4가지 에러 처리 시나리오
   - 7항목 검증 체크리스트

2. **references/devtools-mcp-workflow.md** - 메소드 레퍼런스 (451줄)
   - 19개 DevTools MCP 메소드
   - 각 메소드 상세 설명 및 예제
   - 3가지 실전 패턴

3. **references/troubleshooting.md** - 문제 해결 (641줄)
   - 5가지 일반적 문제
   - 45개 단계별 해결책
   - 근본 원인 분석 가이드

### 🔴 **필수 사항 (MUST-DO)**

프론트엔드/UI 기능이 포함된 모든 작업:
```
✅ 반드시 devtools-mcp-testing 스킬 사용
✅ Phase 1-5 워크플로우 실행
✅ 7항목 Verification Checklist 모두 통과
✅ 오류 없을 때까지 반복 테스트
```

### 📊 검증 체크리스트
```
1. Visual Verification - 스크린샷 확인
2. No JavaScript Errors - 콘솔 에러 없음
3. API Calls Correct - API 호출 정확성
4. Data Rendering - 데이터 표시 정확성
5. User Flow Complete - 사용자 흐름 완성
6. Edge Cases Tested - 예외 상황 테스트
7. Repeated 2-3 Times - 일관된 동작
```