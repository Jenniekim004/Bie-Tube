from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import requests
import re
import os

app = FastAPI(title="Ikhlasul Qolbi, S.T. Media Streamer")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    if os.path.exists("index.html"):
        return FileResponse("index.html")
    if os.path.exists("public/index.html"):
        return FileResponse("public/index.html")
    return {"status": "API aktif"}

@app.get("/manifest.json")
def manifest():
    if os.path.exists("manifest.json"):
        return FileResponse("manifest.json")
    if os.path.exists("public/manifest.json"):
        return FileResponse("public/manifest.json")
    return {}

@app.get("/api/streams/{video_id}")
def get_direct_streams(video_id: str):
    # 1. Coba Cobalt API (mengembalikan direct stream URL cepat & bebas logo YT)
    cobalt_nodes = [
        "https://api.cobalt.tools",
        "https://cobalt-api.kwiatekmiki.com",
        "https://cobalt.api.timelessnesses.me"
    ]
    for node in cobalt_nodes:
        try:
            r = requests.post(
                f"{node}/",
                json={
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "videoQuality": "1080",
                    "youtubeVideoCodec": "h264"
                },
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json"
                },
                timeout=6
            )
            if r.status_code == 200:
                j = r.json()
                stream_url = j.get("url")
                if stream_url:
                    return {
                        "bestAudio": None,
                        "availableQualities": [1080, 720, 480],
                        "videoByHeight": {
                            "1080": {"height": 1080, "url": stream_url, "hasAudio": True},
                            "720": {"height": 720, "url": stream_url, "hasAudio": True},
                            "480": {"height": 480, "url": stream_url, "hasAudio": True}
                        }
                    }
        except Exception:
            continue

    # 2. Coba InnerTube ANDROID_VR / IOS Client
    clients = [
        {
            "clientName": "IOS",
            "clientVersion": "19.45.4",
            "deviceMake": "Apple",
            "deviceModel": "iPhone16,2",
            "osName": "iPhone",
            "osVersion": "18.1.0"
        },
        {
            "clientName": "ANDROID_VR",
            "clientVersion": "1.60.19",
            "deviceMake": "Oculus",
            "deviceModel": "Quest 3",
            "osName": "Android",
            "osVersion": "12L"
        }
    ]
    for c in clients:
        try:
            r = requests.post(
                "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
                json={
                    "videoId": video_id,
                    "context": {"client": c}
                },
                headers={"Content-Type": "application/json"},
                timeout=6
            )
            if r.status_code != 200:
                continue
            sd = r.json().get("streamingData", {})
            formats = sd.get("formats", []) + sd.get("adaptiveFormats", [])
            best_audio = None
            video_by_height = {}

            for f in formats:
                url = f.get("url")
                mime = f.get("mimeType", "")
                if not url:
                    continue
                if "audio/mp4" in mime and not best_audio:
                    best_audio = url
                elif "video/mp4" in mime and f.get("height"):
                    h = int(f["height"])
                    has_audio = "acodec" in mime or f.get("audioChannels") is not None
                    if str(h) not in video_by_height or has_audio:
                        video_by_height[str(h)] = {
                            "height": h,
                            "url": url,
                            "hasAudio": has_audio
                        }
            if video_by_height:
                avail = sorted([int(k) for k in video_by_height.keys()], reverse=True)
                return {
                    "bestAudio": best_audio,
                    "availableQualities": avail,
                    "videoByHeight": video_by_height
                }
        except Exception:
            continue

    raise HTTPException(status_code=404, detail="Direct stream tidak tersedia")
