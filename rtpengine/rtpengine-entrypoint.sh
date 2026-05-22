#!/bin/sh
set -e

discover_container_ip() {
  ip=

  ip=$(hostname -i 2>/dev/null | awk '{print $1}' || true)
  if [ -n "$ip" ] && [ "$ip" != "127.0.0.1" ]; then
    echo "$ip"
    return
  fi

  if command -v ip >/dev/null 2>&1; then
    ip=$(ip -4 route get 1 2>/dev/null | awk '/src/ {print $7; exit}' || true)
  fi
  echo "$ip"
}

render_value() {
  printf '%s' "$1" | sed -e 's/[|&]/\\&/g'
}

RTPENGINE_BIND_IP=${RTPENGINE_BIND_IP:-$(discover_container_ip)}
RTPENGINE_BIND_IP=${RTPENGINE_BIND_IP:-127.0.0.1}
RTPENGINE_ADVERTISED_IP=${RTPENGINE_ADVERTISED_IP:-127.0.0.1}
RTPENGINE_RTP_PORT_START=${RTPENGINE_RTP_PORT_START:-31000}
RTPENGINE_RTP_PORT_END=${RTPENGINE_RTP_PORT_END:-31200}

echo "RTPengine bind IP: ${RTPENGINE_BIND_IP}"
echo "RTPengine advertised IP: ${RTPENGINE_ADVERTISED_IP}"

cp /etc/rtpengine.conf.template /etc/rtpengine/rtpengine.conf
sed -i \
  -e "s|{{RTPENGINE_BIND_IP}}|$(render_value "$RTPENGINE_BIND_IP")|g" \
  -e "s|{{RTPENGINE_ADVERTISED_IP}}|$(render_value "$RTPENGINE_ADVERTISED_IP")|g" \
  -e "s|{{RTPENGINE_RTP_PORT_START}}|$(render_value "$RTPENGINE_RTP_PORT_START")|g" \
  -e "s|{{RTPENGINE_RTP_PORT_END}}|$(render_value "$RTPENGINE_RTP_PORT_END")|g" \
  /etc/rtpengine/rtpengine.conf

if grep "{{" /etc/rtpengine/rtpengine.conf >/dev/null 2>&1; then
  echo "Unresolved RTPengine config placeholders remain:" >&2
  grep "{{" /etc/rtpengine/rtpengine.conf >&2 || true
  exit 1
fi

echo "Starting RTPengine..."
exec /usr/bin/rtpengine --config-file=/etc/rtpengine/rtpengine.conf
