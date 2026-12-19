#!/usr/bin/env bash
# BCM4345C0 블루투스 펌웨어 설치 스크립트 (RPi4 + DietPi)
# 사용법: sudo bash tools/install_bluetooth_firmware.sh
set -euo pipefail

FIRMWARE_DIR="/lib/firmware/brcm"
FIRMWARE_FILE="BCM4345C0.hcd"
FIRMWARE_SYMLINK="BCM4345C0.raspberrypi,4-model-b.hcd"
FIRMWARE_URL="https://raw.githubusercontent.com/RPi-Distro/bluez-firmware/bookworm/debian/firmware/broadcom/BCM4345C0.hcd"
EXPECTED_MIN_SIZE=50000
UNBIND_PATH="/sys/bus/serial/drivers/hci_uart_bcm"

echo "=== BCM4345C0 블루투스 펌웨어 설치 ==="

# root 권한 확인
if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: root 권한으로 실행하세요: sudo $0"
    exit 1
fi

# 1. 펌웨어 디렉토리 확인
mkdir -p "$FIRMWARE_DIR"

# 2. 펌웨어 다운로드
if [ -f "$FIRMWARE_DIR/$FIRMWARE_FILE" ] && [ "$(stat -c%s "$FIRMWARE_DIR/$FIRMWARE_FILE")" -ge "$EXPECTED_MIN_SIZE" ]; then
    echo "INFO: 유효한 펌웨어 파일이 이미 존재합니다 ($(stat -c%s "$FIRMWARE_DIR/$FIRMWARE_FILE") bytes)"
else
    echo "INFO: 펌웨어 다운로드 중..."
    curl -sL -o "$FIRMWARE_DIR/$FIRMWARE_FILE" "$FIRMWARE_URL"
    SIZE=$(stat -c%s "$FIRMWARE_DIR/$FIRMWARE_FILE")
    if [ "$SIZE" -lt "$EXPECTED_MIN_SIZE" ]; then
        echo "FAIL: 다운로드된 파일이 너무 작습니다 (${SIZE} bytes). URL 확인 필요."
        rm -f "$FIRMWARE_DIR/$FIRMWARE_FILE"
        exit 1
    fi
    echo "OK: 펌웨어 다운로드 완료 (${SIZE} bytes)"
fi

# 3. 심링크 생성
ln -sf "$FIRMWARE_DIR/$FIRMWARE_FILE" "$FIRMWARE_DIR/$FIRMWARE_SYMLINK"
echo "OK: 심링크 생성: $FIRMWARE_SYMLINK -> $FIRMWARE_FILE"

# 4. HCI UART 디바이스 리바인드 (펌웨어 재로드)
echo "INFO: HCI UART 디바이스 리바인드 (펌웨어 재로드)..."
if [ -d "$UNBIND_PATH" ]; then
    echo "serial0-0" > "$UNBIND_PATH/unbind" 2>/dev/null || true
    sleep 2
    echo "serial0-0" > "$UNBIND_PATH/bind" 2>/dev/null || true
    sleep 3
    echo "OK: HCI UART 리바인드 완료"
else
    echo "WARN: HCI UART 드라이버 경로 없음. 리부트 필요할 수 있음."
fi

# 5. bluetooth 서비스 재시작
systemctl restart bluetooth 2>/dev/null || true
sleep 2

# 6. 검증
echo "=== 검증 ==="
ADDR=$(hciconfig hci0 2>/dev/null | grep -oP 'BD Address: \K[0-9A-Fa-f:]{17}' || echo "UNKNOWN")
VERSION=$(hciconfig hci0 version 2>/dev/null | grep -oP 'HCI Version: \K[0-9.]+' || echo "UNKNOWN")

echo "BD Address: $ADDR"
echo "HCI Version: $VERSION"

if [ "$ADDR" = "AA:AA:AA:AA:AA:AA" ]; then
    echo "FAIL: 더미 MAC 감지. 리부트 후 재시도: sudo reboot"
    exit 1
fi

if [ "$ADDR" = "UNKNOWN" ]; then
    echo "FAIL: hci0 어댑터를 찾을 수 없습니다."
    exit 1
fi

echo "SUCCESS: 펌웨어 설치 완료. 실제 MAC: $ADDR, HCI Version: $VERSION"
