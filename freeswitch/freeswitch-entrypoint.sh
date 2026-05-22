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

FREESWITCH_LOCAL_IP=${FREESWITCH_LOCAL_IP:-$(discover_container_ip)}
FREESWITCH_LOCAL_IP=${FREESWITCH_LOCAL_IP:-127.0.0.1}
FREESWITCH_ESL_PORT=${FREESWITCH_ESL_PORT:-8021}
FREESWITCH_ESL_PASSWORD=${FREESWITCH_ESL_PASSWORD:-freeswitch}
FREESWITCH_CONSOLE_LOGLEVEL=${FREESWITCH_CONSOLE_LOGLEVEL:-notice}
FREESWITCH_CORE_LOGLEVEL=${FREESWITCH_CORE_LOGLEVEL:-notice}

echo "FreeSWITCH bind IP: ${FREESWITCH_LOCAL_IP}"

cp -r /usr/local/freeswitch/conf.template/* /usr/local/freeswitch/conf/
sed -i \
  -e "s|{{FREESWITCH_LOCAL_IP}}|$(render_value "$FREESWITCH_LOCAL_IP")|g" \
  /usr/local/freeswitch/conf/vars.xml
sed -i \
  -e "s|{{FREESWITCH_ESL_PORT}}|$(render_value "$FREESWITCH_ESL_PORT")|g" \
  -e "s|{{FREESWITCH_ESL_PASSWORD}}|$(render_value "$FREESWITCH_ESL_PASSWORD")|g" \
  /usr/local/freeswitch/conf/autoload_configs/event_socket.conf.xml
sed -i \
  -e "s|{{FREESWITCH_CONSOLE_LOGLEVEL}}|$(render_value "$FREESWITCH_CONSOLE_LOGLEVEL")|g" \
  /usr/local/freeswitch/conf/autoload_configs/console.conf.xml
sed -i \
  -e "s|{{FREESWITCH_CORE_LOGLEVEL}}|$(render_value "$FREESWITCH_CORE_LOGLEVEL")|g" \
  /usr/local/freeswitch/conf/autoload_configs/switch.conf.xml

if grep -R "{{" /usr/local/freeswitch/conf >/dev/null 2>&1; then
  echo "Unresolved FreeSWITCH config placeholders remain:" >&2
  grep -R "{{" /usr/local/freeswitch/conf >&2 || true
  exit 1
fi

echo "Starting FreeSWITCH..."
exec /usr/local/freeswitch/bin/freeswitch
