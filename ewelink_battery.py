"""Read Sonoff door-sensor batteries from the eWeLink cloud."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import stat
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


APP_ENV = Path.home() / ".config/kma/ewelink.env"
TOKEN_PATH = Path.home() / ".config/kma/ewelink-oauth.json"
REDIRECT_URL = "http://localhost:8766/callback"
SENSOR_MODEL_PREFIX = "SNZB"


def is_sensor_name(name):
    return SENSOR_MODEL_PREFIX in name.upper()


def credentials():
    values = {}
    for line in APP_ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values["EWELINK_APPID"], values["EWELINK_APPSECRET"]


def sign(secret, body):
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def request(region, path, appid, authorization, body=None):
    host = f"{region}-apia.coolkit.{'cn' if region == 'cn' else 'cc'}"
    data = json.dumps(body, separators=(",", ":")).encode() if body is not None else None
    req = urllib.request.Request(
        f"https://{host}{path}", data=data,
        headers={"X-CK-Appid": appid, "Authorization": authorization,
                 "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)
    if result.get("error") != 0:
        raise RuntimeError(f"eWeLink API error {result.get('error')}")
    return result["data"]


def save_token(token):
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = TOKEN_PATH.with_suffix(".tmp")
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        json.dump(token, file)
    os.replace(temp_path, TOKEN_PATH)


def authorize():
    appid, secret = credentials()
    state = secrets.token_urlsafe(16)
    seq = str(int(time.time() * 1000))
    query = urllib.parse.urlencode({
        "clientId": appid, "seq": seq,
        "authorization": sign(secret, f"{appid}_{seq}".encode()),
        "redirectUrl": REDIRECT_URL, "grantType": "authorization_code",
        "state": state, "nonce": secrets.token_hex(4),
    })
    callback = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            if url.path != "/callback":
                self.send_error(404)
                return
            callback.update({k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"eWeLink authorization complete. You may close this tab.")

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 8766), Handler) as server:
        server.timeout = 5
        webbrowser.open(f"https://c2ccdn.coolkit.cc/oauth/index.html?{query}")
        deadline = time.time() + 180
        while "code" not in callback and time.time() < deadline:
            server.handle_request()
    if callback.get("state") != state or "code" not in callback:
        raise RuntimeError("eWeLink authorization timed out or state mismatch")
    region = callback.get("region", "us")
    body = {"code": callback["code"], "redirectUrl": REDIRECT_URL,
            "grantType": "authorization_code"}
    raw = json.dumps(body, separators=(",", ":")).encode()
    data = request(region, "/v2/user/oauth/token", appid,
                   "Sign " + sign(secret, raw), body)
    token = {"region": region, "at": data["accessToken"],
             "rt": data["refreshToken"], "at_expiry": int(data["atExpiredTime"])}
    save_token(token)
    return token


def access_token():
    token = json.loads(TOKEN_PATH.read_text())
    if token["at_expiry"] > int(time.time() * 1000) + 86400000:
        return token
    appid, secret = credentials()
    body = {"rt": token["rt"]}
    raw = json.dumps(body, separators=(",", ":")).encode()
    data = request(token["region"], "/v2/user/refresh", appid,
                   "Sign " + sign(secret, raw), body)
    token.update(at=data["at"], rt=data["rt"],
                 at_expiry=int(time.time() * 1000) + 29 * 86400000)
    save_token(token)
    return token


def read_sensors():
    token = access_token()
    appid, _ = credentials()
    data = request(token["region"], "/v2/device/thing?num=0", appid,
                   "Bearer " + token["at"])
    readings = []
    for thing in data["thingList"]:
        device = thing.get("itemData", {})
        model = device.get("productModel") or ""
        if not model.startswith(SENSOR_MODEL_PREFIX):
            continue
        name = device.get("name") or model
        if not is_sensor_name(name):
            name = f"{name} ({model})"
        readings.append({"name": name, "online": device.get("online"),
                         "battery_percent": device.get("params", {}).get("battery")})
    readings.sort(key=lambda reading: reading["name"])
    return readings


if __name__ == "__main__":
    import sys

    if "--authorize" in sys.argv or not TOKEN_PATH.exists():
        authorize()
    for reading in read_sensors():
        print(f"{reading['name']}: {reading['battery_percent']}%, online={reading['online']}")
