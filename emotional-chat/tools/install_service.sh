#!/bin/bash
# emotional-chat 서비스 전체 설치 스크립트
# 사용법: sudo bash tools/install_service.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYSTEMD_DIR="${SCRIPT_DIR}/systemd"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=== EmotionalChat 서비스 설치 ==="
echo "프로젝트: $PROJECT_DIR"
echo ""

# 0. root 권한 확인
if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: root 권한이 필요합니다. sudo bash $0 으로 실행하세요."
    exit 1
fi

# 1. 셸 스크립트 설치 (/usr/local/bin/)
echo "[1/8] 셸 스크립트 설치..."
for script in emotional-chat-prestart.sh emotional-chat-recovery.sh \
              bluetooth-recovery.sh wifi-watchdog.sh; do
    cp "${SYSTEMD_DIR}/${script}" /usr/local/bin/
    chmod +x "/usr/local/bin/${script}"
    echo "  → /usr/local/bin/${script}"
done

# 2. systemd 유닛 파일 설치 (/etc/systemd/system/)
echo "[2/8] systemd 유닛 파일 설치..."
for unit in emotional-chat.service emotional-chat-restart.service \
            emotional-chat-restart.timer bluetooth-recovery.service \
            bluetooth-recovery.timer wifi-watchdog.service wifi-watchdog.timer; do
    cp "${SYSTEMD_DIR}/${unit}" /etc/systemd/system/
    echo "  → /etc/systemd/system/${unit}"
done

# 3. 하드웨어 워치독 설정
echo "[3/8] 하드웨어 워치독 설정..."
mkdir -p /etc/systemd/system.conf.d
cp "${SYSTEMD_DIR}/system.conf.d-watchdog.conf" /etc/systemd/system.conf.d/watchdog.conf
echo "  → /etc/systemd/system.conf.d/watchdog.conf"

# 4. journald 로그 설정
echo "[4/8] journald 로그 설정..."
mkdir -p /etc/systemd/journald.conf.d
cp "${SYSTEMD_DIR}/journald.conf.d-emotional-chat.conf" /etc/systemd/journald.conf.d/emotional-chat.conf
echo "  → /etc/systemd/journald.conf.d/emotional-chat.conf"

# 5. 디렉토리 생성
echo "[5/8] 디렉토리 생성..."
mkdir -p "${PROJECT_DIR}/crash-dumps"
mkdir -p "${PROJECT_DIR}/logs"
chown -R ubuntu:ubuntu "${PROJECT_DIR}/crash-dumps" "${PROJECT_DIR}/logs"

# 6. NetworkManager WiFi 무한 재시도 설정
echo "[6/8] NetworkManager WiFi 설정..."
WIFI_CON=$(nmcli -t -f NAME,TYPE con show 2>/dev/null | grep wifi | head -1 | cut -d: -f1)
if [ -n "$WIFI_CON" ]; then
    nmcli connection modify "$WIFI_CON" connection.autoconnect-retries 0 2>/dev/null || true
    echo "  → WiFi '$WIFI_CON' autoconnect-retries=0 (무한 재시도)"
else
    echo "  → WiFi 연결 없음 (건너뜀)"
fi

# 7. systemd 리로드 및 적용
echo "[7/8] systemd 설정 적용..."
systemctl daemon-reload
echo "  → daemon-reload 완료"

# HW 워치독 활성화 (재부팅 없이)
systemctl daemon-reexec 2>/dev/null || true
echo "  → daemon-reexec 완료 (HW 워치독 활성화)"

# journald 재시작
systemctl restart systemd-journald
echo "  → journald 재시작 완료"

# 8. 서비스 활성화 및 시작
echo "[8/8] 서비스 활성화..."

# 기존 서비스 중지 (있으면)
systemctl stop emotional-chat.service 2>/dev/null || true

# 서비스 enable
systemctl enable emotional-chat.service
systemctl enable bluetooth-recovery.timer
systemctl enable wifi-watchdog.timer
systemctl enable emotional-chat-restart.timer
echo "  → 4개 유닛 enable 완료"

# 타이머 시작
systemctl start bluetooth-recovery.timer
systemctl start wifi-watchdog.timer
systemctl start emotional-chat-restart.timer
echo "  → 3개 타이머 시작 완료"

# 메인 서비스 시작
systemctl start emotional-chat.service
echo "  → emotional-chat 서비스 시작"

# === 설치 결과 요약 ===
echo ""
echo "========================================="
echo "  설치 완료!"
echo "========================================="
echo ""
echo "서비스 상태:"
systemctl is-active emotional-chat.service && echo "  emotional-chat: ACTIVE" || echo "  emotional-chat: INACTIVE"
echo ""
echo "타이머 상태:"
systemctl is-active bluetooth-recovery.timer && echo "  bluetooth-recovery: ACTIVE" || echo "  bluetooth-recovery: INACTIVE"
systemctl is-active wifi-watchdog.timer && echo "  wifi-watchdog: ACTIVE" || echo "  wifi-watchdog: INACTIVE"
systemctl is-active emotional-chat-restart.timer && echo "  restart-timer: ACTIVE" || echo "  restart-timer: INACTIVE"
echo ""
echo "HW 워치독:"
systemctl show -p RuntimeWatchdogUSec --value 2>/dev/null || echo "  확인 불가"
echo ""
echo "유용한 명령어:"
echo "  sudo systemctl status emotional-chat    # 상태 확인"
echo "  sudo journalctl -u emotional-chat -f    # 실시간 로그"
echo "  sudo systemctl restart emotional-chat   # 재시작"
echo "  sudo systemctl stop emotional-chat      # 중지"
echo ""
