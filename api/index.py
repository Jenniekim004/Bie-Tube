from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import yt_dlp
import requests
import os
import time

app = FastAPI(title="Ikhlasul Qolbi, S.T. Media Streamer")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STREAM_CACHE = {}

PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://api.piped.yt",
    "https://pipedapi.drgns.space",
]

INVIDIOUS_INSTANCES = [
    "https://inv.nadeko.net",
    "https://invidious.nerdvpn.de",
    "https://yt.artemislena.eu",
]

class QuietLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass

def format_sec(sec) -> str:
    if not sec or not isinstance(sec, (int, float)) or sec <= 0:
        return "HD"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

@app.get("/")
def home():
    if os.path.exists("public/index.html"):
        return FileResponse("public/index.html")
    return {"status": "API aktif"}

@app.get("/manifest.json")
def manifest():
    if os.path.exists("public/manifest.json"):
        return FileResponse("public/manifest.json")
    return {}

@app.get("/api/search")
def search_youtube(q: str = Query("trending indonesia")):
    results = []

    # 1. Coba Piped API (cepat & tidak diblokir IP Vercel)
    for base in PIPED_INSTANCES:
        try:
            r = requests.get(f"{base}/search", params={"q": q, "filter": "videos"}, timeout=5)
            if r.status_code == 200:
                items = r.json().get("items", [])
                for item in items:
                    url = item.get("url", "")
                    if "/watch?v=" in url:
                        vid_id = url.split("v=")[-1][:11]
                        results.append({
                            "id": vid_id,
                            "title": item.get("title"),
                            "channel": item.get("uploaderName") or "YouTube Channel",
                            "duration": format_sec(item.get("duration")),
                            "thumb": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                        })
                if results:
                    return {"videos": results[:16]}
        except Exception:
            continue

    # 2. Fallback ke Invidious API
    for base in INVIDIOUS_INSTANCES:
        try:
            r = requests.get(f"{base}/api/v1/search", params={"q": q, "type": "video"}, timeout=5)
            if r.status_code == 200:
                for item in r.json():
                    vid_id = item.get("videoId")
                    if vid_id and len(vid_id) == 11:
                        results.append({
                            "id": vid_id,
                            "title": item.get("title"),
                            "channel": item.get("author") or "YouTube Channel",
                            "duration": format_sec(item.get("lengthSeconds")),
                            "thumb": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                        })
                if results:
                    return {"videos": results[:16]}
        except Exception:
            continue

    # 3. Fallback terakhir ke yt-dlp
    try:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "logger": QuietLogger(),
            "extract_flat": "in_playlist",
            "skip_download": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch15:{q}", download=False)
            for entry in info.get("entries", []):
                vid_id = entry.get("id")
                if vid_id and len(vid_id) == 11:
                    results.append({
                        "id": vid_id,
                        "title": entry.get("title"),
                        "channel": entry.get("uploader") or "YouTube Channel",
                        "duration": entry.get("duration_string") or format_sec(entry.get("duration")),
                        "thumb": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                    })
            return {"videos": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def get_video_streams(video_id: str):
    now = time.time()
    if video_id in STREAM_CACHE and (now - STREAM_CACHE[video_id]["ts"] < 600):
        return STREAM_CACHE[video_id]["data"]

    # 1. Coba ambil direct stream dari Piped API
    for base in PIPED_INSTANCES:
        try:
            r = requests.get(f"{base}/streams/{video_id}", timeout=6)
            if r.status_code != 200:
                continue
            j = r.json()
            audio_streams = j.get("audioStreams", [])
            audio_streams.sort(key=lambda x: (1 if "mp4" in (x.get("mimeType") or "") else 0, x.get("bitrate", 0)), reverse=True)
            best_audio = audio_streams[0]["url"] if audio_streams else None

            video_by_height = {}
            for v in j.get("videoStreams", []):
                h = v.get("height")
                if not h or not v.get("url"):
                    continue
                is_mp4 = 1 if "mp4" in (v.get("mimeType") or "") else 0
                score = (is_mp4, v.get("bitrate", 0))
                if h not in video_by_height or score > video_by_height[h]["score"]:
                    video_by_height[h] = {
                        "height": h,
                        "url": v["url"],
                        "has_audio": not v.get("videoOnly", True),
                        "score": score
                    }
            if video_by_height:
                data = {
                    "title": j.get("title"),
                    "channel": j.get("uploader"),
                    "best_audio": best_audio,
                    "video_by_height": video_by_height,
                    "available_qualities": sorted(video_by_height.keys(), reverse=True)
                }
                STREAM_CACHE[video_id] = {"ts": now, "data": data}
                return data
        except Exception:
            continue

    # 2. Fallback ke Invidious API
    for base in INVIDIOUS_INSTANCES:
        try:
            r = requests.get(f"{base}/api/v1/videos/{video_id}", timeout=6)
            if r.status_code != 200:
                continue
            j = r.json()
            audio_url = None
            video_by_height = {}

            for af in j.get("adaptiveFormats", []):
                t = af.get("type", "")
                if "audio/mp4" in t and af.get("url") and not audio_url:
                    audio_url = af["url"]
                elif "video/mp4" in t and af.get("url"):
                    res_str = (af.get("resolution") or "").replace("p", "")
                    if res_str.isdigit():
                        h = int(res_str)
                        video_by_height[h] = {
                            "height": h,
                            "url": af["url"],
                            "has_audio": False,
                            "score": (1, int(af.get("bitrate") or 0))
                        }

            for fmt in j.get("formatStreams", []):
                res_str = (fmt.get("resolution") or "").replace("p", "")
                if res_str.isdigit() and fmt.get("url"):
                    h = int(res_str)
                    if h not in video_by_height:
                        video_by_height[h] = {
                            "height": h,
                            "url": fmt["url"],
                            "has_audio": True,
                            "score": (1, 500000)
                        }

            if video_by_height:
                data = {
                    "title": j.get("title"),
                    "channel": j.get("author"),
                    "best_audio": audio_url,
                    "video_by_height": video_by_height,
                    "available_qualities": sorted(video_by_height.keys(), reverse=True)
                }
                STREAM_CACHE[video_id] = {"ts": now, "data": data}
                return data
        except Exception:
            continue

    raise HTTPException(status_code=500, detail="Stream tidak tersedia saat ini.")

@app.get("/api/stream/{video_id}")
def get_stream(video_id: str, quality: str = "1080", mode: str = "video"):
    data = get_video_streams(video_id)
    if mode == "music":
        if not data["best_audio"]:
            raise HTTPException(status_code=404, detail="Audio tidak ditemukan")
        return {
            "stream_url": data["best_audio"],
            "audio_url": None,
            "title": data["title"],
            "channel": data["channel"],
            "actual_height": "Audio",
            "available_qualities": data["available_qualities"]
        }

    target_h = int(quality)
    avail = data["available_qualities"]
    chosen_h = next((h for h in avail if h <= target_h), avail[-1])
    chosen = data["video_by_height"][chosen_h]

    return {
        "stream_url": chosen["url"],
        "audio_url": None if chosen["has_audio"] else data["best_audio"],
        "title": data["title"],
        "channel": data["channel"],
        "actual_height": chosen_h,
        "available_qualities": avail
    }
