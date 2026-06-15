#!/usr/bin/env bash
# TradingBot — serverda yangilash skripti.
# Har safar kod yangilanganda shu bitta buyruqni ishlating:
#     bash deploy/update.sh
#
# Bajaradi: kutubxonalarni yangilaydi + xizmatni qayta ishga tushiradi.

set -e
cd "$(dirname "$0")/.."

echo "==> Kutubxonalar o'rnatilmoqda (requirements.txt)..."
.venv/bin/pip install -q -r requirements.txt

echo "==> Xizmat qayta ishga tushirilmoqda..."
sudo systemctl restart tradingbot

sleep 3
echo "==> Holat:"
sudo systemctl status tradingbot --no-pager | head -n 6
echo ""
echo "✅ Tayyor. Jonli loglar:  sudo journalctl -u tradingbot -f"
