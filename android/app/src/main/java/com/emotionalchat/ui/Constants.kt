package com.emotionalchat.ui

/**
 * UI 및 애플리케이션 전역 상수 정의.
 *
 * 모든 매직 넘버를 의미 있는 상수로 정의하여 코드 가독성과 유지보수성을 향상시킵니다.
 * 상수는 의미에 따라 카테고리별로 구분됩니다.
 */

// ============================================================
// 메시지 및 텍스트 관련 상수
// ============================================================

/** 채팅 메시지 최대 길이 (문자) */
const val MESSAGE_MAX_LENGTH = 4000

/**
 * 메시지 길이 경고 임계값 (문자)
 * 최대 길이의 90%에 도달하면 사용자에게 경고를 표시합니다.
 * 계산: 4000 * 0.9 = 3600
 */
const val MESSAGE_WARNING_THRESHOLD = 3600

/**
 * 메시지 길이 경고 임계값 (퍼센트)
 * MESSAGE_WARNING_THRESHOLD = MESSAGE_MAX_LENGTH * (MESSAGE_WARNING_THRESHOLD_PERCENT / 100)
 */
const val MESSAGE_WARNING_THRESHOLD_PERCENT = 90

// ============================================================
// 타임아웃 및 지연 시간 (밀리초)
// ============================================================

/** 블루투스 수신 타임아웃 (120초) */
const val BT_READ_TIMEOUT_MS = 120000L

/** 블루투스 초기화 타임아웃 (15초) - RPi 재연결 처리 시간 고려 */
const val BT_INIT_TIMEOUT_MS = 15000L

/** 블루투스 전송 타임아웃 (5초) */
const val BT_SEND_TIMEOUT_MS = 5000L

/** Secure RFCOMM connect() 타임아웃 (12초) — T-A-01 */
const val BT_CONNECT_TIMEOUT_MS = 12_000L

/** Insecure RFCOMM connect() 타임아웃 (8초) — T-A-01 */
const val BT_CONNECT_INSECURE_TIMEOUT_MS = 8_000L

/** Reflection RFCOMM connect() 채널당 타임아웃 (4초) — T-A-01 */
const val BT_CONNECT_REFLECTION_TIMEOUT_MS = 4_000L

/** 메시지 재전송 사이 대기 시간 (100ms) - 네트워크 안정화 */
const val RESEND_DELAY_MS = 100L

/** 재연결 하트비트 간격 (5초) - 수신 루프 활성 상태 확인 */
const val HEARTBEAT_INTERVAL_MS = 5000L

// ============================================================
// 재연결 관련 상수
// ============================================================

/** 지수 백오프 기본 지연 (2초)
 * 재연결 시도마다 지수적으로 증가: 2초 -> 4초 -> 8초 -> 16초 -> 최대 30초
 */
const val RECONNECTION_BASE_DELAY_MS = 2000L

/** 재연결 최대 지연 (30초) */
const val RECONNECTION_MAX_DELAY_MS = 30000L

/** 최대 재시도 횟수 */
const val MAX_RETRIES = 10

// ============================================================
// Bluetooth 관련 상수
// ============================================================

/** Bluetooth SPP (Serial Port Profile) UUID */
const val BT_SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"

/** Bluetooth 메시지 최대 크기 (바이트) */
const val BT_MAX_MESSAGE_SIZE = 32768

// ============================================================
// 큐 및 버퍼 관련 상수
// ============================================================

/** 펜딩 메시지 큐 최대 크기 (메시지 개수) */
const val PENDING_MESSAGE_QUEUE_MAX_SIZE = 100

// ============================================================
// 앱 설정 기본값 (LLM, TTS, STT)
// ============================================================

/** LLM 기본 최대 토큰 수 */
const val DEFAULT_LLM_MAX_TOKENS = 65536

/** STT 기본 침묵 임계값 (밀리초) */
const val DEFAULT_STT_SILENCE_THRESHOLD_MS = 800

/** 사전 대화 기본 최소 지연 (초) */
const val DEFAULT_PROACTIVE_TALK_MIN_DELAY = 30
