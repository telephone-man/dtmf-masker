#!/bin/sh
set -e

load_config_file() {
  if [ -z "${CONFIG_FILE:-}" ]; then
    return
  fi

  if [ "${CONFIG_FILE_LOADED:-}" = "1" ]; then
    return
  fi

  if [ ! -r "${CONFIG_FILE}" ]; then
    echo "CONFIG_FILE points to '${CONFIG_FILE}', but the file is missing or unreadable." >&2
    exit 1
  fi

  set -a
  # shellcheck disable=SC1090
  . "${CONFIG_FILE}"
  set +a

  export CONFIG_FILE_LOADED=1
}

load_config_file

exec "$@"
