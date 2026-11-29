# Ikhlasul Qolbi, S.T. — StreamHub (Siap Deploy Vercel & GitHub)

Struktur folder ini sudah disesuaikan khusus untuk **Vercel Serverless Functions** + **Static Frontend**.

## Struktur File
- `public/index.html` — Antarmuka Web (Tema Ungu-Hitam-Abu, PIP, Background Play, Multi-format Download)
- `public/manifest.json` — Konfigurasi PWA agar bisa di-install ke layar utama HP (*Add to Home Screen*)
- `api/index.py` — Backend Python FastAPI untuk mengambil stream & download tanpa iklan
- `vercel.json` — Konfigurasi routing Vercel (`/api/*` -> Python)
- `requirements.txt` — Daftar pustaka Python yang otomatis diinstal oleh Vercel

## Langkah Upload ke GitHub & Deploy ke Vercel
1. Buat repository baru di GitHub (misalnya `streamhub-ikhlasul`).
2. Upload seluruh isi folder ini ke GitHub lewat terminal PowerShell:
   ```bash
   git init
   git add .
   git commit -m "Deploy StreamHub Ad-Free"
   git branch -M main
   git remote add origin https://github.com/Jenniekim004/streamhub-ikhlasul.git
   git push -u origin main
   ```
3. Buka **vercel.com**, klik **Add New Project**, pilih repository tersebut, lalu klik **Deploy** (tanpa perlu mengubah pengaturan build apa pun).
