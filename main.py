import asyncio
import json
import ssl
import time
from contextlib import asynccontextmanager

import websocket
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from wakeonlan import send_magic_packet


# --- TV Registry ---

CONFIG_PATH = "/home/user/.lgtv/config.json"
PLAYER_URL_TEMPLATE = "http://10.0.1.100/player.html?id={channel_id}&tv=1&resume=1&fullscreen=1&autoplay=1"

# Mapping of friendly TV identifiers to lgtv config names
TV_REGISTRY = {
    "kitchen": {
        "config_name": "\u0422\u0435\u043b\u0435\u0432\u0438\u0437\u043e\u0440",
        "description": "Kitchen TV",
    },
    "vadim": {
        "config_name": "TV2",
        "description": "Vadim's TV",
    },
    "gym": {
        "config_name": "TV3",
        "description": "Gym TV",
    },
}

# Delays (seconds)
WAKE_DELAY = 15  # Wait after WoL for TV to boot
CLICK_DELAY = 10  # Wait after opening URL before clicking


def load_tv_config():
    """Load lgtv config file and return parsed JSON."""
    with open(CONFIG_PATH) as f:
        return json.load(f)


def get_tv_info(tv_id: str) -> dict:
    """Get TV connection info by friendly identifier."""
    if tv_id not in TV_REGISTRY:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown TV: {tv_id}. Available: {list(TV_REGISTRY.keys())}",
        )

    registry_entry = TV_REGISTRY[tv_id]
    config_name = registry_entry["config_name"]
    config = load_tv_config()

    if config_name not in config:
        raise HTTPException(
            status_code=500,
            detail=f"TV '{tv_id}' ({config_name}) not found in lgtv config. Re-pair needed.",
        )

    tv_data = config[config_name]
    return {
        "ip": tv_data["ip"],
        "mac": tv_data["mac"],
        "key": tv_data["key"],
        "config_name": config_name,
        "description": registry_entry["description"],
    }


# --- LG TV WebSocket Control ---

def _create_ssl_context():
    """Create SSL context that ignores certificate verification (self-signed on TV)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _get_hello_payload(client_key: str) -> str:
    """Build SSAP handshake payload."""
    from LGTV.payload import hello_data
    hello_data["payload"]["client-key"] = client_key
    return json.dumps(hello_data)


def wake_tv(mac: str, ip: str):
    """Send Wake-on-LAN magic packet to the TV."""
    send_magic_packet(mac, ip_address=ip)


def open_browser_url(ip: str, key: str, url: str):
    """Open a URL in the TV's built-in browser via SSAP."""
    ws_url = f"wss://{ip}:3001/"
    ws = websocket.create_connection(
        ws_url,
        sslopt={"cert_reqs": ssl.CERT_NONE},
        suppress_origin=True,
        timeout=10,
    )
    try:
        ws.send(_get_hello_payload(key))
        ws.recv()  # handshake response

        msg = json.dumps({
            "id": "open",
            "type": "request",
            "uri": "ssap://system.launcher/open",
            "payload": json.dumps({"target": url}),
        })
        ws.send(msg)
        resp = json.loads(ws.recv())
        return resp
    finally:
        ws.close()


def click_bottom_right(ip: str, key: str):
    """Move the pointer to bottom-right corner and click."""
    ws_url = f"wss://{ip}:3001/"
    ws = websocket.create_connection(
        ws_url,
        sslopt={"cert_reqs": ssl.CERT_NONE},
        suppress_origin=True,
        timeout=10,
    )
    try:
        ws.send(_get_hello_payload(key))
        ws.recv()

        # Request pointer input socket
        ws.send(json.dumps({
            "id": "pointer",
            "type": "request",
            "uri": "ssap://com.webos.service.networkinput/getPointerInputSocket",
        }))
        resp = json.loads(ws.recv())
        pointer_url = resp["payload"]["socketPath"]

        ws_pointer = websocket.create_connection(
            pointer_url,
            sslopt={"cert_reqs": ssl.CERT_NONE},
            suppress_origin=True,
            timeout=10,
        )
        try:
            # Move cursor to bottom-right
            for _ in range(80):
                ws_pointer.send("type:move\ndx:50\ndy:50\ndown:0\n\n")
                time.sleep(0.01)
            time.sleep(0.3)

            # Click
            ws_pointer.send("type:click\n\n")
            time.sleep(0.5)
        finally:
            ws_pointer.close()
    finally:
        ws.close()


def turn_off_tv(ip: str, key: str):
    """Turn off the TV via SSAP."""
    ws_url = f"wss://{ip}:3001/"
    ws = websocket.create_connection(
        ws_url,
        sslopt={"cert_reqs": ssl.CERT_NONE},
        suppress_origin=True,
        timeout=10,
    )
    try:
        ws.send(_get_hello_payload(key))
        ws.recv()

        ws.send(json.dumps({
            "id": "off",
            "type": "request",
            "uri": "ssap://system/turnOff",
        }))
        resp = json.loads(ws.recv())
        return resp
    finally:
        ws.close()


# --- FastAPI App ---

app = FastAPI(
    title="LG TV Controller API",
    description="REST API for controlling LG WebOS TVs: wake, open player, turn off.",
    version="1.0.0",
)


class PlayRequest(BaseModel):
    tv: str
    channel_id: int


class TvRequest(BaseModel):
    tv: str


class TvResponse(BaseModel):
    status: str
    tv: str
    description: str
    detail: str | None = None


@app.post("/tv/play", response_model=TvResponse)
async def play_on_tv(req: PlayRequest):
    """
    Wake the TV, open the player with the specified channel, and click to start playback.

    Steps:
    1. Send Wake-on-LAN packet
    2. Wait for TV to boot (15s)
    3. Open player URL in the TV browser
    4. Wait for page to load (10s)
    5. Click to activate playback
    """
    tv_info = get_tv_info(req.tv)
    url = PLAYER_URL_TEMPLATE.format(channel_id=req.channel_id)

    def _blocking():
        # Step 1: Wake
        wake_tv(tv_info["mac"], tv_info["ip"])

        # Step 2: Wait for boot
        time.sleep(WAKE_DELAY)

        # Step 3: Open URL
        open_browser_url(tv_info["ip"], tv_info["key"], url)

        # Step 4: Wait for page load
        time.sleep(CLICK_DELAY)

        # Step 5: Click
        click_bottom_right(tv_info["ip"], tv_info["key"])

    await asyncio.to_thread(_blocking)

    return TvResponse(
        status="ok",
        tv=req.tv,
        description=tv_info["description"],
        detail=f"Playing channel {req.channel_id}",
    )


@app.post("/tv/off", response_model=TvResponse)
async def tv_off(req: TvRequest):
    """Turn off the specified TV."""
    tv_info = get_tv_info(req.tv)

    def _blocking():
        turn_off_tv(tv_info["ip"], tv_info["key"])

    await asyncio.to_thread(_blocking)

    return TvResponse(
        status="ok",
        tv=req.tv,
        description=tv_info["description"],
        detail="TV turned off",
    )


@app.get("/tv/list")
async def list_tvs():
    """List all registered TVs."""
    result = []
    config = load_tv_config()
    for tv_id, entry in TV_REGISTRY.items():
        config_name = entry["config_name"]
        tv_data = config.get(config_name, {})
        result.append({
            "id": tv_id,
            "description": entry["description"],
            "ip": tv_data.get("ip"),
            "mac": tv_data.get("mac"),
            "paired": config_name in config,
        })
    return result
