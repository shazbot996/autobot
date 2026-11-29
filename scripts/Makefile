# The NUC's mDNS name on the house's LAN, through Avahi: `scripts/mdns.sh`.
# Run from the repository root as `make -C scripts <target>`.

# The name announced, as NAME.local, and the deck's port and service name.
NAME ?= branch
PORT ?= 8443
SERVICE ?= autobot deck

MDNS = NAME="$(NAME)" PORT="$(PORT)" SERVICE="$(SERVICE)" bash ./mdns.sh

.DEFAULT_GOAL := help
.PHONY: help status install uninstall restart logs

help: ## List these commands
	@awk 'BEGIN { FS = ":.*## " } /^[a-z-]+:.*## / { printf "  %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

status: ## Say whether Avahi runs and NAME.local answers with this machine's address; changes nothing
	@$(MDNS) status

install: ## Set Avahi up: announce NAME.local, advertise the deck, restart on failure, start at boot (sudo)
	@$(MDNS) install

uninstall: ## Take back what install added; Avahi itself stays (sudo)
	@$(MDNS) uninstall

restart: ## Restart Avahi, as after a name conflict (sudo)
	@$(MDNS) restart

logs: ## Print the end of Avahi's journal
	@$(MDNS) logs
