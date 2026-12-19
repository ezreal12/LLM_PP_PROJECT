#!/bin/bash
# 블루투스 서비스 건강 상태 확인 및 복구

LOG_TAG="bt-recovery"

# 1. hci0 인터페이스 확인
if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
    logger -t "$LOG_TAG" "hci0 다운 감지, 복구 시도"

    # 펌웨어 확인 (BD Address가 더미 MAC이면 펌웨어 실패)
    BD_ADDR=$(hciconfig hci0 2>/dev/null | grep "BD Address" | awk '{print $3}')
    if [ "$BD_ADDR" = "AA:AA:AA:AA:AA:AA" ] || [ -z "$BD_ADDR" ]; then
        logger -t "$LOG_TAG" "펌웨어 로드 실패 감지, HCI UART 재바인드"
        echo "serial0-0" > /sys/bus/serial/drivers/hci_uart_bcm/unbind 2>/dev/null || true
        sleep 2
        echo "serial0-0" > /sys/bus/serial/drivers/hci_uart_bcm/bind 2>/dev/null || true
        sleep 3
    fi

    # bluetooth 서비스 재시작
    systemctl restart bluetooth 2>/dev/null || true
    sleep 3

    # 결과 확인
    if hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
        logger -t "$LOG_TAG" "hci0 복구 성공"
    else
        logger -t "$LOG_TAG" "hci0 복구 실패, hci0 강제 UP"
        hciconfig hci0 up 2>/dev/null || true
    fi
fi

# 2. bluetoothd D-Bus 응답성 확인
if ! busctl status org.bluez > /dev/null 2>&1; then
    logger -t "$LOG_TAG" "bluetoothd D-Bus 응답 없음, 서비스 재시작"
    systemctl restart bluetooth 2>/dev/null || true
    sleep 3
fi

# 3. emotional-chat 서비스 상태 확인
if ! systemctl is-active --quiet emotional-chat 2>/dev/null; then
    if systemctl is-enabled --quiet emotional-chat 2>/dev/null; then
        logger -t "$LOG_TAG" "emotional-chat 서비스 비활성, 시작 시도"
        systemctl start emotional-chat 2>/dev/null || true
    fi
fi
