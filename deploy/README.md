# TradingBot — VPS (Ubuntu/Debian) deploy qo'llanmasi

Bu qo'llanma botni Linux serverda **24/7** ishlatish uchun. Hammasi
`systemd` xizmati sifatida — server qayta yuklansa ham avtomatik ishga tushadi.

> ⚠️ **Bitta nusxa qoidasi:** bir vaqtda faqat BITTA bot ishlashi mumkin
> (Telegram getUpdates konflikti). Serverga o'tkazsangiz — Mac'dagi botni
> butunlay to'xtating.

---

## 0. Talablar

- Ubuntu 22.04+ yoki Debian 12+ VPS (1GB RAM yetarli)
- root yoki `sudo` huquqi
- Bot tokeni (@BotFather), kanal ID, admin chat_id

---

## 1. Tizim paketlari

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip postgresql git build-essential libpq-dev
```

Postgres ishlayotganini tekshiring:
```bash
sudo systemctl status postgresql --no-pager
```

---

## 2. Bot uchun alohida foydalanuvchi (root EMAS)

```bash
sudo useradd --system --create-home --home-dir /opt/tradingbot --shell /usr/sbin/nologin tradingbot
```

---

## 3. Kodni serverga joylash

```bash
# Variant A — git bilan (repo bo'lsa):
sudo git clone <SIZNING_REPO_URL> /opt/tradingbot

# Variant B — Mac'dan scp bilan (.venv va CoinQuant'siz):
#   rsync -av --exclude '.venv' --exclude '*.db' --exclude 'CoinQuant_*' \
#     ./ user@SERVER_IP:/tmp/tradingbot/
#   sudo mv /tmp/tradingbot /opt/tradingbot

sudo chown -R tradingbot:tradingbot /opt/tradingbot
```

---

## 4. Virtual muhit va kutubxonalar

```bash
cd /opt/tradingbot
sudo -u tradingbot python3 -m venv .venv
sudo -u tradingbot .venv/bin/pip install --upgrade pip
sudo -u tradingbot .venv/bin/pip install -r requirements.txt
```

---

## 5. Ma'lumotlar bazasi

```bash
# Bazani yaratish (jadvallarni dastur o'zi yaratadi):
sudo -u postgres psql -f /opt/tradingbot/deploy/init_db.sql

# Postgres parolini o'rnatish (TCP ulanish uchun):
sudo -u postgres psql -c "ALTER USER postgres WITH PASSWORD 'KUCHLI_PAROL';"
```

> `localhost` orqali ulanish odatda ishlaydi. Agar "password authentication"
> xatosi chiqsa — `/etc/postgresql/*/main/pg_hba.conf` da `127.0.0.1/32` uchun
> `scram-sha-256` (yoki `md5`) turganini tekshiring, so'ng:
> `sudo systemctl restart postgresql`

---

## 6. `.env` faylini to'ldirish

```bash
sudo -u tradingbot cp /opt/tradingbot/deploy/env.server.example /opt/tradingbot/.env
sudo -u tradingbot nano /opt/tradingbot/.env
```

To'ldirish shart:
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- `CHANNEL_ID`, `CHANNEL_URL`
- `DATABASE_URL` — `postgresql://postgres:KUCHLI_PAROL@localhost:5432/tradingbot`

---

## 7. systemd xizmati

```bash
sudo cp /opt/tradingbot/deploy/tradingbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now tradingbot
```

Holatini ko'rish:
```bash
sudo systemctl status tradingbot --no-pager
sudo journalctl -u tradingbot -f      # jonli loglar (Ctrl+C chiqish)
```

`journalctl` da `Bot polling boshlandi` ko'rinsa — tayyor. 🎉

---

## Boshqaruv buyruqlari

```bash
sudo systemctl restart tradingbot     # qayta ishga tushirish (kod yangilangach)
sudo systemctl stop tradingbot        # to'xtatish
sudo systemctl start tradingbot       # yoqish
sudo journalctl -u tradingbot -n 50   # oxirgi 50 log
```

## Kodni yangilash

```bash
cd /opt/tradingbot
sudo -u tradingbot git pull           # yoki rsync bilan qayta yuklang
sudo -u tradingbot .venv/bin/pip install -r requirements.txt
sudo systemctl restart tradingbot
```

---

## Muammolar

| Belgi | Yechim |
|-------|--------|
| `TelegramConflictError` | Boshqa joyda (Mac) bot ishlayapti — uni to'xtating |
| `password authentication failed` | `.env` dagi `DATABASE_URL` paroli noto'g'ri yoki `pg_hba.conf` |
| `database "tradingbot" does not exist` | 5-qadamni qayta bajaring |
| Xizmat darhol qayta ishga tushaveradi | `journalctl -u tradingbot -n 50` da sababini ko'ring |
