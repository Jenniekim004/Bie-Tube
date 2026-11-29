from fastapi import FastAPI, Query, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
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

deno_dir = os.path.expanduser(r"~\.deno\bin")
if os.path.isdir(deno_dir) and deno_dir not in os.environ.get("PATH", ""):
    os.environ["PATH"] = deno_dir + os.pathsep + os.environ.get("PATH", "")

class QuietLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass

def format_duration(entry: dict) -> str:
    if entry.get("is_live") or entry.get("live_status") == "is_live":
        return "LIVE"
    if entry.get("duration_string"):
        return entry["duration_string"]
    sec = entry.get("duration")
    if sec and isinstance(sec, (int, float)) and sec > 0:
        sec = int(sec)
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
    return "HD"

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
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "logger": QuietLogger(),
        "extract_flat": "in_playlist",
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch15:{q}", download=False)
            results = []
            for entry in info.get("entries", []):
                vid_id = entry.get("id")
                if not vid_id or len(vid_id) != 11:
                    continue
                results.append({
                    "id": vid_id,
                    "title": entry.get("title"),
                    "channel": entry.get("uploader") or entry.get("channel") or "YouTube Channel",
                    "duration": format_duration(entry),
                    "thumb": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                })
            return {"videos": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Fallback ke API publik Piped/Invidious jika yt-dlp dibatasi tanpa JS runtime (misal di Vercel)
PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://api.piped.yt",
]

def extract_from_piped(video_id: str):
    for base in PIPED_INSTANCES:
        try:
            r = requests.get(f"{base}/streams/{video_id}", timeout=6)
            if r.status_code != 200:
                continue
            j = r.json()
            audio_streams = j.get("audioStreams", [])
            audio_streams.sort(key=lambda x: x.get("bitrate", 0), reverse=True)
            best_audio = {"url": audio_streams[0]["url"]} if audio_streams else None

            video_by_height = {}
            for v in j.get("videoStreams", []):
                if v.get("videoOnly") is False and v.get("height", 0) < 480:
                    pass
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
                        "ext": "mp4" if is_mp4 else "webm",
                        "score": score
                    }
            if video_by_height:
                return {
                    "title": j.get("title"),
                    "channel": j.get("uploader"),
                    "http_headers": {},
                    "best_audio": best_audio,
                    "video_by_height": video_by_height,
                    "available_qualities": sorted(video_by_height.keys(), reverse=True)
                }
        except Exception:
            continue
    return None

def get_video_info_cached(video_id: str):
    now = time.time()
    if video_id in STREAM_CACHE and (now - STREAM_CACHE[video_id]["ts"] < 600):
        return STREAM_CACHE[video_id]["data"]

    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "logger": QuietLogger(),
        "nocheckcertificate": True,
    }
    data = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = info.get("formats", [])
            http_headers = info.get("http_headers", {})

            audio_streams = [
                f for f in formats
                if f.get("acodec") != "none" and f.get("vcodec") == "none" and f.get("url") and f.get("protocol") in ["https", "http"]
            ]
            audio_streams.sort(key=lambda x: (1 if x.get("ext") == "m4a" else 0, x.get("abr") or 0), reverse=True)
            best_audio = audio_streams[0] if audio_streams else None

            video_by_height = {}
            for f in formats:
                h = f.get("height")
                proto = f.get("protocol", "")
                if not h or f.get("vcodec") == "none" or not f.get("url") or proto not in ["https", "http"]:
                    continue
                is_mp4 = 1 if f.get("ext") == "mp4" else 0
                tbr = f.get("tbr") or 0
                score = (is_mp4, tbr)
                if h not in video_by_height or score > video_by_height[h]["score"]:
                    video_by_height[h] = {
                        "height": h,
                        "url": f.get("url"),
                        "has_audio": bool(f.get("acodec") != "none"),
                        "ext": f.get("ext"),
                        "score": score
                    }

            sorted_heights = sorted(video_by_height.keys(), reverse=True)
            # Jika yt-dlp hanya dapat <= 360p (misal di Vercel tanpa Deno), coba ambil HD/4K dari Piped
            if not sorted_heights or max(sorted_heights) <= 360:
                piped_data = extract_from_piped(video_id)
                if piped_data and max(piped_data["available_qualities"]) > (max(sorted_heights) if sorted_heights else 0):
                    data = piped_data

            if not data and sorted_heights:
                data = {
                    "title": info.get("title"),
                    "channel": info.get("uploader"),
                    "http_headers": http_headers,
                    "best_audio": best_audio,
                    "video_by_height": video_by_height,
                    "available_qualities": sorted_heights
                }
    except Exception:
        data = extract_from_piped(video_id)

    if not data:
        raise HTTPException(status_code=500, detail="Gagal mengekstrak stream video.")

    STREAM_CACHE[video_id] = {"ts": now, "data": data}
    return data

