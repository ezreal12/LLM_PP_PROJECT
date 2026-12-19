#!/bin/bash
# ================================================================
#  DietPi 한글 완전 설정 스크립트 v2
#  - 로케일 설정 (ko_KR.UTF-8)
#  - 한글 폰트 설치 (Nanum, Noto CJK)
#  - 한글 입력기 설치 및 자동 설정 (uim-byeoru + 한/영키)
# ================================================================

set -e

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${CYAN}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[OK]${NC} $1"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $1"; }

# ── 1. 패키지 업데이트 ──────────────────────────────────────────
info "[1/6] 패키지 목록 업데이트..."
sudo apt-get update -y -qq
success "패키지 목록 업데이트 완료"

# ── 2. 필수 패키지 설치 ─────────────────────────────────────────
info "[2/6] 필수 패키지 설치 중..."
sudo apt-get install -y \
  locales \
  fonts-nanum \
  fonts-nanum-coding \
  fonts-noto-cjk \
  im-config \
  uim \
  uim-byeoru
success "패키지 설치 완료"

# ── 3. 로케일 생성 및 등록 ──────────────────────────────────────
info "[3/6] 로케일 설정 중..."
sudo locale-gen en_US.UTF-8 ko_KR.UTF-8

# 시스템 기본 언어는 영어, 인코딩만 한글 UTF-8 처리
sudo update-locale \
  LANG=en_US.UTF-8 \
  LC_CTYPE=ko_KR.UTF-8 \
  LC_ALL=

# /etc/environment 에도 등록 (SSH 접속 등 모든 환경에 적용)
sudo bash -c 'cat > /etc/environment << "EOF"
LANG=en_US.UTF-8
LC_CTYPE=ko_KR.UTF-8
GTK_IM_MODULE=uim
QT_IM_MODULE=uim
XMODIFIERS=@im=uim
EOF'
success "로케일 설정 완료"

# ── 4. uim을 기본 입력기로 등록 ─────────────────────────────────
info "[4/6] uim을 기본 입력기로 설정 중..."
im-config -n uim          # ~/.xinputrc 에 run_im uim 기록
success "입력기 기본값 설정 완료"

# ── 5. uim-byeoru 설정 파일 자동 작성 (GUI 불필요) ──────────────
info "[5/6] uim-byeoru 한/영키 설정 파일 작성 중..."
UIM_CUSTOM_DIR="$HOME/.uim.d/customs"
mkdir -p "$UIM_CUSTOM_DIR"

# Global: 기본 입력기를 벼루(byeoru)로 지정
cat > "$UIM_CUSTOM_DIR/custom-global.scm" << 'EOF'
;; 기본 입력기: byeoru (벼루)
(define default-im-name 'byeoru)
(define enabled-im-list '(byeoru direct))
EOF

# Byeoru Key Bindings: 한/영키(hangul)를 on/off 토글에 등록
# "hangul" = 한/영 전환키, "<Shift>space" = Shift+Space (백업 키)
cat > "$UIM_CUSTOM_DIR/custom-byeoru-keys1.scm" << 'EOF'
;; 한/영 전환키: 한/영키 (hangul) 또는 Shift+Space
(define byeoru-on-key  '("hangul" "<Shift>space"))
(define byeoru-on-key? (make-key? byeoru-on-key))
(define byeoru-off-key '("hangul" "<Shift>space"))
(define byeoru-off-key? (make-key? byeoru-off-key))
;; 한자 변환키: F9
(define byeoru-hanja-key  '("F9" "hangul_hanja"))
(define byeoru-hanja-key? (make-key? byeoru-hanja-key))
EOF

# Byeoru 기본 레이아웃: 두벌식 (Windows 호환)
cat > "$UIM_CUSTOM_DIR/custom-byeoru.scm" << 'EOF'
;; 두벌식 Windows 호환 레이아웃
(define byeoru-layout 'byeoru-layout-2)
(define byeoru-preedit-always? #f)
(define byeoru-commit-by-word? #f)
EOF

success "uim-byeoru 설정 파일 작성 완료"

# ── 6. ~/.bashrc 환경변수 등록 ──────────────────────────────────
info "[6/6] ~/.bashrc 환경변수 등록 중..."
BASHRC="$HOME/.bashrc"

if ! grep -q "GTK_IM_MODULE=uim" "$BASHRC"; then
  cat >> "$BASHRC" << 'EOF'

# ── 한글 UTF-8 + uim 입력기 설정 ──
export LANG=en_US.UTF-8
export LC_CTYPE=ko_KR.UTF-8
export GTK_IM_MODULE=uim
export QT_IM_MODULE=uim
export XMODIFIERS=@im=uim
EOF
  success "~/.bashrc 환경변수 추가 완료"
else
  warn "~/.bashrc 에 이미 설정 존재 → 스킵"
fi

# ── 완료 메시지 ─────────────────────────────────────────────────
echo ""
echo -e "${GREEN}════════════════════════════════════════${NC}"
echo -e "${GREEN}  ✅ 모든 설정 완료!${NC}"
echo -e "${GREEN}════════════════════════════════════════${NC}"
echo ""
echo " 재부팅 후 확인 방법:"
echo "   locale              → LC_CTYPE=ko_KR.UTF-8 확인"
echo "   echo '한글테스트'    → 한글 출력 확인"
echo "   한/영키              → 한글 입력 전환 확인"
echo "   Shift + Space        → 한/영키 없을 때 대체 단축키"
echo ""

read -p "지금 재부팅하시겠습니까? (y/N): " REBOOT_CONFIRM
if [[ "$REBOOT_CONFIRM" =~ ^[Yy]$ ]]; then
  sudo reboot
else
  echo -e "${YELLOW}수동으로 'sudo reboot' 을 실행해 주세요.${NC}"
fi
