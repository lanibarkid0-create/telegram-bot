# Deploy ke Render (gratis, 24/7)

## ⚠️ Sebelum push
Token di `.env` (lokal) **tidak akan ikut ter-upload** karena sudah di `.gitignore`.
Token di-set di dashboard Render, bukan di kode.

## Langkah deploy

### 1. Push ke GitHub

Cara cepat (pakai script otomatis):
```bash
~/telegram-bot/push_to_github.sh
```
Script akan minta **Personal Access Token** GitHub (caranya ditunjukkan di prompt).

Cara manual (jika script gagal):
```bash
cd ~/telegram-bot
git init   # kalau belum
git add .
git commit -m "Initial"
# Buat repo kosong di https://github.com/new (jangan centang README)
git remote add origin https://github.com/lanibarkid0-create/telegram-bot.git
git branch -M main
git push -u origin main
```

### 2. Buat akun Render
- https://render.com → Sign up (pakai GitHub)

### 3. New Web Service
- Dashboard → **New** → **Web Service**
- Connect repo `telegram-bot`
- Settings:
  - **Runtime**: `Docker`
  - **Plan**: `Free`
  - **Region**: `Singapore` (terdekat)
  - **Branch**: `main`
- Environment variables (klik **Advanced**):
  - `TELEGRAM_BOT_TOKEN` = token dari @BotFather
  - `MODE` = `webhook`
  - `WEBHOOK_URL` = (lihat di URL Render, mis. `https://telegram-bot-xxxx.onrender.com`)

### 4. Create Web Service
Tunggu build ~3-5 menit (install `pandas-ta` butuh waktu). Bot online 24/7.

## Catatan free tier Render
- **Sleep setelah 15 menit idle** — bot Telegram akan bangun otomatis saat ada pesan masuk (Telegram kirim HTTP POST = trafik). Tidak masalah untuk bot chat.
- **750 jam/bulan** — cukup untuk 1 bot nyala terus.
- **Cold start** pertama setelah sleep butuh ~30-60 detik (loading matplotlib).
- **500MB RAM limit** — `pandas-ta` + `mplfinance` muat. Jangan install library besar lain.

## Test lokal (PC nyala)
```bash
# Pakai venv lokal
~/telegram-bot/.venv/bin/python ~/telegram-bot/bot.py

# Atau dari VS Code: F5 (pilih "Run Bot (venv)")
```

## Verifikasi setelah deploy
- Cek log di Render dashboard → tab "Logs"
- Harus muncul: "Menjalankan bot WEBHOOK di https://..."
- Cek Telegram: kirim `/start` ke bot
