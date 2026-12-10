# Adreno 710 rendering experiments

The experimental branch is `exp/adreno-710-rendering`, based on the working
`exp/adreno-710-timestamps` implementation. Both use the same pinned GPU sources.
The optional calibrated-timestamp dispatch and ordinary elapsed-query timing are
preserved. Tests and measurements below use the physical POCO X6 5G.

## Upstream review

| Reference | Status observed during investigation | Decision |
| --- | --- | --- |
| #85 | Open, revised from sampled shadows to ordered triangle draws at `8a63a5670b51c12301e2146d2a0b84238bc509ef` | Test both implementations on the 710 |
| #74 | Closed without merging | Author measured no clear benefit on Xclipse 940. Measure the actual bottleneck before carrying barrier changes |
| #73 | Merged, commit `25000a5770b61ae991083d73fd0350ef2b045ac5` | Cherry-picked separately as `59891dc` |
| #71 | Open | Android already reports a 120 Hz layer vote on this phone. Guest cadence trials are required |
| #22 | Merged during investigation as `07333b5` | Cache retention affects later boots. First-use waits were zero in the measured steady interaction |
| #88 | Maintainer distinguishes idle samples and concurrent sleeping completion waits from active rendering cost | Measure continuous gestures and newly presented images |

The initial upstream main was `172740d`. It advanced to `bbae61e` during the
investigation. Both retain the same source pins and four existing in-place read
fixes. Those initialize unloaded scratch attachments, enable raster ordering when
available, order load-to-first-read, and use two subpasses for eligible passes.
The newer upstream dependency master also contains changes to queue ownership.
Those require coordinated runtime and consumer changes and have not been
substituted into this pinned experiment.

Sources are linked at the end of this section.

- https://github.com/tiann/iDroid/pull/85
- https://github.com/tiann/iDroid/pull/74
- https://github.com/tiann/iDroid/pull/73
- https://github.com/tiann/iDroid/pull/71
- https://github.com/tiann/iDroid/pull/22
- https://github.com/tiann/iDroid/issues/88

## Observed capabilities and correctness

The proprietary Adreno 710 driver lists `VK_KHR_dynamic_rendering_local_read`.
It lists neither calibrated timestamp extension, attachment feedback loop layout,
rasterization-order attachment access, nor fragment shader interlock. Ordinary
queue timestamps have 48 valid bits. The runtime reports unavailable CPU/GPU clock
correlation and unordered framebuffer fetch within a draw.

The original sampled-shadow revision of #85 removes the black rectangular corners
on Home Screen widgets and the Settings snapshot, including the Apple Account
image's alpha. The extended Metal matrix passes ten of eleven shapes, covering
heaps, IOSurfaces, memoryless and private scratch textures, unloaded scratch,
blending, scissor clipping, translucent rounded cards, and a full-size long pass.
The remaining shape draws overlapping tiled primitives within one draw. Both the
installed baseline and sampled-shadow build return 36,864 incorrect pixels of
65,536 in each round. A copy made before a draw does not order writes within it.

Extending two-subpass initialization to single-attachment passes did not remove
the black corners. Copying only color zero also retained clean corners in the
Settings snapshot, with no measured speed benefit. These temporary experiments
are kept as local binaries and logs, outside the dependency patches.

Device runtime tests passed for the floor (43), render-pass structures and draws
(9), uncalibrated command completion with elapsed GPU timing (1), ordered overlap
and its visibility-query guard (1), and pipeline cache storage (25, with two child
test entry points ignored). The phone
has no Vulkan validation layer. These runs explicitly used
`METAL2VULKAN_TEST_UNVALIDATED=1`. Missing layer and missing-fixture failures from
earlier attempts were resolved before recording these results.

The updated #85 ordering revision passes all eleven Metal matrix shapes, including
READ0 + TILES, and the native overlapping-fetch test also passes its visibility
query guard. It avoids per-draw attachment shadow copies for eligible draws.
The eligibility checks exclude shaders that observe primitive IDs or relevant
draw bases, memory-writing shaders, visibility segments, tessellation, MSAA,
instanced lists, and unsupported primitive forms. Those cases retain their
existing paths and limitations.

