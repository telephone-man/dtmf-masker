#!/usr/bin/env sh
set -eu

usage() {
  cat <<'USAGE'
Usage: ./setup.sh [--force]
       ./setup.sh --sync

Creates a local .env from .env.example.
Existing files are left untouched unless --force is passed.
--sync is kept as a compatibility alias and leaves an existing .env unchanged.
USAGE
}

force=0
sync=0
case "${1:-}" in
  "")
    ;;
  --force)
    force=1
    ;;
  --sync)
    sync=1
    ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

root_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
dotenv="$root_dir/.env"
template="$root_dir/.env.example"

if [ "$sync" -eq 1 ]; then
  if [ ! -f "$dotenv" ]; then
    printf 'Cannot sync because .env does not exist. Run ./setup.sh first.\n' >&2
    exit 1
  fi
  printf 'Keeping existing .env\n'
elif [ -f "$dotenv" ] && [ "$force" -eq 0 ]; then
  printf 'Keeping existing .env\n'
else
  cp "$template" "$dotenv"
  printf 'Created .env from .env.example\n'
fi

cat <<EOF

Environment setup complete.

Review this local-only file before starting the stack:
  .env

Start the platform with:
  docker compose up --build
EOF
