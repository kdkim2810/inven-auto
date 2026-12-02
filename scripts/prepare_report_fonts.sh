#!/usr/bin/env bash
set -euo pipefail

FONT_DIR=".cache/report-fonts"
mkdir -p "$FONT_DIR"

if [[ -s "$FONT_DIR/NotoSansCJK-Regular.ttc" && -s "$FONT_DIR/NotoSansCJK-Bold.ttc" && -s "$FONT_DIR/NanumGothic.ttf" && -s "$FONT_DIR/NanumGothicBold.ttf" ]]; then
  echo "REPORT_FONTS_READY: restored from Actions cache"
  exit 0
fi

sudo apt-get update
sudo apt-get install -y --no-install-recommends fonts-noto-cjk fonts-nanum
install -m 0644 /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc "$FONT_DIR/NotoSansCJK-Regular.ttc"
install -m 0644 /usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc "$FONT_DIR/NotoSansCJK-Bold.ttc"
install -m 0644 /usr/share/fonts/truetype/nanum/NanumGothic.ttf "$FONT_DIR/NanumGothic.ttf"
install -m 0644 /usr/share/fonts/truetype/nanum/NanumGothicBold.ttf "$FONT_DIR/NanumGothicBold.ttf"
test -s "$FONT_DIR/NotoSansCJK-Regular.ttc"
test -s "$FONT_DIR/NotoSansCJK-Bold.ttc"
test -s "$FONT_DIR/NanumGothic.ttf"
test -s "$FONT_DIR/NanumGothicBold.ttf"
echo "REPORT_FONTS_READY: installed once and saved for future workflow runs"
