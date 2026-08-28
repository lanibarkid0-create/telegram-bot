#!/bin/bash
# Push ke GitHub (otomatis, tidak perlu OAuth browser)
# Pakai Personal Access Token (PAT) klasik dengan scope 'repo'

set -e

REPO_NAME="telegram-bot"
DESCRIPTION="Telegram TradingView analysis bot (yfinance + pandas-ta + mplfinance). Free, no API key."
GITHUB_USER="lanibarkid0-create"

# 1. Pastikan git config ada
if [ -z "$(git config --global user.name)" ]; then
    git config --global user.name "lanibarkid0-create"
    git config --global user.email "lanibarkid0-create@users.noreply.github.com"
fi

# 2. Cek status gh auth
if ! ~/.local/bin/gh auth status &>/dev/null; then
    echo "=== Butuh Personal Access Token (PAT) ==="
    echo ""
    echo "Cara dapat PAT:"
    echo "  1. Buka https://github.com/settings/tokens/new"
    echo "  2. Note: 'telegram-bot-deploy'"
    echo "  3. Expiration: 7 days (atau sesuai kebutuhan)"
    echo "  4. Scopes: centang 'repo' (semua sub-scope)"
    echo "  5. Klik 'Generate token' -> SALIN token (dimulai 'ghp_...')"
    echo ""
    read -r -s -p "Tempel PAT di sini lalu Enter: " PAT
    echo ""
    if [ -z "$PAT" ]; then
        echo "PAT kosong, dibatalkan."
        exit 1
    fi
    echo "$PAT" | ~/.local/bin/gh auth login --with-token
    echo "Login berhasil."
fi

~/.local/bin/gh auth status

# 3. Buat repo + push
echo ""
echo "=== Membuat repo $REPO_NAME di GitHub ==="
~/.local/bin/gh repo create "$REPO_NAME" \
    --public \
    --description "$DESCRIPTION" \
    --source=. \
    --remote=origin \
    --push

echo ""
echo "=== SELESAI ==="
echo "Repo: https://github.com/$GITHUB_USER/$REPO_NAME"
echo ""
echo "Langkah selanjutnya:"
echo "  1. Buka https://render.com (login dengan GitHub)"
echo "  2. New -> Web Service -> pilih repo 'telegram-bot'"
echo "  3. Runtime: Docker | Plan: Free | Region: Singapore"
echo "  4. Env vars: TELEGRAM_BOT_TOKEN, MODE=webhook, WEBHOOK_URL"
echo "  5. Create Web Service -> tunggu build -> bot online 24/7"
