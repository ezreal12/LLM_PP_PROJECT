#!/bin/bash
# emotional-chat 올인원 설치 및 실행 스크립트
#
# 블루투스 환경 + Python 의존성 + 프로그램 실행을 한 번에 수행합니다.
# root 권한이 필요합니다.
#
# 사용법: sudo bash tools/setup-and-run.sh
#
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(dirname "$SCRIPT_DIR")"

echo "============================================"
echo " emotional-chat 올인원 설치 및 실행"
echo "============================================"
echo ""

# root 권한 확인
if [ "$(id -u)" -ne 0 ]; then
    echo "오류: 이 스크립트는 root 권한으로 실행해야 합니다."
    echo "   sudo bash $0"
    exit 1
fi

# ============================
# [1] 시스템 패키지 설치
# ============================
echo "[1/6] 블루투스 시스템 패키지 확인 중..."
NEED_INSTALL=0
for PKG in libbluetooth-dev bluetooth bluez python3-dev python3-pip; do
    if ! dpkg -s "$PKG" >/dev/null 2>&1; then
        NEED_INSTALL=1
        break
    fi
done
if [ "$NEED_INSTALL" -eq 1 ]; then
    echo "  설치 필요한 패키지 발견 → apt-get install 실행 중..."
    apt-get update -qq && apt-get install -y -qq libbluetooth-dev bluetooth bluez python3-dev python3-pip
else
    echo "  모든 시스템 패키지 이미 설치됨"
fi
echo ""

# ============================
# [2] RFCOMM 커널 모듈 로드
# ============================
echo "[2/6] RFCOMM 커널 모듈 확인 중..."
if ! grep -q "^rfcomm " /proc/modules 2>/dev/null; then
    modprobe rfcomm
    echo "  RFCOMM 모듈 로드 완료"
else
    echo "  RFCOMM 모듈 이미 로드됨"
fi
# 부팅 시 자동 로드 설정
if ! grep -q "^rfcomm" /etc/modules-load.d/*.conf 2>/dev/null; then
    echo "rfcomm" >> /etc/modules-load.d/bluetooth.conf
    echo "  부팅 시 자동 로드 등록"
fi
echo ""

# ============================
# [3] BlueZ SDP 호환 모드 + 서비스 시작
# ============================
echo "[3/6] BlueZ 서비스 설정 중..."
BT_SERVICE="/usr/lib/systemd/system/bluetooth.service"
if [ -f "$BT_SERVICE" ]; then
    if ! grep -q "\-\-compat" "$BT_SERVICE"; then
        sed -i 's|ExecStart=/usr/libexec/bluetooth/bluetoothd|ExecStart=/usr/libexec/bluetooth/bluetoothd --compat|' "$BT_SERVICE"
        echo "  --compat 플래그 추가"
    fi
fi
# SDP 소켓 권한 자동 설정
OVERRIDE_DIR="/etc/systemd/system/bluetooth.service.d"
mkdir -p "$OVERRIDE_DIR"
if [ ! -f "$OVERRIDE_DIR/sdp-permission.conf" ]; then
    cat > "$OVERRIDE_DIR/sdp-permission.conf" << 'UNIT'
[Service]
ExecStartPost=/bin/bash -c 'sleep 1 && chmod 666 /var/run/sdp'
UNIT
fi
systemctl daemon-reload
systemctl enable bluetooth 2>/dev/null
systemctl restart bluetooth
sleep 1
# HCI 어댑터 활성화
if ! hciconfig hci0 2>/dev/null | grep -q "UP RUNNING"; then
    hciconfig hci0 up
    echo "  HCI 어댑터 활성화"
fi
# IO Capability 설정 (NoInputNoOutput)
btmgmt power off >/dev/null 2>&1
btmgmt io-cap 3 >/dev/null 2>&1
btmgmt power on >/dev/null 2>&1
echo "  BlueZ 서비스 시작 + 자동 페어링 모드 설정 완료"
echo ""

# ============================
# [4] Python 패키지 설치 (시스템 전역)
# ============================
echo "[4/6] Python 패키지 확인 중..."
MISSING=0
python3 -c "import langmem, bluetooth, rich, langchain, openai" 2>/dev/null || MISSING=1
if [ "$MISSING" -eq 1 ]; then
    echo "  누락된 Python 패키지 발견 → pip install 실행 중..."
    # PyBluez (GitHub 소스)
    if ! python3 -c "import bluetooth" 2>/dev/null; then
        python3 -m pip install --break-system-packages git+https://github.com/pybluez/pybluez.git 2>&1 | tail -1
    fi
    # requirements.txt (PyBluez 제외)
    grep -v "pybluez" "$APP_DIR/requirements.txt" | grep -v "^#" | grep -v "^$" | while read -r pkg; do
        python3 -m pip install --break-system-packages "$pkg" 2>&1 | tail -1
    done
    echo "  Python 패키지 설치 완료"
else
    echo "  모든 Python 패키지 이미 설치됨"
fi
echo ""

# ============================
# [5] 기존 프로세스 정리
# ============================
echo "[5/6] 기존 main.py 프로세스 정리 중..."
OLD_PIDS=$(pgrep -f "python3.*main.py" 2>/dev/null || true)
if [ -n "$OLD_PIDS" ]; then
    echo "  기존 프로세스 종료: $OLD_PIDS"
    kill $OLD_PIDS 2>/dev/null || true
    sleep 1
    kill -9 $OLD_PIDS 2>/dev/null || true
else
    echo "  실행 중인 프로세스 없음"
fi
echo ""

# ============================
# [6] 프로그램 실행
# ============================
echo "[6/6] emotional-chat 프로그램 실행 중..."
echo "============================================"
echo ""
cd "$APP_DIR"
exec python3 main.py
