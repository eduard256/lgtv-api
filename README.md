# LG TV Controller API

REST API for controlling LG WebOS TVs over the local network. Wake TVs via Wake-on-LAN, open a web player in the built-in browser, and turn them off -- all through simple HTTP endpoints.

Built on top of the [LG SSAP (Simple Service Access Protocol)](https://github.com/klattimer/LGWebOSRemote) WebSocket interface.

## Features

- Wake TV from standby via Wake-on-LAN
- Open any HLS/web player URL in the TV's built-in browser
- Simulate pointer click to activate playback
- Turn off TV remotely
- Multi-TV support with friendly identifiers

## Requirements

- Python 3.10+
- LG WebOS TV(s) on the same network
- TVs must be paired beforehand using [LGWebOSRemote](https://github.com/klattimer/LGWebOSRemote)

## Installation

```bash
pip install -r requirements.txt
```

### Pairing TVs

Before using the API, each TV must be paired:

```bash
pip install git+https://github.com/klattimer/LGWebOSRemote
lgtv --name MyTV --ssl auth <TV_IP> <TV_NAME>
```

Accept the pairing prompt on the TV screen. Config is saved to `~/.lgtv/config.json`.

## Configuration

Edit the `TV_REGISTRY` and `PLAYER_URL_TEMPLATE` in `main.py` to match your setup:

```python
TV_REGISTRY = {
    "kitchen": {"config_name": "TV_Config_Name", "description": "Kitchen TV"},
    "gym":     {"config_name": "TV3",            "description": "Gym TV"},
}

PLAYER_URL_TEMPLATE = "http://your-server/player.html?id={channel_id}&tv=1&autoplay=1"
```

## Running

### Development

```bash
uvicorn main:app --host 0.0.0.0 --port 2354
```

### Production (systemd)

```bash
sudo cp lgtv-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lgtv-api
```

## API Endpoints

### `POST /tv/play`

Wake the TV and start playing a channel.

```bash
curl -X POST http://localhost:2354/tv/play \
  -H "Content-Type: application/json" \
  -d '{"tv": "kitchen", "channel_id": 7}'
```

Response:
```json
{
  "status": "ok",
  "tv": "kitchen",
  "description": "Kitchen TV",
  "detail": "Playing channel 7"
}
```

### `POST /tv/off`

Turn off a TV.

```bash
curl -X POST http://localhost:2354/tv/off \
  -H "Content-Type: application/json" \
  -d '{"tv": "kitchen"}'
```

### `GET /tv/list`

List all registered TVs and their pairing status.

```bash
curl http://localhost:2354/tv/list
```

### Available TV identifiers

| ID | Description |
|----|-------------|
| `kitchen` | Kitchen TV |
| `vadim` | Vadim's TV |
| `gym` | Gym TV |

## API Docs

Interactive Swagger UI is available at `http://<host>:2354/docs`.

## License

MIT
