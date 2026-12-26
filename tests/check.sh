#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
: "${JAVA8_HOME:?Set JAVA8_HOME to a JDK 8 installation}"
export PATH="$JAVA8_HOME/bin:$PATH"
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
lib/fetch.sh
cp="lib/microemulator.jar:lib/microemu-jsr-135.jar:out/t3berry.jar:$d"
javac -cp "$cp" -d "$d" tests/Emulator.java
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=. .venv/bin/python tests/sandbox.py "$cp"
