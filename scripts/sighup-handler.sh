#!/usr/bin/env sh

# s6-svscan runs this on SIGHUP. Forward the signal to IRRd, which reloads
# its configuration, then preserve s6-svscan's default rescan/prune action.
s6-svc -h /run/service/svc-irrd || true
exec s6-svscanctl -a /run/service
