#!/usr/bin/env bash
# spark-b9-host-preflight.sh — Feasibility B9 host privacy gate (operator / appliance GA).
#
# Independent of the Spark process: proves swap / hibernation / core dumps cannot
# write KV to disk before claiming "forgets everything".
#
# Codes match projects/spark/src/spark/hostguard/assertions.py:
#   swap_enabled | hibernation_available | coredumps_enabled
#   (+ *_unknown when the host cannot be inspected)
#
# Runtime also fail-closes via ZeroPersistenceAuditor at Spark start — this script
# is the ops preflight for appliance GA and campus checks.
#
# Usage: bash ops/spark-b9-host-preflight.sh
# Exit:  0 = compliant; non-zero = violation count
set -u

ok=0
fail=0

pass() {
  echo "PASS  $1${2:+ — $2}"
  ok=$((ok + 1))
}

fail_code() {
  # $1 = hostguard code, $2 = detail
  echo "FAIL  $1${2:+ — $2}"
  fail=$((fail + 1))
}

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "spark-b9-host-preflight: Linux appliance hosts only (got $(uname -s))"
  echo "  Runtime hostguard still fail-closes on Linux Spark boot."
  exit 0
fi

# --- swap ---
swap_show=""
if command -v swapon >/dev/null 2>&1; then
  swap_show="$(swapon --show --noheadings 2>/dev/null || true)"
fi
swap_total_kb=""
if [[ -r /proc/meminfo ]]; then
  swap_total_kb="$(awk '/^SwapTotal:/ {print $2}' /proc/meminfo)"
fi

if [[ -z "${swap_total_kb}" && -z "${swap_show}" ]]; then
  fail_code "swap_unknown" "/proc/meminfo or swapon unreadable"
elif [[ -n "${swap_show}" ]] || [[ -n "${swap_total_kb}" && "${swap_total_kb}" != "0" ]]; then
  fail_code "swap_enabled" "SwapTotal=${swap_total_kb:-?}kB swapon=$(echo "${swap_show}" | tr '\n' ' ' | head -c 120)"
else
  pass "swap_disabled" "SwapTotal=0"
fi

# --- hibernation (kernel lists 'disk' in /sys/power/state) ---
power_state="/sys/power/state"
if [[ ! -r "${power_state}" ]]; then
  fail_code "hibernation_unknown" "${power_state} unreadable"
else
  states="$(tr -s '[:space:]' ' ' <"${power_state}")"
  if echo " ${states} " | grep -q ' disk '; then
    # Masked systemd targets are advisory; kernel capability is the hard signal.
    fail_code "hibernation_available" "states=${states}"
  else
    pass "hibernation_masked" "states=${states}"
  fi
fi

# --- core dumps (soft RLIMIT_CORE == 0) ---
core_soft="$(ulimit -c 2>/dev/null || echo unknown)"
if [[ "${core_soft}" == "unknown" ]]; then
  fail_code "coredumps_unknown" "ulimit -c failed"
elif [[ "${core_soft}" == "0" ]]; then
  pass "coredumps_disabled" "ulimit -c=0"
else
  fail_code "coredumps_enabled" "ulimit -c=${core_soft} (need 0)"
fi

echo "b9-preflight: ${ok} ok, ${fail} fail"
exit "${fail}"