Upstream #128 was merged during investigation. The experiment also ports its
XR10 first-alpha blending, two-plane input attachment fetch, encoded DontCare
clear, and IOSurface alignment correction. The translator semantics version is
advanced from 2423 to 2424 so existing cached shader artifacts cannot bypass the
new lowering or read the older codec. The framebuffer-fetch rejection observed
with RenderBox GPU rendering disappears after this patch. RenderBox still fails
to create `RGB84442P` (542) render targets, so its software workaround is retained.
The ordinary alpha-channel fetch regression passes on the physical phone.

## Measurement procedure

Build host libraries on Fedora with the installed NDK and the pinned Rust toolchain.
The Metal bundle and kernel must match the installed APK for this iteration path.
`boot-native.sh` runs the new host from the app's writable developer directory,
using the existing prepared firmware. Its native host and standalone Metal tests
use separate paths and sockets.

```bash
export ANDROID_SERIAL=adb-9a7b88b4-SGuavQ._adb-tls-connect._tcp
export IDROID_TARGET=app
export ANDROID_NDK="$HOME/Android/Sdk/ndk/28.2.13676358"
scripts/gpu-sources.sh
scripts/build-gpu.sh lib host
HOST_FLAGS='-v --trace-frames --env REIMS_VGPU_LOG=warn,reims_vgpu::trip=debug' \
  gpu/perf/boot-native.sh build/gpu/host 120
# Wait for the Home Screen and background startup to settle.
python3 gpu/perf/measure.py home build/experiments/adreno710/trial-home
# Open Settings or App Library and confirm the screen responds before measuring it.
python3 gpu/perf/measure.py settings build/experiments/adreno710/trial-settings
python3 gpu/perf/measure.py library build/experiments/adreno710/trial-library
BUNDLE=keep scripts/test-gpu.sh --script gpu/tests/fetch.sh
```

The host trace counts new Vulkan image deliveries before their acquire fences
necessarily signal. SurfaceFlinger supplies actual per-layer presentation
histograms separately. The profiler retains long gaps, records thermal state,
counts process CPU time, and reads existing runtime counter deltas. Counter
snapshots are one second apart and their time span is reported. CPU sampling has
a wider observation window than gestures. Per-process CPU results include only
processes present at both samples.

The `gpu-guest-tests.yml` workflow builds the Metal regression programs on the
GitHub-hosted Xcode runner. Download its `gpu-guest-tests.tar.gz` artifact and
extract it under `build/` for the Fedora test script. The hardware needs no root.

## Preliminary results

These runs established costs and are not a completed final-build benchmark.

| Configuration and active scene | New-image delivery FPS | SurfaceFlinger FPS | Delivery median / p95 / p99, ms |
| --- | ---: | ---: | --- |
| Sampled shadows, Home, initial trial | 12.60 | 12.07 | 78.8 / 101.8 / 115.0 |
| Sampled shadows, backdrop compute disabled, Home trial 1 | 12.14 | 11.86 | 78.0 / 100.3 / 164.6 |
| Same, Home trial 2 | 11.53 | 11.07 | 81.7 / 119.6 / 183.8 |
| Same, App Library | 7.24 | 7.19 | 131.2 / 156.4 / 190.5 |
| Sampled shadows with RenderBox GPU enabled, Home | 8.34 | 7.96 | 80.7 / 364.0 / 749.4 |
| Only color zero copied, Home | 10.55 | 10.07 | 85.0 / 154.8 / 180.5 |
| Ordered fetch, 120 Hz, Home trial 1 | 23.29 | 23.66 | 33.0 / 79.6 / 271.2 |
| Ordered fetch, 120 Hz, Home trial 2 | 26.23 | 25.77 | 32.9 / 54.9 / 232.4 |
| Ordered fetch, 30 Hz, Home | 21.83 | 19.75 | 33.2 / 82.1 / 364.3 |
| Ordered fetch, 30 Hz, App Library | 11.39 | 11.25 | 84.3 / 96.1 / 101.2 |
| Ordered fetch, 60 Hz, Home | 23.65 | 22.23 | 33.4 / 68.0 / 268.0 |
| Ordered fetch, 60 Hz, App Library | 10.65 | 10.24 | 89.6 / 108.1 / 139.7 |

