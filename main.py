import os
import sys
import threading
import asyncio
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
import discord  # discord.py-self
import requests

sys.stdout.reconfigure(line_buffering=True)

# Lấy và làm sạch Token tài khoản cá nhân
raw_token = (os.getenv("TOKEN") or os.getenv("DISCORD_TOKEN") or "").strip()
TOKEN = raw_token.strip('"').strip("'").strip()

CHANNEL_MAP_RAW = os.getenv("CHANNEL_MAP", "")
CHANNEL_MAP = {}

if CHANNEL_MAP_RAW:
    clean_raw = CHANNEL_MAP_RAW.replace("\n", "").replace(" ", "").strip()
    pairs = clean_raw.split(",")
    for pair in pairs:
        if ":" in pair:
            ch_id, wh_url = pair.split(":", 1)
            try:
                CHANNEL_MAP[int(ch_id)] = wh_url.strip()
            except ValueError:
                print(f"⚠️ Channel ID không hợp lệ: {ch_id}", flush=True)

SINGLE_SOURCE_ID = os.getenv("SOURCE_CHANNEL_ID")
SINGLE_WEBHOOK = os.getenv("WEBHOOK_URL")
if SINGLE_SOURCE_ID and SINGLE_WEBHOOK:
    try:
        CHANNEL_MAP[int(SINGLE_SOURCE_ID)] = SINGLE_WEBHOOK.strip()
    except ValueError:
        pass

MESSAGE_MAP = {}

# Selfbot khởi tạo trực tiếp không dùng Intents
client = discord.Client()

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}

@client.event
async def on_ready():
    print("========================================", flush=True)
    print(f"✅ Selfbot Mirror ONLINE: {client.user}", flush=True)
    print(f"📌 Đang theo dõi các kênh: {list(CHANNEL_MAP.keys())}", flush=True)
    print("========================================", flush=True)

@client.event
async def on_message(message):
    # Bỏ qua tin do chính nick này gửi và kênh không nằm trong danh sách
    if message.author.id == client.user.id or message.channel.id not in CHANNEL_MAP:
        return

    print(f"📩 Nhận tin từ [{message.channel.id}] | Tác giả: {message.author.display_name}", flush=True)

    webhook_url = CHANNEL_MAP[message.channel.id]
    content = message.content or ""

    if message.attachments:
        for a in message.attachments:
            content += f"\n{a.url}"

    if not content.strip():
        return

    try:
        wh_post_url = webhook_url.split("?")[0] + "?wait=true"
        payload = {
            "username": message.author.display_name,
            "avatar_url": str(message.author.display_avatar.url),
            "content": content,
        }

        resp = requests.post(wh_post_url, json=payload, headers=HEADERS, timeout=10)
        if resp.status_code in [200, 204]:
            try:
                data = resp.json()
                wh_msg_id = data.get("id")
                if wh_msg_id:
                    MESSAGE_MAP[message.id] = {
                        "webhook_url": webhook_url.split("?")[0],
                        "webhook_msg_id": wh_msg_id
                    }
                print(f"🚀 Forward thành công Msg ID: {message.id} -> Webhook Msg ID: {wh_msg_id}", flush=True)
            except Exception:
                print(f"🚀 Forward thành công (Status {resp.status_code})", flush=True)
        else:
            print(f"❌ Webhook lỗi {resp.status_code}: {resp.text[:150]}", flush=True)
    except Exception as e:
        print(f"❌ Lỗi gửi Webhook: {e}", flush=True)

@client.event
async def on_message_edit(before, after):
    if after.author.id == client.user.id or after.channel.id not in CHANNEL_MAP:
        return

    if after.id not in MESSAGE_MAP:
        return

    mapping = MESSAGE_MAP[after.id]
    webhook_url = mapping["webhook_url"]
    webhook_msg_id = mapping["webhook_msg_id"]

    new_content = after.content or ""
    if after.attachments:
        for a in after.attachments:
            new_content += f"\n{a.url}"

    if not new_content.strip():
        return

    try:
        edit_url = f"{webhook_url}/messages/{webhook_msg_id}"
        resp = requests.patch(edit_url, json={"content": new_content}, headers=HEADERS, timeout=10)
        if resp.status_code == 200:
            print(f"✏️ Đã đồng bộ tin sửa ID {after.id}", flush=True)
        else:
            print(f"❌ Lỗi sửa Webhook ({resp.status_code}): {resp.text[:150]}", flush=True)
    except Exception as e:
        print(f"❌ Lỗi PATCH: {e}", flush=True)

@client.event
async def on_message_delete(message):
    if message.channel.id in CHANNEL_MAP:
        print(f"🛡️ Tin ID {message.id} đã xóa ở kênh gốc nhưng được giữ lại trên Webhook.", flush=True)

# HTTP server giữ Render không ngủ
class PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Selfbot is running 24/7!")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass

def run_http_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), PingHandler)
    server.serve_forever()

async def connect_loop():
    delay = 10
    while True:
        try:
            print("🔄 Đang kết nối Gateway bằng User Token...", flush=True)
            # discord.py-self dùng bot=False cho tài khoản cá nhân
            await client.start(TOKEN, bot=False)
        except discord.errors.HTTPException as e:
            if e.status == 429:
                print(f"⚠️ Dính 429 Rate Limit! Tự động chờ {delay}s để thử lại...", flush=True)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 120)
            else:
                print(f"❌ Lỗi HTTP Discord ({e.status}): {e}", flush=True)
                await asyncio.sleep(10)
        except discord.errors.LoginFailure as e:
            print(f"❌ Lỗi: Token tài khoản cá nhân không hợp lệ hoặc đã bị Discord reset ({e})", flush=True)
            await asyncio.sleep(30)
        except Exception as e:
            print(f"❌ Lỗi kết nối: {e}", flush=True)
            await asyncio.sleep(10)

if __name__ == "__main__":
    threading.Thread(target=run_http_server, daemon=True).start()
    if not TOKEN:
        print("❌ LỖI: Biến DISCORD_TOKEN hoặc TOKEN đang để trống trên Render!", flush=True)
    else:
        try:
            asyncio.run(connect_loop())
        except (KeyboardInterrupt, SystemExit):
            pass
