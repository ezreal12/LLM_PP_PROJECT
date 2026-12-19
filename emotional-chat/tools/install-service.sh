#!/bin/bash
# Emotional Chat - systemd 서비스 설치 스크립트
#
# 사용법: sudo bash tools/install-service.sh
#
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_FILE="$SCRIPT_DIR/emotional-chat.service"

if [ ! -f "$SERVICE_FILE" ]; then
    echo "오류: $SERVICE_FILE 파일을 찾을 수 없습니다."
    exit 1
fi

echo "systemd 서비스 파일 복사 중..."
sudo cp "$SERVICE_FILE" /etc/systemd/system/emotional-chat.service

echo "systemd 데몬 리로드 중..."
sudo systemctl daemon-reload

echo "서비스 활성화 중 (부팅 시 자동 시작)..."
sudo systemctl enable emotional-chat.service

echo ""
echo "=== 설치 완료 ==="
echo "서비스 시작: sudo systemctl start emotional-chat"
echo "서비스 상태: sudo systemctl status emotional-chat"
echo "서비스 중지: sudo systemctl stop emotional-chat"
echo "로그 확인:   journalctl -u emotional-chat -f"
