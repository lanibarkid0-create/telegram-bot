# Deploy ke Render (gratis, 24/7)

## ⚠️ Penting: ganti token dulu
Token di `.env` (untuk lokal) **juga akan terbaca** jika Anda push ke GitHub.
Hapus dulu baris `TELEGRAM_BOT_TOKEN` dari `.env` sebelum upload, atau
tambahkan `.env` ke `.gitignore`.

## Langkah deploy

### 1. Push ke GitHub
```bash
cd ~/telegram-bot
git init
git add .
echo ".env" > .gitignore
echo "bot.log" >> .gitignore
echo "__pycache__/" >> .gitignore
echo ".vscode/" >> .gitignore
git commit -m "Initial commit"
# buat repo baru di github.com, lalu:
git remote add origin https://github.com/USERNAME/REPO.git
git branch -M main
git push -u origin main
```

### 2. Buat akun Render
- Buka https://render.com → sign up gratis (lewat GitHub)

### 3. New Web Service
- Dashboard → **New** → **Web Service**
- Connect repo GitHub yang baru dibuat
- Settings:
  - **Runtime**: Docker
  - **Plan**: Free
  - **Region**: Singapore (terdekat)
- Klik **Advanced** → tambahkan environment variables:
  - `TELEGRAM_BOT_TOKEN` = (token dari @BotFather, paste di sini)
  - `MODE` = `webhook`
  - `WEBHOOK_URL` = (lihat di URL Render, mis. `https://telegram-bot-xxxx.onrender.com`)
- Klik **Create Web Service**

### 4. Selesai
Tunggu build selesai (~2-3 menit). Bot akan online 24/7.

## Catatan free tier Render
- **Sleep setelah 15 menit tidak ada trafik** — bot Telegram akan bangun otomatis saat ada pesan masuk (Telegram kirim HTTP POST = trafik). Tidak masalah untuk bot chat.
- **750 jam/bulan** — cukup untuk 1 bot nyala terus.
- Cold start pertama setelah sleep butuh ~30 detik.

## Test lokal (PC nyala)
```bash
# default mode = polling (lokal)
python3 ~/telegram-bot/bot.py

# atau test mode webhook lokal (butuh ngrok/cloudflared untuk expose URL)
```
