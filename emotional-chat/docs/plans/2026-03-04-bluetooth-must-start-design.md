# 블루투스 필수 시작 설계

## 핵심 요구사항
- 블루투스는 필수. 없으면 프로그램이 무의미.
- Python 내부에서 sudo -n으로 환경 자동 준비 (sudoers.d 설정 필요)
- 자동 복구 실패 시: 10회 재시도(10초 간격) → 가이드 출력 후 종료
- 폴백: start.sh 런처 스크립트 제공

## 접근법: A + B 조합

### A: sudoers.d + Python 내부 처리
- install_bluetooth.sh에서 `/etc/sudoers.d/emotional-chat` 파일 생성
- 허용 명령: modprobe rfcomm, hciconfig hci0 *, systemctl start/restart bluetooth, nmcli *
- Python의 preflight check에서 sudo -n으로 자동 복구 시도

### B: start.sh 폴백 런처
- sudoers 미설정 환경을 위한 폴백
- sudo로 환경 준비 후 python3 main.py 실행

## 변경 대상
1. `src/bluetooth/server.py` - preflight_check에서 3가지 모두 자동 복구 시도
2. `src/core/orchestrator.py` - 재시도 10회 제한 + 실패 시 종료
3. `main.py` - BT 필수 실패 시 가이드 출력 후 종료
4. `tools/install_bluetooth.sh` - sudoers.d 설정 단계 추가
5. `tools/start.sh` (신규) - 폴백 런처 스크립트

## 재시도 정책
- 최대 10회
- 각 시도 간 10초 대기
- 매 시도마다 preflight check + 자동 복구 + 소켓 생성
- 10회 실패 시 종료 + 가이드 메시지
