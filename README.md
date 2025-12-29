# Logcord

**Logcord** is a lightweight Discord bot that receives Docker container logs via `syslog` (UDP) and forwards them to specific Discord channels.  
It supports real-time filtering using Regex patterns, which can be managed directly through Discord commands.

## Features

* **Automatic Channel Creation**: When a new container sends logs, the bot automatically creates a text channel named after the container.
* **Real-time Filtering**: Log messages are filtered based on Regex patterns before being sent to Discord.
* **Discord Management**: Add or remove filter patterns using simple chat commands (`!include`, `!match`, etc.).
* **Smart buffering**: Messages are buffered and sent in chunks to avoid hitting Discord API rate limits.
* **Configuration Persistence**: Channel mappings and filter patterns are saved to a local YAML file.

## Prerequisites

1.  **Docker & Docker Compose** installed.
2.  **Discord Bot Token**.
    * Create a bot at the [Discord Developer Portal](https://discord.com/developers/applications).
    * **Important**: You must enable **Message Content Intent** under the "Bot" tab.
    * **Permissions**: The bot requires `Manage Channels` and `Send Messages`.
    * For a detailed step-by-step guide on creating a bot and getting a token, please refer to the [discord.py Documentation](https://discordpy.readthedocs.io/en/stable/discord.html).

## Installation (Docker Compose)

This project is designed to be run using Docker Compose.

### 1. Directory Setup
Create a folder for your project and create the following files inside it.

### 2. Create `docker-compose.yml`
```yaml
services:
  logcord:
    image: tinylab723/logcord:latest
    container_name: logcord
    restart: unless-stopped
    ports:
      - "5514:5514/udp"
    environment:
      - DISCORD_BOT_TOKEN= "YOUR_DISCORD_BOT_TOKEN" 
    volumes:
      - ./logcord.yaml:/app/logcord.yaml
```
### 3. Create `logcord.yaml`
Create an empty file named logcord.yaml in the same directory.  
If you already have a logcord.yaml file, simply place it in the same directory to restore your configuration.

### 4. Configure Client Containers
To send logs from other containers to Logcord, you must configure the `logging` driver in their `docker-compose.yml`.  
Add the `logging` section to the services you want to monitor.  
Example with `hello-world`:
```yaml
services:
  hello:
    image: hello-world
    logging:
      driver: 'syslog'
      options:
        syslog-address: 'udp://[YOUR_BOT_IP:PORT]'
        mode: 'non-blocking'
        tag: '{{.Name}}'    #'tag' determines the Discord channel name
        max-buffer-size: '4m'
        syslog-format: 'rfc5424'
```

### 5. Run the bot
```Bash
docker compose up -d
```

## Discord Commands

Commands must be typed inside the specific channel belonging to the container you want to configure.

### `!include <keyword>`
Adds a simple keyword filter. Only logs containing this keyword will be shown.
* **Example**: `!include ERROR`
* **Effect**: Adds the pattern `.*ERROR.*`.

### `!match <regex>`
Adds a raw Regular Expression pattern.
* **Example**: `!match ^\[CRITICAL\]`
* **Effect**: Adds the pattern `^\[CRITICAL\]`.

### `!pattern_show`
Displays the list of currently active filter patterns for the current channel.

### `!pattern_del [index]`
Deletes filter patterns.
* **`!pattern_del`**: Deletes **ALL** patterns and resets to `.*` (show all logs).
* **`!pattern_del 1`**: Deletes the pattern at index 1 (use `!pattern_show` to see indexes).