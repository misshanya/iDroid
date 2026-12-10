#!/system/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# scripts/test-gpu.sh --script gpu/tests/fetch.sh
set -eu
host_start
trap host_stop EXIT
: > guest.log
failures=0
for shape in \
 '256 256 80 4 3' \
 '256 256 115 4 3 1' \
 '256 256 80 4 3 0 0 1 0 0 0 0 0 0 0 0 0 1' \
 '256 256 115 4 3 0 0 0 0 0 0 0 0 0 0 0 0 1' \
 '256 256 80 4 3 0 1 1' \
 '256 256 80 4 3 0 1 1 0 0 0 0 1' \
 '256 256 80 4 3 0 1 1 0 0 1 0 1' \
 '256 256 80 4 3 0 1 1 0 1' \
 '256 256 80 4 3 0 1 1 0 0 1 0 1 1' \
 '256 256 80 4 3 0 1 1 0 0 1 0 1 0 1 4' \
 '1168 2528 80 1 2 0 1 1 0 0 1 0 1 0 1 0 30'; do
  echo "metalfetch $shape" | tee -a guest.log
  # Deliberate word splitting of the numeric matrix above.
  $IK --root "$ROOT" --scratch "$T/s0" --panel-port 0 --gpu "$SOCKET" \
    /usr/local/bin/metalfetch $shape >> guest.log 2>&1 || failures=$((failures+1))
done
cat guest.log
[ "$failures" -eq 0 ]
