#!/bin/sh
# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
set -eu

script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
env_file="$script_dir/.env"

if ! command -v docker >/dev/null 2>&1; then
    printf 'Docker is required on the deployment host.\n' >&2
    exit 127
fi
docker compose version >/dev/null

if [ ! -f "$env_file" ]; then
    authcode=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
    [ "${#authcode}" -eq 48 ] || exit 1
    (
        umask 077
        set -C
        printf 'TG_SIGNER_GUI_AUTHCODE=%s\nTG_SIGNER_BIND_HOST=127.0.0.1\nTG_SIGNER_WEB_PORT=8080\nTG_ACCOUNT=my_account\n' "$authcode" > "$env_file"
    )
    printf 'Created docker/.env; the panel access code is saved there.\n'
fi

compose() {
    docker compose --env-file "$env_file" -f "$script_dir/compose.proxy.yml" "$@"
}

case "${1:-start}" in
    start|hourly|update)
        compose up -d --build
        ;;
    stop)
        compose stop tg-signer
        ;;
    stop-hourly)
        printf 'Pause check-in tasks in the web panel. To stop the container, run: sh docker/deploy.sh stop\n' >&2
        exit 2
        ;;
    status)
        compose ps -a
        ;;
    logs)
        compose logs --tail=100 -f tg-signer
        ;;
    *)
        printf 'Usage: sh docker/deploy.sh {start|hourly|update|stop|status|logs}\n' >&2
        exit 2
        ;;
esac
