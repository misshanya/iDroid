# Vulkan rendering without clock calibration

On the POCO X6 5G, the Adreno 710 driver reports 48 valid timestamp bits for its
queues and lists neither calibrated timestamp extension. Both the setup probe
and a normal boot call the same `gpu-host` and reims-vgpu initialization. The
pinned metal2vulkan floor rejected the device before `vkCreateDevice` because
it required `VK_EXT_calibrated_timestamps` and both the device and host clock
domains. Android then booted the guest with CPU rendering.

`scripts/gpu-sources.sh` applies the patches to metal2vulkan at
`ea3ae5c095719234b213ec521b67e16b5dffc6d5` and reims-vgpu at
`abc5591f05303feed659d4236edfdef15c03aec7`. The current upstream implementations
reviewed for this change still had the required EXT path in metal2vulkan and
neither dependency contained an `UncalibratedGpuTimes` fallback.
[metal2vulkan upstream](https://github.com/steelbrain/metal2vulkan/tree/a26e576dd1c75b5fe59c704a86f64f52e912d779)
[reims-vgpu upstream](https://github.com/steelbrain/reims-vgpu/tree/1f20fcf8e7587a6d8c81290bee1c872332d46eed)

The floor now selects the EXT extension when it and both domains are available,
then tries the KHR equivalent. Where neither works, the device opens with no
calibration dispatch. Command buffers still write ordinary Vulkan queries.
Elapsed GPU time from the query pair feeds the runtime's run-time metrics and
submission grouping. The calculation uses the selected queue's valid bit mask
and the device's timestamp period, and handles wrap for samples less than half
the counter's range apart. Host-clock GPU start and end, host-to-GPU latency
breakdowns, and reims-vgpu's correlated busy-time reports are unavailable in
this mode. iDroid passes that capability to the guest Metal bundle, which
returns zero for the unavailable GPU endpoints and for the GPU side of
`sampleTimestamps:gpuTimestamp:`. CPU times remain available.

The timeline semaphore still determines when submissions finish. Timestamp
queries are read without a wait after completion and do not control handlers,
event delivery, memory visibility, resource release, or query recycling. The
other Vulkan floor requirements and the CPU fallback for a failed host still
apply.

The Adreno 735 report names the same extension. The Snapdragon 7 Gen 4 report
does not identify the missing GPU requirement. The Mali and PowerVR reports and
patches address other floor checks and rendering features. The runtime patch
can be proposed to metal2vulkan independently of the reims-vgpu/iDroid guest
capability and diagnostics.
[Adreno 735](https://github.com/tiann/iDroid/issues/108)
[Snapdragon 7 Gen 4](https://github.com/tiann/iDroid/issues/61)
[Mali tracking](https://github.com/tiann/iDroid/issues/28)
[Mali G925 draft](https://github.com/tiann/iDroid/pull/64)
[Mali G925](https://github.com/tiann/iDroid/pull/94)
[Mali G720](https://github.com/tiann/iDroid/pull/103)
[PowerVR report](https://github.com/tiann/iDroid/issues/16)
[PowerVR patch](https://github.com/tiann/iDroid/pull/21)

## Verification

The Android ARM64 GPU host and library built on Fedora with NDK
28.2.13676358. On the physical POCO X6 5G the new `gpu-host` initialized with
`rt-uncalibrated-gpu-times`, and the reims-vgpu C harness passed. The
metal2vulkan tests passed on the same Adreno 710 for command completion and
elapsed timestamps, render-attachment clears and loads, and three shader-backed
triangle draws with exact pixel readback. These ran as standalone binaries in
an ADB temporary directory. A subsequent GitHub-hosted APK build was verified
on the same phone by booting its kernel, GPU binaries and Metal bundle with a
private copy of the prepared iOS system. The iOS Home Screen appeared in the
Android panel. Its compositor completed Vulkan draw commands, and the panel
received new frames in response to a swipe.
[Hosted APK build](https://github.com/misshanya/iDroid/actions/runs/48525267333)

Android rejected an in-place update from the official APK to the fork's
independently signed artifact. The isolated test used the installed Android
panel, and the original installation was kept.

On Fedora, the calibrated and uncalibrated command timing tests also passed
with lavapipe. The existing `one_path` test flags the fork's Qualcomm fill
workaround and shader-dump environment reads. It fails on the original fork
patch as well.

## Build the APK

Push the changes to a branch on a fork with Actions enabled. Run the existing
**APK** workflow for the branch. Its build job requires a runner with the
`xcode-27` label, Xcode 27.2 at the workflow's `DEVELOPER_DIR`, Android API 36,
and NDK 29.0.14206865. GitHub's hosted `xcode-27` runner provides this
toolchain. The workflow applies the pinned patches, builds the Android native
library and host plus the arm64e guest bundle, verifies they are in the APK,
and uploads the branch artifact and its SHA-256 file. A branch build does not
publish a release.

```bash
BRANCH=$(git branch --show-current)
gh workflow run apk.yml --ref "$BRANCH"
gh run list --workflow apk.yml --branch "$BRANCH"
read -r RUN_ID  # Enter the ID of the run you just dispatched
gh run watch "$RUN_ID" --exit-status
gh run download "$RUN_ID" --dir apk-artifact
```

In-place installation requires the same signing identity as the installed APK.
Set the fork's `ANDROID_KEYSTORE` secret to the base64 encoding of the matching
keystore in the format used by `scripts/build-apk.sh`, if you control that key.
With no secret, the workflow signs with a newly generated key. For an APK
signed by someone else's key, obtain an experimental APK signed by that
keyholder.

On Fedora with the Android NDK and the pinned Rust toolchain, the native host
pieces can also be built on their own.

```bash
scripts/gpu-sources.sh
rustup target add --toolchain nightly-2026-11-03 aarch64-linux-android
ANDROID_NDK="$ANDROID_HOME/ndk/29.0.14206865" scripts/build-gpu.sh lib host
```

## Update and verify on the phone

Set `APK` to the downloaded APK and `APKSIGNER` to your SDK's apksigner. Compare
the two signing certificate SHA-256 digests before installing. The package ID is
`dev.idroid.panel`.

```bash
APK=$(find apk-artifact -name '*.apk' -print -quit)
APKSIGNER="$ANDROID_HOME/build-tools/36.0.0/apksigner"
adb devices -l
installed=$(adb shell pm path dev.idroid.panel | tr -d '\r' | sed -n 's/^package://p' | head -n 1)
adb pull "$installed" idroid-installed.apk
"$APKSIGNER" verify --print-certs idroid-installed.apk
"$APKSIGNER" verify --print-certs "$APK"
```

If the certificates match and the new version code is at least as high as the
installed one, update the existing application. This keeps the iOS installation
and data. A signature mismatch gives `INSTALL_FAILED_UPDATE_INCOMPATIBLE`. Keep
the installed app until you have a matching build or a separately tested
migration. With the debuggable iDroid build, `run-as` can archive the app's
`files` and `shared_prefs` without root. Stop the app before archiving and allow
enough disk space for the prepared firmware and guest data. Keep a copy of the
original APK as well.

```bash
# Optional backup of the existing installation
adb shell am force-stop dev.idroid.panel
adb exec-out run-as dev.idroid.panel tar -cf - files shared_prefs > idroid-data.tar
tar -tf idroid-data.tar > idroid-data.entries
grep -F 'files/root/sbin/launchd' idroid-data.entries
sha256sum idroid-data.tar
```

```bash
adb shell am force-stop dev.idroid.panel
adb install -r "$APK"
adb shell am start -n dev.idroid.panel/.MainActivity
```

Boot to the iOS Home Screen and interact with it so it draws new frames. Then
collect the active logs. An in-place update can retain an earlier
`gpu-probe.log` because setup does not run again.

```bash
adb shell run-as dev.idroid.panel cat files/gpu-probe.log
adb shell run-as dev.idroid.panel cat files/gpu-host.log > gpu-host.log
adb shell run-as dev.idroid.panel cat files/ikernel.log > ikernel.log
grep -E 'rt-uncalibrated-gpu-times|listening on|first Vulkan frame|frames to the app|no graphics device' gpu-host.log
```

For proof that the guest's render commands ran, enable per-command-buffer
tracing for a boot. This example only creates the file when it is absent. If
you already have a `gpu-host.args`, add `--trace` to it for the test and keep a
copy of your original options.

```bash
adb shell am force-stop dev.idroid.panel
adb shell 'run-as dev.idroid.panel sh -c "test ! -e files/gpu-host.args && echo --trace > files/gpu-host.args"'
adb shell am start -n dev.idroid.panel/.MainActivity
# After booting and interacting with iOS
adb shell run-as dev.idroid.panel cat files/gpu-host.log > gpu-host-trace.log
grep -E 'first Vulkan frame|frames to the app|cb .*status 0' gpu-host-trace.log
# If the test created gpu-host.args, remove it before the next boot
adb shell run-as dev.idroid.panel rm files/gpu-host.args
```

Look for `listening on`, `rt-uncalibrated-gpu-times`, successful command buffers
containing guest draws, and Vulkan frames delivered to the app while the
display visibly updates. On this Adreno the trace can report `GPU times
unavailable` on successful buffers. The setup probe alone only proves that
device creation worked. If boot still falls back, examine the new
`gpu-host.log` and `ikernel.log` for the first driver, rendering, or presentation
error. Also check whether `files/no-gpu` was deliberately set on this
installation, since that file disables starting the GPU host.