The same controlled workload against the exact original installed GPU library
presents 25.11 and 25.66 FPS on Home Screen, with p99 presentation histogram
buckets of 850 ms. Its App Library trial presents 2.83 FPS, with a 900 ms p95
bucket. These measurements supersede the informal 15 FPS starting estimate.
The ordered-fetch path's main gain is rendering correctness and reduced long
stalls. Its median frame interval can increase because eligible lists are split
into ordered triangles. Comparisons across boots include thermal and background
activity variation. No claim of a universal speedup follows from these trials.

The two backdrop-disabled Home trials copy 56.0 and 59.8 GB of attachments in
approximately 16 seconds and record approximately 15.3 seconds of elapsed GPU
work. Pipeline creation totals 14–18 ms, with zero first-use wait. The App Library
trial copies 60.1 GB in approximately 15 seconds of runtime counters. These
figures identify GPU rendering and attachment traffic as major costs. GPU run
values are sums of command-buffer elapsed times, with possible overlap, and
should not be interpreted as a hardware occupancy percentage.
`0x107` completion waits are sleeping waits and are excluded from CPU cost.
The zero-copy AHardwareBuffer display link is active, with no over-texture copies
reported in the inspected counters. The attachment shadow copies occur earlier
in rendering.

Several early attempts are excluded. A native startup race started two guest
instances, which were stopped. Later measurement code moved CPU sampling out of
the frame capture interval after a trial included additional idle time. These
excluded results are marked in their local JSON. Settings currently displays a
snapshot but ignores automated navigation in both the original APK and native
boots. A captured main-thread stack waits in SystemConfiguration during startup.
Its non-animating samples are excluded pending diagnosis. About has not
yet been validated in this session.

Thermal service reports status zero in the inspected trials. The original Home
trial 2 begins at GPU temperatures 43.8–44.4 °C, while the combined local Home
trial begins at 38.7–39.0 °C. These are not matched cold-condition measurements.
App Library is closer, at 40.0–40.4 °C originally and 40.7–41.0 °C combined.
The report therefore treats the numbers as repeatable workload observations with
recorded thermal variation, rather than a controlled thermal benchmark.

Raw logs, full-resolution screenshots, certificates, and JSON results are under
`build/experiments/adreno710/`, which is deliberately untracked.

The combined XR10 local build presents 24.19 FPS in its Home trial and 10.39 FPS
in its App Library trial. Their delivery median/p95/p99 intervals are
32.8/64.1/268.5 ms and 90.9/108.9/134.1 ms respectively.
The final settled Settings screenshot has clean card corners and Apple Account
alpha. Control Center shows playback and slider glyphs, while several circular
control glyphs remain missing. A four-scene comparison image is stored locally as
`build/experiments/adreno710/before-after.png`. The images show the same device
and prepared iOS system across experiments. They are visual comparisons across
boots, with clock and transient content differences.

The diagnostic boot completes 255 traced command buffers with status zero,
including 818 render passes and 9,936 draws. It is separate from the timed trials.
Host observations of unambiguous submitted/completed records have a 56.74 ms
median over 118 samples. Repeated client/sequence keys across queues are excluded.
This observation interval is independent of CPU/GPU clock correlation.

## Scope of remaining work

A sustained 30 FPS has not been achieved. Ordered fetch substantially improves
Home Screen pacing and removes shadow traffic, while App Library remains slower.
Lowering the guest target to 30 or 60 Hz did not improve the tested scenes.
`gpu-host --mode` changes presentation dimensions only. Guest panel dimensions
remain hardcoded at 1170 × 2532 in `kernel/iokit.cpp`. Changing that host option
alone would not reduce the compositor's internal rendering work. A lower internal
resolution requires coordinated guest display metrics and rendering changes and
has not been implemented as a default.

