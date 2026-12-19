#!/bin/bash
# emotional-chat 런처 스크립트
#
# sudoers.d가 설정되지 않은 환경에서 사용합니다.
# sudo로 블루투스 환경을 준비한 후 Python 프로그램을 실행합니다.
#
# 사용법: bash tools/start.sh
#
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(dirname "$SCRIPT_DIR")"

echo "=== 블루투스 환경 준비 중 ==="

# RFCOMM 커널 모듈 로드
if ! grep -q "^rfcomm " /proc/modules 2>/dev/null; then
    echo "  RFCOMM 모듈 로드 중..."
    sudo modprobe rfcomm
    echo "  OK"
else
    echo "  RFCOMM 모듈: 이미 로드됨"
fi

# BlueZ 데몬 시작
if ! systemctl is-active --quiet bluetooth 2>/dev/null; then
    echo "  BlueZ 데몬 시작 중..."
    sudo systemctl start bluetooth
    sleep 1
    echo "  OK"
else
    echo "  BlueZ 데몬: 이미 실행 중"
fi

# HCI 어댑터 활성화
if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
    echo "  HCI 어댑터 활성화 중..."
    sudo hciconfig hci0 up
    echo "  OK"
else
    echo "  HCI 어댑터: 이미 활성"
fi

echo "=== 블루투스 환경 준비 완료 ==="
echo ""

# Python 프로그램 실행 (root 권한 필요: BT/WiFi 제어)
cd "$APP_DIR"
exec sudo python3 main.py
