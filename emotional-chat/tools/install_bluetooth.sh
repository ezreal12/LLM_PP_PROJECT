#!/bin/bash
set -e

echo "============================================"
echo " 블루투스 의존성 올인원 설치 스크립트"
echo "============================================"
echo ""

# [1단계] root 권한 확인
echo "[1/8] root 권한 확인 중..."
if [ "$(id -u)" -ne 0 ]; then
    echo "❌ 오류: 이 스크립트는 root 권한으로 실행해야 합니다."
    echo "   다음 명령어로 다시 실행하세요: sudo bash $0"
    exit 1
fi
echo "✅ root 권한 확인 완료."
echo ""

# [2단계] 시스템 패키지 설치
echo "[2/8] 블루투스 관련 시스템 패키지 설치 중..."
echo "   → libbluetooth-dev, bluetooth, bluez, python3-dev, python3-pip"
apt-get update && apt-get install -y libbluetooth-dev bluetooth bluez python3-dev python3-pip
if [ $? -ne 0 ]; then
    echo "❌ 오류: 시스템 패키지 설치에 실패했습니다."
    echo "   네트워크 연결 및 apt 소스를 확인하세요."
    exit 1
fi
echo "✅ 시스템 패키지 설치 완료."
echo ""

# [3단계] RFCOMM 커널 모듈 로드
echo "[3/8] RFCOMM 커널 모듈 로드 중..."
modprobe rfcomm
if [ $? -ne 0 ]; then
    echo "❌ 오류: RFCOMM 커널 모듈 로드에 실패했습니다."
    echo "   커널에 rfcomm 모듈이 포함되어 있는지 확인하세요."
    exit 1
