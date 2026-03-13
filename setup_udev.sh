#!/bin/bash

set -e

RULE_FILE="/etc/udev/rules.d/99-uinput.rules"

echo "Creating udev rule for uinput access..."
echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | doas tee "$RULE_FILE" > /dev/null

echo "Reloading udev rules..."
doas udevadm control --reload-rules
doas udevadm trigger

echo "Adding current user to 'input' group..."
doas usermod -aG input "$USER"

echo ""
echo "Done! Please log out and log back in for group changes to take effect."
echo "After re-login, verify with: groups \$USER"
