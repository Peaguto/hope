#!/usr/bin/env bash
# Gera o APK da Hope com o Buildozer. Roda em Linux (WSL, Ubuntu/Debian).
# A 1a vez baixa Android SDK/NDK e compila o Python (40-90 min); depois é rápido.
# Uso: bash gerar_apk.sh   → o APK sai em apk/
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
TRABALHO="$HOME/hope_apk"

if ! command -v buildozer >/dev/null && [ ! -x "$HOME/.venv_buildozer/bin/buildozer" ]; then
  sudo apt-get update
  sudo apt-get install -y git zip unzip openjdk-17-jdk python3-pip python3-venv autoconf automake libtool \
    libltdl-dev pkg-config zlib1g-dev libncurses-dev cmake libffi-dev libssl-dev build-essential rsync
  python3 -m venv "$HOME/.venv_buildozer"
  "$HOME/.venv_buildozer/bin/pip" install "buildozer==1.5.0" "cython==3.0.11" setuptools
fi
export PATH="$HOME/.venv_buildozer/bin:$PATH"

mkdir -p "$AQUI/src/libs"
if [ ! -f "$AQUI/src/libs/sherpa-onnx.aar" ]; then
  curl -sSL -o "$AQUI/src/libs/sherpa-onnx.aar"     https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.3/sherpa-onnx-static-link-onnxruntime-2.0.3.aar
  zip -q -d "$AQUI/src/libs/sherpa-onnx.aar" 'jni/x86/*' 'jni/x86_64/*'
fi
mkdir -p "$TRABALHO"
rsync -a --delete --exclude .buildozer --exclude bin --exclude __pycache__ "$AQUI/src/" "$TRABALHO/"
cd "$TRABALHO"
yes | buildozer android debug
mkdir -p "$AQUI/apk"
cp bin/*.apk "$AQUI/apk/"
echo "APK pronto em: $AQUI/apk"
