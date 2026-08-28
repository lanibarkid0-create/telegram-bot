#!/bin/bash
# Jalankan script ini untuk push ke GitHub
set -e

REPO_NAME="telegram-bot"
GITHUB_USER="lanibarkid0-create"

echo "=== Langkah 1: Login GitHub ==="
echo "Akan membuka browser untuk OAuth. Pilih:"
echo "  - What account do you want to log into?  -> GitHub.com"
echo "  - What is your preferred protocol?        -> HTTPS"
echo "  - Authenticate Git with your GitHub       -> Login with a web browser"
echo ""
~/.local/bin/gh auth login

echo ""
echo "=== Langkah 2: Buat repo ==="
~/.local/bin/gh repo create "$REPO_NAME" --public --source=. --remote=origin --description="Telegram echo bot (deployed on Render)" --push

echo ""
echo "=== Selesai ==="
echo "Repo: https://github.com/$GITHUB_USER/$REPO_NAME"
echo "Sekarang buka https://render.com dan deploy dari repo ini."
