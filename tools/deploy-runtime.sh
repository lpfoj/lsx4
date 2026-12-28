#!/usr/bin/env bash
                                                                                                   
                                                                                                    
                                                                                                   
                                                                               
set -euo pipefail
P=${ADB_TARGET:-adb-65d16af6-M4anBX._adb-tls-connect._tcp}
PKG=app.lsx4.android
SO=${1:-/d/LProj/PetProj/lsx4-opt-wt/build/android-arm64-release/liblsx4_executor_android.so}
[ -f "$SO" ] || { echo "missing $SO" >&2; exit 1; }
base64 -w0 "$SO" | adb -s "$P" shell -T "run-as $PKG sh -c 'toybox base64 -d > files/runtime/liblsx4_executor_android.so'"
adb -s "$P" shell "run-as $PKG sh -c 'chmod 700 files/runtime/liblsx4_executor_android.so; touch files/runtime/liblsx4_executor_android.so; stat -c %s files/runtime/liblsx4_executor_android.so'"
dev=$(adb -s "$P" shell "run-as $PKG toybox sha256sum files/runtime/liblsx4_executor_android.so" | cut -d' ' -f1)
loc=$(sha256sum "$SO" | cut -d' ' -f1)
if [ "$dev" = "$loc" ]; then echo "deploy OK sha=$(echo "$loc" | cut -c1-16)"; else echo "deploy MISMATCH dev=$(echo "$dev"|cut -c1-16) loc=$(echo "$loc"|cut -c1-16)" >&2; exit 1; fi
