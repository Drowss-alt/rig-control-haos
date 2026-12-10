#!/bin/sh
set -e

# Read options from Supervisor
OPTIONS_FILE="/data/options.json"

# Copy config from /app_configs if available (Supervisor UI storage)
ALT_CONFIG="/app_configs/73464637_rig-control-v2/options.json"
if [ -f "$ALT_CONFIG" ]; then
    echo "INFO: Copying config from $ALT_CONFIG to $OPTIONS_FILE"
    cp "$ALT_CONFIG" "$OPTIONS_FILE"
fi

if [ ! -f "$OPTIONS_FILE" ]; then
    echo "ERROR: $OPTIONS_FILE not found"
    exit 1
fi

export DISCORD_TOKEN=$(jq -r '.discord_token' "$OPTIONS_FILE")
export HA_URL=$(jq -r '.ha_url' "$OPTIONS_FILE")
export HA_TOKEN=$(jq -r '.ha_token' "$OPTIONS_FILE")
export PC_MAC=$(jq -r '.pc_mac' "$OPTIONS_FILE")
export ADMIN_USER_ID=$(jq -r '.admin_user_id' "$OPTIONS_FILE")
export IDLE_TIMEOUT_MINUTES=$(jq -r '.idle_timeout_minutes' "$OPTIONS_FILE")
export NOTIFY_BEFORE_SLEEP_MINUTES=$(jq -r '.notify_before_sleep_minutes' "$OPTIONS_FILE")

# Validate required options
if [ -z "$DISCORD_TOKEN" ] || [ "$DISCORD_TOKEN" = "null" ]; then
    echo "ERROR: discord_token not configured"
    exit 1
fi

if [ -z "$HA_TOKEN" ] || [ "$HA_TOKEN" = "null" ]; then
    echo "ERROR: ha_token not configured"
    exit 1
fi

echo "Starting Rig Control bot..."
exec python /app/bot.py