@app.get("/api/stream/{video_id}")
def get_stream(video_id: str, quality: str = "1080", mode: str = "video"):
    try:
        data = get_video_info_cached(video_id)
        if mode == "music":
            if not data["best_audio"]:
                raise HTTPException(status_code=404, detail="Audio tidak ditemukan")
            return {
                "stream_url": f"/api/play/{video_id}?mode=music",
                "audio_url": None,
                "title": data["title"],
                "channel": data["channel"],
                "actual_height": "Audio",
                "available_qualities": data["available_qualities"]
            }

        target_h = int(quality)
        avail = data["available_qualities"]
        chosen_h = next((h for h in avail if h <= target_h), avail[-1])
        chosen_stream = data["video_by_height"][chosen_h]

        return {
            "stream_url": f"/api/play/{video_id}?quality={chosen_h}&mode=video",
            "audio_url": None if chosen_stream["has_audio"] else f"/api/play/{video_id}?mode=music",
            "title": data["title"],
            "channel": data["channel"],
            "actual_height": chosen_h,
            "available_qualities": avail
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/play/{video_id}")
def proxy_play(video_id: str, request: Request, quality: str = "1080", mode: str = "video"):
    try:
        data = get_video_info_cached(video_id)
        if mode == "music":
            stream_url = data["best_audio"]["url"]
            default_ct = "audio/mp4"
        else:
            target_h = int(quality)
            avail = data["available_qualities"]
            chosen_h = next((h for h in avail if h <= target_h), avail[-1])
            stream_url = data["video_by_height"][chosen_h]["url"]
            default_ct = "video/mp4"

        headers = dict(data["http_headers"] or {})
        if "range" in request.headers:
            headers["Range"] = request.headers["range"]

        r = requests.get(stream_url, headers=headers, stream=True)
        resp_headers = {
            "Accept-Ranges": "bytes",
            "Content-Type": r.headers.get("Content-Type", default_ct),
        }
        if "Content-Range" in r.headers:
            resp_headers["Content-Range"] = r.headers["Content-Range"]
        if "Content-Length" in r.headers:
            resp_headers["Content-Length"] = r.headers["Content-Length"]

        return StreamingResponse(
            r.iter_content(chunk_size=1024 * 128),
            status_code=r.status_code,
            headers=resp_headers
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/download/{video_id}")
def download_media(video_id: str, format_type: str = "mp4", quality: str = "1080"):
    try:
        data = get_video_info_cached(video_id)
        if format_type in ["mp3", "m4a", "audio"]:
            stream_url = data["best_audio"]["url"]
            ext = "m4a" if format_type == "m4a" else "mp3"
        else:
            target_h = int(quality)
            avail = data["available_qualities"]
            chosen_h = next((h for h in avail if h <= target_h), avail[-1])
            stream_url = data["video_by_height"][chosen_h]["url"]
            ext = data["video_by_height"][chosen_h]["ext"] or "mp4"

        headers = dict(data["http_headers"] or {})
        title = "".join([c for c in (data["title"] or "media") if c.isalnum() or c in " -_"]).strip()
        filename = f"{title or video_id}.{ext}"

        req = requests.get(stream_url, headers=headers, stream=True)
        resp_headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        return StreamingResponse(req.iter_content(chunk_size=1024 * 64), media_type="application/octet-stream", headers=resp_headers)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
