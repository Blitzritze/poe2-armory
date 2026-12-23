#!/bin/bash
# pob_linux.sh <folder> [release]: puts together an installation of Path of Building 2 that the app accepts on Linux. No root needed.
# The app looks for lua51.dll and lua-utf8.dll. Here these are Linux libraries with the same names.
set -euo pipefail
out=$(realpath -m "$1"); release=${2:-v0.27.0}; src="$out-src"; mkdir -p "$src"
get() { [ -d "$src/$1" ] || git -c advice.detachedHead=false clone -q --depth 1 ${3:+--branch "$3"} "$2" "$src/$1"; }
# LuaJIT 2.1.1784580905, the one of the installation of 0.27.0. Newer ones since October 2026 do not read the first line of Launch.lua,
# the app works with them as well since cd618ef (window.lua)
luajit() { [ -d "$src/luajit" ] || { git init -q "$src/luajit" && git -C "$src/luajit" fetch -q --depth 1 https://github.com/LuaJIT/LuaJIT.git 2460b3ff93a1c955de3d62cfc825de7d68dc272e && git -C "$src/luajit" -c advice.detachedHead=false checkout -q FETCH_HEAD; }; }
luajit & get utf8 https://github.com/starwing/luautf8.git & get "pob-$release" https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git "$release" & wait
make -s -C "$src/luajit" -j2 >/dev/null
gcc -O2 -shared -fPIC -I"$src/luajit/src" "$src/utf8/lutf8lib.c" -o "$src/lua-utf8.so"
rm -rf "$out.new"; mkdir "$out.new"
cp -r "$src/pob-$release/src/." "$out.new/"; cp -r "$src/pob-$release/runtime/lua" "$out.new/lua"; cp "$src/pob-$release/manifest.xml" "$out.new/"
cp "$src/luajit/src/libluajit.so" "$out.new/lua51.dll"; cp "$src/lua-utf8.so" "$out.new/lua-utf8.dll"
# Without these two it believes it runs from its repository and wants to save builds
sed -i 's|<Version number=\("[^"]*"\) */>|<Version branch="master" number=\1 platform="win32"/>|' "$out.new/manifest.xml"; grep -q 'platform="win32"/>' "$out.new/manifest.xml"
rm -rf "$out"; mv "$out.new" "$out"; touch -d '1 hour ago' "$out/manifest.xml"
grep -o '<Version[^>]*number="[^"]*"' "$out/manifest.xml"; echo "ready: $out"
