#!/bin/sh
set -eu
python -m pip install -r requirements.txt
python -m pip install --only-binary=:all: --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38
if [ ! -f qwen.gguf ]; then
 curl -fL --retry 3 'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf' -o qwen.gguf.part
 echo '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  qwen.gguf.part' | sha256sum -c -
 mv qwen.gguf.part qwen.gguf
fi
