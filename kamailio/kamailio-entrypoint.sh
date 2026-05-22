#!/bin/sh
set -e

discover_primary_ip() {
  local ip
  ip=$(hostname -i 2>/dev/null || true)
  ip=$(printf '%s\n' "$ip" | awk '{print $1}')
  if [ -z "$ip" ] || [ "$ip" = "127.0.0.1" ]; then
    if command -v ip >/dev/null 2>&1; then
      ip=$(ip -4 route get 1 2>/dev/null | awk '/src/ {print $7; exit}' || true)
    fi
  fi
  echo "$ip"
}

wait_for_dns() {
  local name
  local timeout_seconds
  local attempts
  local i
  name=$1
  timeout_seconds=${2:-2}

  if ! command -v getent >/dev/null 2>&1; then
    echo "getent not available; skipping DNS wait for ${name}"
    return 0
  fi

  attempts=$((timeout_seconds * 2))
  if [ "$attempts" -lt 1 ]; then
    attempts=1
  fi

  i=0
  while [ "$i" -lt "$attempts" ]; do
    if getent hosts "$name" >/dev/null 2>&1; then
      echo "DNS resolved for ${name}"
      return 0
    fi
    i=$((i + 1))
    sleep 0.5
  done

  echo "Timed out waiting for DNS for ${name} after ${timeout_seconds}s."
  return 1
}

is_truthy() {
  case "${1:-}" in
    1|true|TRUE|yes|YES|on|ON) return 0 ;;
    *) return 1 ;;
  esac
}

progress_log() {
  if is_truthy "${KAMAILIO_VALIDATE_ONLY:-0}" || is_truthy "${KAMAILIO_VALIDATE_PROGRESS:-0}"; then
    printf '[kamailio-validate] %s\n' "$*"
  else
    printf '%s\n' "$*"
  fi
}

extract_rtpengine_hosts() {
  local sock
  local host
  printf '%s\n' "${RTPENGINE_SOCK:-}" | tr ' ' '\n' | while read -r sock; do
    [ -z "$sock" ] && continue
    sock=${sock%%;*}
    sock=${sock%%=*}
    case "$sock" in
      unix:*) continue ;;
    esac

    sock=${sock#*:}
    [ -z "$sock" ] && continue

    if [ "${sock#\[}" != "$sock" ]; then
      host=${sock%%]*}
      host=${host#\[}
    else
      case "$sock" in
        *:*) host=${sock%:*} ;;
        *) host=$sock ;;
      esac
    fi

    [ -n "$host" ] && printf '%s\n' "$host"
  done | awk 'NF && !seen[$0]++ {print}'
}

print_rtpengine_dns_diagnostics() {
  local resolved_hosts
  local failed_hosts
  resolved_hosts=$1
  failed_hosts=$2

  echo "RTPENGINE_SOCK=${RTPENGINE_SOCK}"
  echo "Failed RTPEngine hostnames:${failed_hosts}"
  if [ -r /etc/resolv.conf ]; then
    echo "=== /etc/resolv.conf ==="
    cat /etc/resolv.conf
    echo "========================"
  else
    echo "/etc/resolv.conf is not readable."
  fi

  if [ -n "$resolved_hosts" ]; then
    echo "getent hosts for resolved RTPEngine names:"
    for host in $resolved_hosts; do
      getent hosts "$host" || true
    done
  fi
}