fi
# 부팅 시 자동 로드 설정
if ! grep -q "^rfcomm" /etc/modules-load.d/*.conf 2>/dev/null; then
    echo "rfcomm" >> /etc/modules-load.d/bluetooth.conf
    echo "   → /etc/modules-load.d/bluetooth.conf에 자동 로드 등록"
fi
echo "✅ RFCOMM 커널 모듈 로드 완료."
echo ""

# [4단계] BlueZ SDP 호환 모드 설정 (advertise_service 지원)
echo "[4/8] BlueZ SDP 호환 모드 설정 중..."
BT_SERVICE="/usr/lib/systemd/system/bluetooth.service"
if [ -f "$BT_SERVICE" ]; then
    if ! grep -q "\-\-compat" "$BT_SERVICE"; then
        sed -i 's|ExecStart=/usr/libexec/bluetooth/bluetoothd|ExecStart=/usr/libexec/bluetooth/bluetoothd --compat|' "$BT_SERVICE"
        echo "   → bluetoothd에 --compat 플래그 추가"
    else
        echo "   → --compat 플래그 이미 설정됨"
    fi
fi
echo "✅ SDP 호환 모드 설정 완료."
echo ""

# [5단계] 블루투스 서비스 활성화 및 재시작
echo "[5/8] 블루투스 서비스 활성화 및 재시작 중..."
systemctl daemon-reload
systemctl enable bluetooth
systemctl restart bluetooth
if [ $? -ne 0 ]; then
    echo "❌ 오류: 블루투스 서비스 재시작에 실패했습니다."
    echo "   systemctl status bluetooth 로 상태를 확인하세요."
    exit 1
fi
echo "✅ 블루투스 서비스 활성화 및 재시작 완료."
echo ""

# [5.5단계] 기존 main.py 프로세스 정리
echo "[5.5/8] 기존 main.py 프로세스 정리 중..."
ACTUAL_USER="${SUDO_USER:-$USER}"
if [ -n "$ACTUAL_USER" ] && [ "$ACTUAL_USER" != "root" ]; then
    OLD_PIDS=$(pgrep -u "$ACTUAL_USER" -f "python3 main.py" 2>/dev/null || true)
    if [ -n "$OLD_PIDS" ]; then
        echo "   → 기존 main.py 프로세스 발견: $OLD_PIDS"
        kill $OLD_PIDS 2>/dev/null || true
        sleep 1
        kill -9 $OLD_PIDS 2>/dev/null || true
        echo "   → 기존 프로세스 종료 완료"
    else
        echo "   → 실행 중인 main.py 프로세스 없음"
    fi
fi
echo "✅ 프로세스 정리 완료."
echo ""

# [5.6단계] IO Capability를 NoInputNoOutput으로 설정 (PIN 없이 자동 페어링)
echo "[5.6/8] IO Capability 설정 중 (NoInputNoOutput)..."
sleep 1
btmgmt power off 2>&1 | while read -r line; do echo "   → btmgmt: $line"; done
btmgmt io-cap 3 2>&1 | while read -r line; do echo "   → btmgmt: $line"; done
btmgmt power on 2>&1 | while read -r line; do echo "   → btmgmt: $line"; done
echo "   → io-cap 3 (NoInputNoOutput) 설정 완료"
# 기존 페어링 정보 제거 (이전 실패한 페어링이 캐시되어 문제를 일으킬 수 있음)
echo "   → 기존 페어링 캐시 정리 중..."
for DEV in $(bluetoothctl devices Paired 2>/dev/null | awk '{print $2}'); do
    bluetoothctl remove "$DEV" 2>/dev/null
    echo "   → 기존 페어링 제거: $DEV"
done
echo "✅ 자동 페어링 모드 설정 완료."
echo ""

# [6단계] SDP 소켓 권한 및 사용자 그룹 설정
echo "[6/8] SDP 소켓 권한 및 사용자 그룹 설정 중..."
# bluetooth + systemd-journal 그룹에 실행 사용자 추가
if [ -n "$ACTUAL_USER" ] && [ "$ACTUAL_USER" != "root" ]; then
    for GRP in bluetooth systemd-journal; do
        if ! id -nG "$ACTUAL_USER" | grep -qw "$GRP"; then
            usermod -aG "$GRP" "$ACTUAL_USER"
            echo "   → 사용자 '$ACTUAL_USER'를 $GRP 그룹에 추가"
        else
            echo "   → 사용자 '$ACTUAL_USER'는 이미 $GRP 그룹 멤버"
        fi
    done
fi
# SDP 소켓 권한 변경 (bluetoothd --compat 모드에서 생성됨)
sleep 1
if [ -S /var/run/sdp ]; then
    chmod 666 /var/run/sdp
    echo "   → /var/run/sdp 소켓 권한 변경 (666)"
fi
# 재부팅 후에도 SDP 소켓 권한이 유지되도록 systemd override 설정
OVERRIDE_DIR="/etc/systemd/system/bluetooth.service.d"
mkdir -p "$OVERRIDE_DIR"
cat > "$OVERRIDE_DIR/sdp-permission.conf" << 'UNIT'
[Service]
ExecStartPost=/bin/bash -c 'sleep 1 && chmod 666 /var/run/sdp'
UNIT
systemctl daemon-reload
echo "   → 재부팅 후에도 SDP 소켓 권한 자동 설정 (systemd override)"
echo "✅ SDP 소켓 권한 설정 완료."
echo ""

# [7단계] PyBluez Python 패키지 설치
echo "[7/8] PyBluez Python 패키지 설치 중 (GitHub 소스)..."
python3 -m pip install git+https://github.com/pybluez/pybluez.git --break-system-packages --force-reinstall
if [ $? -ne 0 ]; then
    echo "❌ 오류: PyBluez 설치에 실패했습니다."
    echo "   pip 및 python3-dev 패키지 설치 상태를 확인하세요."
    exit 1
fi
echo "✅ PyBluez 설치 완료."
echo ""

# [8단계] 설치 검증 (RFCOMM 소켓 생성 테스트 포함)
echo "[8/8] 설치 검증 중..."
python3 -c "
import bluetooth
print('  bluetooth 모듈 import: OK')
import socket
s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
s.close()
print('  RFCOMM 소켓 생성: OK')
print('OK')
"
if [ $? -ne 0 ]; then
    echo "❌ 오류: 설치 검증에 실패했습니다."
    echo "   RFCOMM 커널 모듈 및 PyBluez 설치 상태를 확인하세요."
    exit 1
fi
echo "✅ 설치 검증 완료 — bluetooth 모듈 import 및 RFCOMM 소켓 생성 확인."
echo ""

# [9단계] sudoers.d 설정 (Python에서 BT/Wi-Fi 관련 명령을 패스워드 없이 실행 가능하도록)
echo "[9/9] sudoers.d 설정 중 (BT/Wi-Fi 명령 패스워드 없이 실행 허용)..."
ACTUAL_USER="${SUDO_USER:-$USER}"
if [ -n "$ACTUAL_USER" ] && [ "$ACTUAL_USER" != "root" ]; then
    SUDOERS_FILE="/etc/sudoers.d/emotional-chat"
    cat > "$SUDOERS_FILE" << SUDOERS_EOF
# emotional-chat: BT/Wi-Fi 관련 명령 패스워드 없이 실행 허용
${ACTUAL_USER} ALL=(root) NOPASSWD: /sbin/modprobe rfcomm
${ACTUAL_USER} ALL=(root) NOPASSWD: /usr/bin/hciconfig hci0 *
${ACTUAL_USER} ALL=(root) NOPASSWD: /bin/systemctl start bluetooth
${ACTUAL_USER} ALL=(root) NOPASSWD: /bin/systemctl restart bluetooth
${ACTUAL_USER} ALL=(root) NOPASSWD: /usr/bin/nmcli *
SUDOERS_EOF
    chmod 440 "$SUDOERS_FILE"
    # 문법 검증
    if visudo -c -f "$SUDOERS_FILE" >/dev/null 2>&1; then
        echo "   → $SUDOERS_FILE 생성 완료 (사용자: $ACTUAL_USER)"
        echo "   → 허용 명령: modprobe rfcomm, hciconfig, systemctl bluetooth, nmcli"
    else
        echo "❌ 오류: sudoers 파일 문법 오류 → 파일 삭제"
        rm -f "$SUDOERS_FILE"
    fi
else
    echo "   → root 사용자이므로 sudoers.d 설정 생략"
fi
echo "✅ sudoers.d 설정 완료."
echo ""

echo "============================================"
echo " 🎉 블루투스 의존성 설치가 모두 완료되었습니다!"
echo "============================================"
echo ""
echo "다음 단계:"
echo "  1. emotional-chat 애플리케이션을 실행하세요:"
echo "     python3 main.py"
echo ""
echo "  2. 또는 런처 스크립트로 실행하세요:"
echo "     bash tools/start.sh"
echo ""
