# Android App E2E Verification Plan

> **For Claude:** REQUIRED SUB-SKILL: Use verification-before-completion + systematic-debugging

**Goal:** 4개 서브팀이 병렬 개발한 Android 앱이 실제 디바이스에서 오류 없이 동작하는지 검증한다.

**Architecture:** APK 빌드 → 디바이스 설치 → 화면별 UI/기능 검증 → 로그 분석 → 스크린샷 증거 수집

**Device:** Android device (Android 16) - model/serial redacted

---

## Phase 1: Build & Install
- Task 1: Debug APK 빌드 (assembleDebug)
- Task 2: 디바이스에 APK 설치
- Task 3: 앱 실행 + 크래시 없음 확인

## Phase 2: Chat Screen 검증
- Task 4: 채팅 화면 렌더링 확인 (스크린샷)
- Task 5: ConnectionStatus 컴포넌트 표시 확인
- Task 6: 텍스트 입력 + 전송 버튼 동작 확인
- Task 7: logcat 에러 로그 확인

## Phase 3: Settings Screen 검증
- Task 8: 설정 화면 네비게이션 확인
- Task 9: 4개 섹션 (네트워크/캐릭터/API/대화) 렌더링 확인 (스크린샷)
- Task 10: 텍스트 입력 필드 + 슬라이더/스위치 동작 확인
- Task 11: logcat 에러 로그 확인

## Phase 4: Navigation + Integration
- Task 12: Chat ↔ Settings 화면 전환 확인
- Task 13: 전체 logcat 최종 확인 - 예외/크래시 없음

## 검증-디버깅-검증 패턴
오류 발견 시:
1. systematic-debugging Phase 1: 로그/스크린샷으로 근본 원인 파악
2. 서브에이전트로 수정
3. 재빌드 + 재설치 + 재검증
