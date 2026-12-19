#!/bin/bash
# 서버 시작 전 환경 검증
set -e

LOG_TAG="emotional-chat-prestart"

log_info() { logger -t "$LOG_TAG" "INFO: $1"; echo "[PRE-START] $1"; }
log_warn() { logger -t "$LOG_TAG" "WARN: $1"; echo "[PRE-START WARN] $1" >&2; }
log_error() { logger -t "$LOG_TAG" "ERROR: $1"; echo "[PRE-START ERROR] $1" >&2; }

# 1. 이전 종료 원인에 따른 추가 복구
STATE_FILE="/run/emotional-chat-last-failure"
if [ -f "$STATE_FILE" ]; then
    LAST_FAILURE=$(cat "$STATE_FILE")
    log_info "이전 종료 원인: $LAST_FAILURE"
    case "$LAST_FAILURE" in
        bt_failure|bt_firmware_failure)
            if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
                log_info "BT 복구 대기: bluetooth 서비스 재시작"
                systemctl restart bluetooth 2>/dev/null || true
                sleep 5
            fi
            ;;
        network_failure)
            RETRY=0
            while ! ping -c 1 -W 3 8.8.8.8 > /dev/null 2>&1; do
                RETRY=$((RETRY + 1))
                if [ $RETRY -ge 5 ]; then
                    log_warn "네트워크 복구 실패 — 네트워크 없이 시작"
                    break
                fi
                log_info "네트워크 복구 대기... ($RETRY/5)"
                sleep 5
            done
            ;;
    esac
    rm -f "$STATE_FILE"
fi

# 2. BT hci0 상태 확인
log_info "블루투스 상태 확인 중..."
if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
    log_info "블루투스 어댑터 활성화 시도"
    hciconfig hci0 up 2>/dev/null || {
        log_warn "hci0 up 실패, bluetooth 서비스 재시작"
        systemctl restart bluetooth 2>/dev/null || true
        sleep 3
        hciconfig hci0 up 2>/dev/null || log_warn "hci0 활성화 실패 — 서버가 재시도할 것"
    }
    sleep 2
fi

# 3. 디스크 공간 확인
DISK_USAGE=$(df / | tail -1 | awk '{print $5}' | tr -d '%')
if [ "$DISK_USAGE" -gt 90 ]; then
    log_warn "디스크 사용률 ${DISK_USAGE}% — 로그 정리"
    find /home/ubuntu/first/emotional-chat/logs -name "*.log.*" -mtime +7 -delete 2>/dev/null || true
    find /home/ubuntu/first/emotional-chat/crash-dumps -name "crash_*.log" -mtime +7 -delete 2>/dev/null || true
    find /home/ubuntu/first/emotional-chat/data -name "*.wav" -mtime +3 -delete 2>/dev/null || true
fi

# 4. 이전 프로세스 잔여물 정리
pkill -f "python3.*emotional-chat.*main.py" 2>/dev/null || true

# 5. 임시 파일 정리
rm -rf /tmp/emotional-chat-* /tmp/tts_cache_* 2>/dev/null || true

# 6. 로그 디렉토리 권한 복원
LOG_DIR="/home/ubuntu/first/emotional-chat/logs"
mkdir -p "$LOG_DIR"
chown -R ubuntu:ubuntu "$LOG_DIR" 2>/dev/null || true

# 7. crash-dumps 디렉토리 보장
mkdir -p /home/ubuntu/first/emotional-chat/crash-dumps

log_info "환경 검증 완료 — 서버 시작 준비됨"
exit 0
