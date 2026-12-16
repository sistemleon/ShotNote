#!/usr/bin/env bash
# Remove ShotNote from ~/.local. Your screenshots and settings stay where they are.
set -e
cd "$(dirname "$0")"
python3 build-aux/install.py --uninstall "$@"
