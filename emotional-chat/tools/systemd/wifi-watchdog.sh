#!/bin/bash
# WiFi 연결 감시 및 복구

LOG_TAG="wifi-watchdog"

# 게이트웨이 주소 자동 감지
GATEWAY=$(ip route | awk '/default/ {print $3}' | head -1)
if [ -z "$GATEWAY" ]; then
    logger -t "$LOG_TAG" "기본 게이트웨이 없음 — WiFi 미연결 상태"
    # NetworkManager가 자동 재연결 시도하므로 여기서는 개입 최소화
    exit 0
fi

# 게이트웨이 핑 테스트
if ! ping -c 2 -W 5 "$GATEWAY" > /dev/null 2>&1; then
    logger -t "$LOG_TAG" "WiFi 연결 끊김 감지 (게이트웨이: $GATEWAY)"

    # 1차: nmcli 인터페이스 재활성화
    logger -t "$LOG_TAG" "복구 1차: nmcli networking 재시작"
    nmcli networking off 2>/dev/null || true
    sleep 3
    nmcli networking on 2>/dev/null || true
    sleep 10

    # 2차: 여전히 안 되면 NetworkManager 재시작
    if ! ping -c 2 -W 5 "$GATEWAY" > /dev/null 2>&1; then
        logger -t "$LOG_TAG" "복구 2차: NetworkManager 재시작"
        systemctl restart NetworkManager 2>/dev/null || true
        sleep 15
    fi

    # 3차: wlan0 인터페이스 리셋
    if ! ping -c 2 -W 5 "$GATEWAY" > /dev/null 2>&1; then
        logger -t "$LOG_TAG" "복구 3차: wlan0 인터페이스 리셋"
        ip link set wlan0 down 2>/dev/null || true
        sleep 3
        ip link set wlan0 up 2>/dev/null || true
        sleep 15
    fi

    # 최종 결과
    if ping -c 2 -W 5 "$GATEWAY" > /dev/null 2>&1; then
        logger -t "$LOG_TAG" "WiFi 복구 성공"
    else
        logger -t "$LOG_TAG" "WiFi 복구 실패 — 다음 주기에 재시도"
    fi
fi
