#!/bin/bash
# 서버 종료 후 종료코드별 복구 + 크래시 덤프 + 파일 정리

LOG_TAG="emotional-chat-recovery"
PROJECT_DIR="/home/ubuntu/first/emotional-chat"
CRASH_DIR="${PROJECT_DIR}/crash-dumps"

log_info() { logger -t "$LOG_TAG" "INFO: $1"; }
log_warn() { logger -t "$LOG_TAG" "WARN: $1"; }
log_error() { logger -t "$LOG_TAG" "ERROR: $1"; }

mkdir -p "$CRASH_DIR"

log_info "SERVICE_RESULT=$SERVICE_RESULT, EXIT_CODE=$EXIT_CODE, EXIT_STATUS=$EXIT_STATUS"

# --- 1. 종료 코드별 복구 ---
case "$SERVICE_RESULT" in
    success)
        log_info "정상 종료 — 복구 불필요"
        ;;
    exit-code)
        case "$EXIT_STATUS" in
            10)
                log_warn "블루투스 실패 (exit 10) — hci0 리셋 + bluetooth 재시작"
                hciconfig hci0 reset 2>/dev/null || true
                sleep 2
                systemctl restart bluetooth 2>/dev/null || true
                sleep 3
                echo "bt_failure" > /run/emotional-chat-last-failure
                ;;
            11)
                log_warn "BT 펌웨어 실패 (exit 11) — UART 재바인드"
                echo "serial0-0" > /sys/bus/serial/drivers/hci_uart_bcm/unbind 2>/dev/null || true
                sleep 2
                echo "serial0-0" > /sys/bus/serial/drivers/hci_uart_bcm/bind 2>/dev/null || true
                sleep 3
                systemctl restart bluetooth 2>/dev/null || true
                sleep 3
                echo "bt_firmware_failure" > /run/emotional-chat-last-failure
                ;;
            20)
                log_warn "네트워크 실패 (exit 20) — NetworkManager 재시작"
                nmcli networking off 2>/dev/null || true
                sleep 3
                nmcli networking on 2>/dev/null || true
                echo "network_failure" > /run/emotional-chat-last-failure
                ;;
            40)
                log_error "설정 오류 (exit 40) — 수동 개입 필요, 재시작 안 함"
                echo "config_error" > /run/emotional-chat-last-failure
                ;;
            *)
                log_warn "알 수 없는 종료 코드: $EXIT_STATUS"
                echo "unknown_exit_${EXIT_STATUS}" > /run/emotional-chat-last-failure
                ;;
        esac
        ;;
    watchdog)
        log_error "워치독 타임아웃 — 프로세스 행(hang)"
        echo "watchdog_timeout" > /run/emotional-chat-last-failure
        ;;
    oom-kill)
        log_error "OOM Kill — 메모리 부족으로 강제 종료"
        echo "oom_kill" > /run/emotional-chat-last-failure
        ;;
    signal)
        log_warn "시그널에 의한 종료 (EXIT_STATUS=$EXIT_STATUS)"
        ;;
    *)
        log_info "기타 종료: SERVICE_RESULT=$SERVICE_RESULT"
        ;;
esac

# --- 2. 크래시 덤프 수집 (비정상 종료 시) ---
if [ "$SERVICE_RESULT" != "success" ]; then
    TIMESTAMP=$(date +%Y%m%d_%H%M%S)
    DUMP_FILE="${CRASH_DIR}/crash_${TIMESTAMP}.log"

    log_info "크래시 덤프 수집: $DUMP_FILE"
    {
        echo "=== 크래시 덤프 ==="
        echo "시간: $(date)"
        echo "SERVICE_RESULT: $SERVICE_RESULT"
        echo "EXIT_CODE: $EXIT_CODE"
        echo "EXIT_STATUS: $EXIT_STATUS"
        echo ""
        echo "=== 시스템 상태 ==="
        echo "메모리:"; free -h
        echo ""; echo "디스크:"; df -h /
        echo ""; echo "프로세스 (상위 15):"; ps aux --sort=-%mem | head -15
        echo ""
        echo "=== 최근 로그 (50줄) ==="
        journalctl -u emotional-chat -n 50 --no-pager 2>/dev/null || true
        echo ""
        echo "=== dmesg (마지막 30줄) ==="
        dmesg | tail -30
    } > "$DUMP_FILE" 2>&1

    # 크래시 덤프 최근 10개만 보관
    ls -t "${CRASH_DIR}"/crash_*.log 2>/dev/null | tail -n +11 | xargs rm -f 2>/dev/null || true
fi

# --- 3. 임시 파일 정리 ---
rm -rf /tmp/emotional-chat-* /tmp/tts_cache_* 2>/dev/null || true

# --- 4. WAV 파일 7일 초과 삭제 ---
find "${PROJECT_DIR}/data" -name "*.wav" -mtime +7 -delete 2>/dev/null || true

# --- 5. 로그 파일 권한 복원 ---
chown -R ubuntu:ubuntu "${PROJECT_DIR}/logs" 2>/dev/null || true

# --- 6. BT 어댑터 상태 확인 (다음 시작 준비) ---
if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
    log_info "BT 어댑터 리셋 (다음 시작 준비)"
    hciconfig hci0 reset 2>/dev/null || true
fi

log_info "복구/정리 작업 완료"
exit 0