The remaining glyph defects and unresponsive Settings startup prevent full
acceptance. The measured GPU durations, pass counts, and barrier counts support
continued renderer work, but do not isolate every kernel or shader's cost.
Unsupported ARM instruction trap frequency, synchronous IPC round-trip latency,
and per-compute-kernel GPU durations were not individually quantified. Host
work counts and runtime submission counters are available for that follow-up.
Per-command completion observations include queueing and recording costs and
are not used as per-shader GPU execution measurements.

## Modified components and upstream contribution

- `gpu/patches/metal2vulkan.patch` carries capability-based ordered fetch,
  visibility/observable-draw guards, XR10 plane reads and blending, cache retention,
  regression tests, and cache-version invalidation on the existing pins.
- `gpu/host/gpu-host.cpp` carries the upstream heap-query cache, graceful cache
  shutdown, new-frame tracing, and work counts when calibrated endpoints are absent.
- `kernel/iosurface.cpp` reports upstream's 64-byte plane and row alignment masks.
- `Gpu.java`, `Kernel.java`, and `scripts/boot-gpu.sh` carry upstream's backdrop
  render-pass and cache-shutdown behavior.
- `gpu/perf/boot-native.sh`, `gpu/perf/measure.py`, `gpu/env.sh`, and
  `scripts/test-gpu.sh` support repeatable rootless native iterations and capture.
- `tests/guest/metalfetch.m`, `tests/guest/metaltri.metal`, and
  `gpu/tests/fetch.sh` add rounded-card coverage and retain failed test logs.
- `.github/workflows/gpu-guest-tests.yml` builds the small Metal test programs on
  hosted macOS. The existing APK workflow builds the installable experimental APK.

The general ordering workaround should be contributed with #85, including the
Adreno 710 test results. XR10 support and caches already have upstream iDroid
commits and can be dropped from the fork's delta after a future merge. The
calibrated-timestamp fallback remains an independent contribution to the runtime
and its consumer. Its elapsed GPU duration and unavailable host correlation
remain separate in diagnostics. The generated shader artifact semantics bump
must accompany the XR10 codec changes when these patches are rebased.

## APK signing

The installed APK is `0.0-4eab040`, version code 107. Its certificate SHA-256 is
`e39be98e85b0926a2168ab4bcbc5559397fcb241738e425666151378b38d65b4`.
The previous Actions run generated its private key because `ANDROID_KEYSTORE`
was absent. That run retained the APK only. Its Go and Rust caches omit
`build/debug.keystore`, and no matching local key was found. The certificate
inside an APK cannot recover its signing private key.

A stable experimental key is now retained locally at `build/debug.keystore` and
in the fork's encrypted `ANDROID_KEYSTORE` secret. Its identity differs from the
installed APK. An in-place APK update therefore remains blocked. Native host
iterations can still run against the installed panel and prepared firmware.
Migration that uninstalls or clears the app requires the user's explicit consent.

## Hosted APK artifacts

The full macOS build succeeded for `db40298` at run `48550781596`. The package
retains application ID `dev.idroid.panel`, version code 114. Its SHA-256 is
`435ccf6d36884f128fbe1f6a2e98d4c7fc6fbbb8fca0eba7de220cdfb35490ad`.
The retained experimental signer's SHA-256 is
`71d94302558eb924eb1a46690dd53e151abbbc9b140ef90ba11d310a512a89bd`.
This differs from the installed version code 107's signer.

https://github.com/misshanya/iDroid/actions/runs/48550781596

```bash
gh run download 48556899025 -R misshanya/iDroid -n iDroid-ef1858e \
  -D build/artifacts/48556899025/download
APK=build/artifacts/48556899025/download/iDroid-ef1858e.apk
APKSIGNER="$HOME/Android/Sdk/build-tools/36.0.0/apksigner"
"$APKSIGNER" verify --print-certs "$APK"
adb shell pm path dev.idroid.panel
# Pull the returned base.apk path to compare its certificate.
"$APKSIGNER" verify --print-certs build/experiments/adreno710/installed.apk
# Use only when the installed certificate matches the new APK.
adb install -r "$APK"
```

