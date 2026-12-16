#!/usr/bin/env bash
# Install ShotNote just for you (~/.local). For other options:
#   python3 build-aux/install.py --help
set -e
cd "$(dirname "$0")"
if ! python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk; import cairo' 2>/dev/null; then
    echo "Missing dependencies. On Ubuntu / Zorin OS / Debian run:"
    echo "    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 wl-clipboard"
    exit 1
fi
python3 build-aux/install.py "$@"
