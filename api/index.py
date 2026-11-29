from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import requests
import re
import json
import os

app = FastAPI(title="Ikhlasul Qolbi, S.T. Media Streamer")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def parse_yt_initial_data(html: str):
    match = re.search(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, re.DOTALL)
    if not match:
        match = re.search(r'window\["ytInitialData"\]\s*=\s*(\{.*?\});', html, re.DOTALL)
    if not match:
        return []

    data = json.loads(match.group(1))
    return extract_videos_from_json(data)

def extract_videos_from_json(data):
    results = []

    def walk(node):
        if isinstance(node, dict):
            if "videoRenderer" in node:
                vr = node["videoRenderer"]
                vid_id = vr.get("videoId")
                if vid_id and len(vid_id) == 11:
                    title_runs = vr.get("title", {}).get("runs", [])
                    title = "".join(r.get("text", "") for r in title_runs) or "YouTube Video"

                    owner_runs = vr.get("ownerText", {}).get("runs", [])
                    channel = "".join(r.get("text", "") for r in owner_runs) or "YouTube Channel"

                    dur_text = vr.get("lengthText", {}).get("simpleText")
                    if not dur_text:
                        badges = vr.get("badges", [])
                        is_live = any("LIVE" in str(b).upper() for b in badges)
                        dur_text = "LIVE" if is_live else "HD"

                    results.append({
                        "id": vid_id,
                        "title": title,
                        "channel": channel,
                        "duration": dur_text,
                        "thumb": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                    })
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    seen = set()
    unique = []
    for r in results:
        if r["id"] not in seen:
            seen.add(r["id"])
            unique.append(r)
    return unique[:20]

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

@app.get("/api/search")
def search_youtube(q: str = Query("trending indonesia")):
    # 1. Coba InnerTube YouTube WEB API (tidak pernah kena halaman consent HTML)
    try:
        innertube_url = "https://www.youtube.com/youtubei/v1/search?prettyPrint=false"
        payload = {
            "context": {
                "client": {
                    "clientName": "WEB",
                    "clientVersion": "2.20261101.00.00",
                    "hl": "id",
                    "gl": "ID"
                }
            },
            "query": q
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Cookie": "CONSENT=YES+cb.20260101-00-p0.en+FX+999; SOCS=CAISNQgDEitib3FfaWRlbnRpdHlmcm9udGVuZHVpc2VydmVyXzIwMjYwMTAxLjAwX3AwGgJpZBoCGAEgAQ"
        }
        r = requests.post(innertube_url, json=payload, headers=headers, timeout=8)
        if r.status_code == 200:
            videos = extract_videos_from_json(r.json())
            if videos:
                return {"videos": videos}
    except Exception:
        pass

    # 2. Fallback HTML ytInitialData dengan Cookie Consent Bypass
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8",
            "Cookie": "CONSENT=YES+cb.20260101-00-p0.en+FX+999; SOCS=CAISNQgDEitib3FfaWRlbnRpdHlmcm9udGVuZHVpc2VydmVyXzIwMjYwMTAxLjAwX3AwGgJpZBoCGAEgAQ"
        }
        r = requests.get("https://www.youtube.com/results", params={"search_query": q}, headers=headers, timeout=8)
        videos = parse_yt_initial_data(r.text)
        return {"videos": videos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