validate_rtpengine_dns() {
  local timeout_seconds
  local strict_mode
  local hosts
  local resolved_hosts
  local failed_hosts
  local host

  timeout_seconds=${DNS_WAIT_TIMEOUT:-2}
  strict_mode=${RTPENGINE_DNS_STRICT:-1}

  if ! command -v getent >/dev/null 2>&1; then
    echo "getent not available; skipping RTPEngine DNS validation."
    return 0
  fi

  hosts=$(extract_rtpengine_hosts)
  if [ -z "$hosts" ]; then
    echo "No RTPEngine hostnames found in RTPENGINE_SOCK; skipping DNS validation."
    return 0
  fi

  echo "Validating RTPEngine DNS (${timeout_seconds}s per host)..."
  for host in $hosts; do
    if wait_for_dns "$host" "$timeout_seconds"; then
      resolved_hosts="${resolved_hosts} ${host}"
    else
      failed_hosts="${failed_hosts} ${host}"
    fi
  done

  if [ -n "$failed_hosts" ]; then
    echo "RTPEngine DNS resolution failed:${failed_hosts}"
    if is_truthy "$strict_mode"; then
      print_rtpengine_dns_diagnostics "$resolved_hosts" "$failed_hosts"
      exit 1
    fi
    echo "Continuing because RTPENGINE_DNS_STRICT=${strict_mode}."
  fi
}

# This script renders the runtime config, validates it, and starts Kamailio.

KAMAILIO_ADVERTISED_IP=${KAMAILIO_ADVERTISED_IP:-127.0.0.1}
KAMAILIO_HOST_SIP_PORT=${KAMAILIO_HOST_SIP_PORT:-15060}
KAMAILIO_HOST_WS_PORT=${KAMAILIO_HOST_WS_PORT:-15066}
KAMAILIO_DEBUG_LEVEL=${KAMAILIO_DEBUG_LEVEL:-0}
KAMAILIO_SIP_BODY_LOGGING=${KAMAILIO_SIP_BODY_LOGGING:-0}
KAMAILIO_SIPDUMP_ENABLE=${KAMAILIO_SIPDUMP_ENABLE:-0}
KAMAILIO_SIPTRACE_ENABLE=${KAMAILIO_SIPTRACE_ENABLE:-0}
if [ -z "${RTPENGINE_SOCK:-}" ]; then
  RTPENGINE_SOCK="udp:rtpengine:2223"
fi

export KAMAILIO_ADVERTISED_IP
export KAMAILIO_HOST_SIP_PORT
export KAMAILIO_HOST_WS_PORT
export KAMAILIO_DEBUG_LEVEL
export KAMAILIO_SIP_BODY_LOGGING
export KAMAILIO_SIPDUMP_ENABLE
export KAMAILIO_SIPTRACE_ENABLE
export RTPENGINE_SOCK

PRIMARY_IP=${KAMAILIO_BIND_IP:-$(discover_primary_ip)}
if [ -z "$PRIMARY_IP" ] || [ "$PRIMARY_IP" = "0.0.0.0" ]; then
  PRIMARY_IP=$(discover_primary_ip)
fi
PRIMARY_IP=${PRIMARY_IP:-127.0.0.1}
KAMAILIO_BIND_IP=$PRIMARY_IP

progress_log "Kamailio bind IP: ${KAMAILIO_BIND_IP}"
progress_log "Kamailio advertised IP: ${KAMAILIO_ADVERTISED_IP}"
progress_log "Kamailio advertised SIP port: ${KAMAILIO_HOST_SIP_PORT}"
progress_log "Kamailio advertised WebSocket port: ${KAMAILIO_HOST_WS_PORT}"

progress_log "Preparing runtime directories..."
DEFAULT_RUNTIME_DIR=${KAMAILIO_RUNTIME_DIR:-/var/run/kamailio}
RUNTIME_DIR="${DEFAULT_RUNTIME_DIR}"
if ! mkdir -p "${RUNTIME_DIR}"; then
  progress_log "Unable to create ${RUNTIME_DIR}; falling back to /tmp/kamailio"
  RUNTIME_DIR=/tmp/kamailio
  mkdir -p "${RUNTIME_DIR}"
fi
KAMAILIO_RUNTIME_DIR="${RUNTIME_DIR}"
KAMAILIO_CFG_TEMPLATE=/etc/kamailio/kamailio.cfg
KAMAILIO_CFG_RUNTIME=${KAMAILIO_RUNTIME_DIR}/kamailio.cfg

