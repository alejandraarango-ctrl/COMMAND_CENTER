"""
Genera un YOUTUBE_REFRESH_TOKEN usando el flujo de dispositivo de Google
(OAuth 2.0 Device Authorization Grant). No depende de un navegador con
redirect ni de localhost -- evita el bug de "delegation" de Chrome.

Requiere YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET del cliente tipo
"TVs and Limited Input devices" (no el de "Web application").
"""
import os
import time
import requests

CLIENT_ID = os.environ["YOUTUBE_CLIENT_ID"]
CLIENT_SECRET = os.environ["YOUTUBE_CLIENT_SECRET"]
SCOPE = "https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.readonly"

resp = requests.post(
    "https://oauth2.googleapis.com/device/code",
    data={"client_id": CLIENT_ID, "scope": SCOPE},
)
resp.raise_for_status()
data = resp.json()

print()
print("=" * 60)
print(f"1. Abre en cualquier navegador: {data['verification_url']}")
print(f"2. Escribe este codigo:        {data['user_code']}")
print("3. Inicia sesion con jazfireflyy830@gmail.com y acepta.")
print("=" * 60)
print()
print("Esperando a que autorices...")

device_code = data["device_code"]
interval = data.get("interval", 5)

while True:
    time.sleep(interval)
    token_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        },
    )
    token_data = token_resp.json()
    if "error" in token_data:
        if token_data["error"] in ("authorization_pending", "slow_down"):
            continue
        print("ERROR:", token_data)
        break
    else:
        print()
        print("Listo. Refresh token generado (no lo compartas por chat).")
        print("Se abrira TextEdit para que lo copies y lo pegues en .env")
        with open("/tmp/_yt_refresh_token.txt", "w") as f:
            f.write(token_data["refresh_token"])
        os.system("open -e /tmp/_yt_refresh_token.txt")
        break
