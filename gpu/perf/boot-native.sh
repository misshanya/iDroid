#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Boot the app's prepared firmware with host libraries built on Linux. Stop any running
# iOS session first. The installed kernel and Metal bundle are used, so wire/API changes
# require an APK update. Opening the panel happens only once the guest listener exists.
# Usage: IDROID_TARGET=app ANDROID_SERIAL=... boot-native.sh [HOST_DIR [REFRESH]]
# HOST_FLAGS, EXTRA_GUEST_ARGS, RB_DISABLE_GPU and CA_DISABLE_BACKDROP_COMPUTE
# configure one experimental boot.
# NATIVE_KERNEL and NATIVE_BUNDLE optionally validate exact APK payloads.
set -eu
. "$(dirname "$0")/../env.sh"
[ "${IDROID_TARGET:-}" = app ] || { echo 'boot-native.sh requires IDROID_TARGET=app' >&2; exit 2; }
gpu_target
native_dir=${1:-$GPU_OUT/host}
refresh=${2:-120}
case "$refresh" in 30|60|120) ;; *) echo 'refresh must be 30, 60 or 120' >&2; exit 2;; esac
T=$DEV/perf
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# A previous run-as boot survives an Android force-stop. End it as well as the app.
dkill
dstop "$T/bin/gpu-host"
dsh "mkdir -p $T/bin $T/lib $D/gpu/tmp"
relay=${IK%/libikernel.so}/libidroidrelay.so
if [ -n "${NATIVE_KERNEL:-}" ]; then
    dput "$NATIVE_KERNEL" "$T/bin/ikernel"
    IK=$T/bin/ikernel
fi
if [ -n "${NATIVE_BUNDLE:-}" ]; then
    B=$D/root/System/Library/Extensions/reims-graphics.bundle
    dsh "mkdir -p $B/_CodeSignature"
    for file in reims-graphics Info.plist _CodeSignature/CodeResources; do
        dput "$NATIVE_BUNDLE/$file" "$B/$file"
    done
fi
dput "$native_dir/bin/gpu-host" "$T/bin/gpu-host"
dput "$native_dir/bin/reims-vgpu-compile" "$T/bin/reims-vgpu-compile"
"$NDK_BIN/llvm-strip" -o "$TMP/libreims_vgpu.so" "$native_dir/lib/libreims_vgpu.so"
dput "$TMP/libreims_vgpu.so" "$T/lib/libreims_vgpu.so"
cat > "$TMP/start.sh" <<EOF
#!/system/bin/sh
set -eu
cd $D
HOME=$D/gpu TMPDIR=$D/gpu/tmp setsid $T/bin/gpu-host ${HOST_FLAGS:--v --trace-frames} --display $relay @dev.idroid.panel.gpu-perf > gpu-host.log 2>&1 < /dev/null &
for i in \$(seq 1 100); do grep -q 'listening on' gpu-host.log && break; sleep .1; done
grep -q 'listening on' gpu-host.log
setsid $IK --root $D/root --gpu @dev.idroid.panel.gpu-perf --gpu-not cameracaptured --guest-env CA_DISABLE_PRECOMPILED_PIPELINES=1 --guest-env CA_DISABLE_COMPRESSED_CG_IMAGES=1 --guest-env RB_DISABLE_GPU=${RB_DISABLE_GPU:-1} --guest-env CA_DISABLE_COMPUTE_BLUR=1 --guest-env CA_DISABLE_BACKDROP_COMPUTE=${CA_DISABLE_BACKDROP_COMPUTE:-1} --refresh $refresh --log frames ${EXTRA_GUEST_ARGS:-} /sbin/launchd > ikernel.log 2>&1 < /dev/null &
EOF
dpush "$TMP/start.sh" "$T/start.sh"
dsh "sh $T/start.sh"
dsh "i=0; until grep -q 'panel link on' $D/ikernel.log; do i=\$((i+1)); [ \$i -lt 120 ] || exit 1; sleep 1; done"
adb shell am start -n dev.idroid.panel/.MainActivity
echo 'Wait for Home Screen and background startup to settle before measuring.'