render_kamailio_config() {
  local render_target
  local token
  local value
  local escaped_value

  progress_log "Preparing runtime Kamailio config from template..."
  rm -rf "${KAMAILIO_RUNTIME_DIR}/config"
  mkdir -p "${KAMAILIO_RUNTIME_DIR}/config"
  cp -R /etc/kamailio/config/. "${KAMAILIO_RUNTIME_DIR}/config/"
  cp "${KAMAILIO_CFG_TEMPLATE}" "${KAMAILIO_CFG_RUNTIME}"

  progress_log "Replacing env vars in Kamailio config..."
  for render_target in "${KAMAILIO_CFG_RUNTIME}" "${KAMAILIO_RUNTIME_DIR}"/config/*.cfg; do
    for token in \
      KAMAILIO_ADVERTISED_IP \
      KAMAILIO_HOST_SIP_PORT \
      KAMAILIO_HOST_WS_PORT \
      KAMAILIO_BIND_IP \
      KAMAILIO_DEBUG_LEVEL \
      KAMAILIO_SIP_BODY_LOGGING \
      KAMAILIO_SIPDUMP_ENABLE \
      KAMAILIO_SIPTRACE_ENABLE \
      RTPENGINE_SOCK
    do
      eval "value=\${$token:-}"
      escaped_value=$(printf '%s' "$value" | sed -e 's/[|&]/\\&/g')
      sed -i -e "s|{{$token}}|${escaped_value}|g" "${render_target}"
    done
  done

  if grep -R "{{" "${KAMAILIO_CFG_RUNTIME}" "${KAMAILIO_RUNTIME_DIR}/config" >/dev/null 2>&1; then
    echo "Unresolved Kamailio config placeholders remain:" >&2
    grep -R "{{" "${KAMAILIO_CFG_RUNTIME}" "${KAMAILIO_RUNTIME_DIR}/config" >&2 || true
    exit 1
  fi

  progress_log "Rendered config summary:"
  grep listen "${KAMAILIO_CFG_RUNTIME}" || true
  grep rtpengine_sock "${KAMAILIO_CFG_RUNTIME}" || true
  progress_log "End rendered config summary"

  if ! is_truthy "${KAMAILIO_VALIDATE_ONLY:-0}"; then
    echo "Starting Kamailio with the following environment variables:"
    echo "  KAMAILIO_ADVERTISED_IP = ${KAMAILIO_ADVERTISED_IP}"
    echo "  KAMAILIO_HOST_SIP_PORT = ${KAMAILIO_HOST_SIP_PORT}"
    echo "  KAMAILIO_HOST_WS_PORT = ${KAMAILIO_HOST_WS_PORT}"
    echo "  KAMAILIO_BIND_IP = ${KAMAILIO_BIND_IP}"
  fi
}

validate_kamailio_config() {
  progress_log "Running kamailio -c"
  kamailio -c -f "${KAMAILIO_CFG_RUNTIME}"
  progress_log "Kamailio config validation passed."
}

if is_truthy "${KAMAILIO_VALIDATE_ONLY:-0}"; then
  progress_log "KAMAILIO_VALIDATE_ONLY enabled; rendering and validating config without DB/bootstrap."
  render_kamailio_config
  validate_kamailio_config
  exit 0
fi

DNS_WAIT_TIMEOUT=${KAMAILIO_DNS_WAIT_TIMEOUT:-2}
wait_for_dns "freeswitch" "${DNS_WAIT_TIMEOUT}" || true
validate_rtpengine_dns

render_kamailio_config
validate_kamailio_config

term_handler() {
  if [ -n "${KAMAILIO_PID:-}" ] && kill -0 "$KAMAILIO_PID" 2>/dev/null; then
    kill -TERM "$KAMAILIO_PID"
    wait "$KAMAILIO_PID" || true
  fi
  exit 0
}

trap term_handler INT TERM

echo "Starting Kamailio..."
kamailio -DD -E -f "${KAMAILIO_CFG_RUNTIME}" &
KAMAILIO_PID=$!

wait "$KAMAILIO_PID"