For this installation the comparison fails. Retain the current app until a
separately authorized migration or a matching signing key becomes available.
The new APK's payload can be tested using `NATIVE_KERNEL` and `NATIVE_BUNDLE`
with `gpu/perf/boot-native.sh`. That test uses the installed Android panel and
its relay. It cannot verify the new APK's Java activity lifecycle or app-side
SIGTERM shutdown path end to end.

```bash
adb shell run-as dev.idroid.panel cat files/gpu-host.log > gpu-host.log
adb shell run-as dev.idroid.panel cat files/ikernel.log > ikernel.log
adb shell run-as dev.idroid.panel cat files/gpu-probe.log
rg 'rt-uncalibrated-gpu-times|listening on|first Vulkan frame|frames to the app' gpu-host.log
```

A successful probe does not establish UI rendering. Check fresh host and kernel
logs during continuous gestures, inspect the screenshots, and use the panel's
SurfaceFlinger layer for actual presentation intervals.

The final experiment was successfully built from `ef1858e` by run `48556899025`.
It includes the ordered-fetch workaround, XR10 input attachments and clear fix,
IOSurface alignment, heap-query cache, pipeline cache retention, backdrop render
passes, and uncalibrated-mode work counts. Its SHA-256 is
`2d98b35435ca20e3876ceaf5852f4184a8c08cddb1e55790ac813bea2ebacf11`.
Its package version code is 117 and its name is `0.0-ef1858e`. The certificate
matches the retained experimental key above and differs from the installed APK.
The full artifact is at `build/artifacts/48556899025/iDroid-ef1858e.apk`.

https://github.com/misshanya/iDroid/actions/runs/48556899025

## Final APK payload validation

The exact final APK kernel, GPU libraries and Metal bundle booted the existing
prepared iOS system on the POCO X6 5G through `run-as`. All eleven framebuffer
fetch matrix cases passed with zero incorrect pixels against the packaged GPU
library, including overlap, memoryless scratch, multiple attachments, blending,
clipping, IOSurfaces and rounded translucent cards.

| Active scene | SurfaceFlinger FPS | Presentation median / p95 / p99 buckets, ms | Delivery median / p95 / p99, ms |
| --- | ---: | --- | --- |
| Home trial 1 | 23.62 | 33 / 94 / 300 | 33.1 / 79.8 / 280.2 |
| Home trial 2 | 25.48 | 33 / 66 / 300 | 33.2 / 56.2 / 271.3 |
| App Library | 10.31 | 94 / 200 / 200 | 90.6 / 116.2 / 148.5 |

These are newly produced Vulkan frames and actual panel-layer presentation
statistics during sixteen seconds of continuous gestures. Idle samples and
panel refresh counts are excluded by the workload, and long frame gaps remain
in the reported distributions. The guest still animates at the original logical
display dimensions and requested 120 Hz. Both lower guest refresh targets were
less effective in the earlier trials.

The phone is running the final native payload through the developer path. Its
installed APK remains version 107. A later normal app boot restores that APK's
packaged binaries and bundle. Android rejected the data-preserving update due
to the certificate mismatch. Its exact output is retained in
`build/artifacts/48556899025/adb-install.txt`. No uninstall, data clear, firmware
download or re-preparation was performed.

Final artifact validation logs and screenshots are under
`build/artifacts/48556899025/`. `home-1`, `home-2` and `library-1` contain the
raw workload logs, thermal readings, before/after screenshots, per-process CPU
measurements and JSON results. `gpu-host.log` confirms unavailable clock
correlation, successful Vulkan initialization and fresh delivered frames.

The final Settings card corners and Apple Account alpha are visually corrected.
About remains unverified because General navigation still ignores automated
input, including on the restored original APK during this session. Several
Control Center circular-control glyphs remain missing. The final before/after
comparison is `build/artifacts/48556899025/before-after.png`. Sustained 30 FPS,
complete compositing correctness, and all acceptance criteria remain unmet.
The calibrated timestamp fallback and ordinary elapsed measurements continue to
work. CPU rendering fallback remains available if GPU initialization fails.
