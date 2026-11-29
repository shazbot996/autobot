#!/usr/bin/env bash
# The NUC's mDNS name on the house's LAN: `branch.local`, so that a phone
# finds the deck without a hosts file.
#
# The mDNS server is Avahi (`avahi-daemon`), the system's own. This script
# sets it up, checks it and keeps it up; it serves nothing itself. Run it
# through the Makefile beside it: `make -C scripts` lists the commands.
#
#   status      say whether Avahi runs and whether NAME.local answers with
#               this machine's LAN address. Changes nothing. Exit 1 when the
#               name does not answer.
#   install     install Avahi when it is missing, have it announce NAME,
#               advertise the deck as an HTTPS service, have systemd restart
#               it when it fails, and enable and start it. Uses sudo.
#   uninstall   take back what `install` added. Avahi itself stays. Uses sudo.
#   restart     restart Avahi, as after a name conflict. Uses sudo.
#   logs        the end of Avahi's journal.
#
# NAME, PORT and SERVICE come from the environment; the Makefile sets them.
set -euo pipefail

NAME="${NAME:-branch}"
PORT="${PORT:-8443}"
SERVICE="${SERVICE:-autobot deck}"

UNIT=avahi-daemon
CONF=/etc/avahi/avahi-daemon.conf
SERVICE_FILE=/etc/avahi/services/autobot-deck.service
DROPIN_DIR=/etc/systemd/system/avahi-daemon.service.d
DROPIN="$DROPIN_DIR/autobot-restart.conf"
FQDN="$NAME.local"

say() { printf '%s\n' "$*"; }
fail() { printf 'mdns: %s\n' "$*" >&2; exit 1; }

have() { command -v "$1" >/dev/null 2>&1; }

# This machine's IPv4 addresses on its real interfaces: not loopback, not
# Docker's bridges and virtual pairs.
lan_addresses() {
    ip -4 -o addr show scope global 2>/dev/null |
        awk '$2 !~ /^(docker|br-|veth|virbr|tun|tap)/ { sub(/\/.*/, "", $4); print $4 }'
}

# The name Avahi announces now: `NAME`, or `NAME-2` after a conflict.
announced() {
    ps -o args= -C avahi-daemon 2>/dev/null |
        sed -n 's/.*running \[\(.*\)\].*/\1/p' | head -n 1
}

configured_name() {
    sed -n 's/^[[:space:]]*host-name[[:space:]]*=[[:space:]]*//p' "$CONF" 2>/dev/null | head -n 1
}

cmd_status() {
    local ok=0 active enabled now answer addresses restart

    if ! have avahi-daemon; then
        say "avahi:     not installed (make -C scripts install)"
        return 1
    fi
    active="$(systemctl is-active "$UNIT" 2>/dev/null || true)"
    enabled="$(systemctl is-enabled "$UNIT" 2>/dev/null || true)"
    restart="$(systemctl show "$UNIT" -p Restart --value 2>/dev/null || true)"
    say "avahi:     $active, $enabled at boot; restarted by systemd: ${restart:-no}"
    [ "$active" = active ] || ok=1

    now="$(announced)"
    say "announces: ${now:-nothing} (configured: $(configured_name || true))"
    if [ -n "$now" ] && [ "$now" != "$FQDN" ]; then
        say "           not $FQDN: another machine holds the name, or Avahi saw its"
        say "           own echo. Try: make -C scripts restart"
        ok=1
    fi

    addresses="$(lan_addresses | tr '\n' ' ')"
    say "addresses: ${addresses:-none}"

    if have avahi-resolve; then
        answer="$(avahi-resolve -4 -n "$FQDN" 2>/dev/null | awk '{ print $2 }' || true)"
        if [ -z "$answer" ]; then
            say "resolves:  $FQDN does not answer"
            ok=1
        elif printf '%s\n' $addresses | grep -qxF "$answer"; then
            say "resolves:  $FQDN -> $answer"
        else
            say "resolves:  $FQDN -> $answer, which is not an address of this machine"
            ok=1
        fi
    else
        say "resolves:  not checked: avahi-resolve is missing (package avahi-utils)"
    fi

    if [ -f "$SERVICE_FILE" ]; then
        say "service:   \"$SERVICE\" advertised as _https._tcp on port $(sed -n 's/.*<port>\(.*\)<\/port>.*/\1/p' "$SERVICE_FILE")"
    else
        say "service:   the deck is not advertised (make -C scripts install)"
    fi

    if [ "$ok" -eq 0 ]; then
        say "ok: a phone on this LAN reaches the deck at https://$FQDN:$PORT"
    fi
    return "$ok"
}

cmd_install() {
    if ! have avahi-daemon || ! have avahi-resolve; then
        say "installing avahi-daemon and avahi-utils"
        sudo apt-get install -y avahi-daemon avahi-utils
    fi

    # The name Avahi announces. Left alone when it is right already.
    if [ "$(configured_name)" != "$NAME" ]; then
        say "setting host-name=$NAME in $CONF (the old file is kept as $CONF.autobot-bak)"
        sudo cp -n "$CONF" "$CONF.autobot-bak"
        if grep -q '^[[:space:]]*#\?[[:space:]]*host-name[[:space:]]*=' "$CONF"; then
            sudo sed -i "0,/^[[:space:]]*#\?[[:space:]]*host-name[[:space:]]*=.*/s//host-name=$NAME/" "$CONF"
        else
            sudo sed -i "s/^\[server\]/[server]\nhost-name=$NAME/" "$CONF"
        fi
    fi

    # The deck, as a service a phone can browse for.
    say "writing $SERVICE_FILE"
    sudo tee "$SERVICE_FILE" >/dev/null <<EOF
<?xml version="1.0" standalone='no'?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<!-- Written by autobot's scripts/mdns.sh. `make -C scripts uninstall` removes it. -->
<service-group>
  <name>$SERVICE</name>
  <service>
    <type>_https._tcp</type>
    <port>$PORT</port>
  </service>
</service-group>
EOF

    # Kept up: systemd starts Avahi again when it fails.
    say "writing $DROPIN"
    sudo mkdir -p "$DROPIN_DIR"
    sudo tee "$DROPIN" >/dev/null <<EOF
# Written by autobot's scripts/mdns.sh. \`make -C scripts uninstall\` removes it.
[Service]
Restart=on-failure
RestartSec=5
EOF

    sudo systemctl daemon-reload
    sudo systemctl enable "$UNIT" >/dev/null
    sudo systemctl restart "$UNIT"
    sleep 3
    cmd_status
}

cmd_uninstall() {
    say "removing $SERVICE_FILE and $DROPIN"
    sudo rm -f "$SERVICE_FILE" "$DROPIN"
    sudo rmdir "$DROPIN_DIR" 2>/dev/null || true
    sudo systemctl daemon-reload
    sudo systemctl reload-or-restart "$UNIT"
    say "Avahi itself, and host-name in $CONF, are left as they are."
}

cmd_restart() {
    sudo systemctl restart "$UNIT"
    sleep 3
    cmd_status
}

cmd_logs() {
    journalctl -u "$UNIT" -n "${LINES_SHOWN:-40}" --no-pager
}

case "${1:-}" in
    status) cmd_status ;;
    install) cmd_install ;;
    uninstall) cmd_uninstall ;;
    restart) cmd_restart ;;
    logs) cmd_logs ;;
    *) fail "usage: mdns.sh status|install|uninstall|restart|logs" ;;
esac
