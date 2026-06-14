# TradingBot — shaxsiy savdo signal boti

Binance bozorini kuzatadi, texnik tahlil qiladi va Telegram orqali **BUY/SELL
signallari** yuboradi. Savdoni o'zingiz qilasiz — bot maslahatchi, avtomatik
savdogar emas. Hech qanday API kalit yoki pul talab qilmaydi (faqat ochiq narx
ma'lumotidan foydalanadi).

## Falsafa

> Bu bot pul topib beradi degan kafolat **yo'q**. U sizga shaffof, sinab
> ko'rsa bo'ladigan tizim beradi. Real pul qo'yishdan oldin **har doim**
> backtest va paper trading qiling.

## O'rnatish

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # keyin .env ni to'ldiring
```

`.env` da kerak bo'ladigan ikki narsa:
1. `TELEGRAM_BOT_TOKEN` — Telegram'da @BotFather → /newbot
2. `TELEGRAM_CHAT_ID` — Telegram'da @userinfobot

## 3 bosqichli xavfsiz yo'l

### 1-bosqich: Backtest (real puldan OLDIN, har doim)
```bash
python backtest.py BTC/USDT 1h
```
Strategiya o'tmishda foyda bermasa — real pulga **o'tmang**, avval sozlang.

### 2-bosqich: Demo savdoni kuzatish

Tezkor (tarixiy ma'lumotda butun savdo jarayonini ko'rsatadi):
```bash
python simulate.py BTC/USDT 1h
```

Real vaqtda (bot demo hisobда o'zi savdo qiladi, Telegramга xabar beradi):
```bash
# .env da MODE=paper (standart)
python main.py
```

### 3-bosqich: Real savdo (faqat demo'да ishonch hosil qilgach)
```bash
# .env da:
#   MODE=live
#   API_KEY=...  API_SECRET=...   (Binance, faqat Spot Trading ruxsati)
#   MAX_CAPITAL_USD=10            (xavfsizlik chegarangiz)
python main.py
```
Bir xil kod — faqat `MODE` o'zgaradi. Demo'da sinagan narsa real'da ishlaydi.

## Kanal va majburiy obuna (o'sish dvigateli)

Bot kanalingiz a'zoligini majburiy qiladi va kanalga avtomatik prognoz postlari
yuboradi — bu orqali kanalingiz o'sadi va userlarда qiziqish uyg'onadi.

Sozlash (`.env`):
```
CHANNEL_ID=@mychannel          # botni shu kanalga ADMIN qiling
CHANNEL_URL=https://t.me/mychannel
REQUIRE_SUBSCRIPTION=true       # obuna bo'lmaganlar botdan foydalana olmaydi
PUBLISH_INTERVAL_MINUTES=60     # har soatda kanalга prognoz posti
```

> **Muhim:** bot kanalда **admin** bo'lishi shart — a'zolikni tekshirish va post
> yuborish uchun. Prognozlar **tahlil sifatida** beriladi (disclaimer avtomatik
> qo'shiladi) — userlarni "kafolatlangan foyda" deb aldash etик va qonuniy xato.

## Telegram buyruqlari

| Buyruq | Kim uchun | Vazifa |
|--------|-----------|--------|
| `/forecast` | Barcha obunachilar | Joriy bozor prognozi (botning user qiymati) |
| `/premium` | Barcha | Premium imkoniyatlar (TG Stars) |
| `/start` | Barcha | Boshlash va yordam |
| `/admin` | Admin | Boshqaruv paneli (inline menyu) |
| `/balance` | Admin | Hisob holati (cash + pozitsiyalar) |
| `/positions` | Admin | Ochiq pozitsiyalar va joriy P&L |
| `/pnl` | Admin | Umumiy foyda/zarar |
| `/trades` | Admin | Oxirgi yopilgan savdolar |
| `/scan` | Admin | Hozir bir sikl ishlatish |
| `/status` | Admin | Rejim va sozlamalar |
| `/pause` `/resume` | Admin | Savdoni to'xtatish/yoqish |

## Admin panel (`/admin`)

Bot ichidagi inline-menyu (faqat `TELEGRAM_CHAT_ID` va `EXTRA_ADMINS`):

- 📊 **Statistika** — userlar, premium, portfel, P&L
- ⭐ **Premium** — premium userlar ro'yxati, qo'lda berish/bekor qilish
- 🤖 **AI sozlamalari** — model nomi, token/kalit, sarf hisobi (CRUD)
- 📢 **Broadcast** — barcha userlarga xabar
- ⚙️ **Sozlamalar** — savdoni yoqish/o'chirish va h.k.

## Premium va AI (kelajak)

Hozir bot **to'liq data-science** rejimida: formulalar prognoz qiladi, kanalga
post qiladi. Premium + AI infratuzilmasi **tayyor, lekin o'chiq**:

```
ENABLE_PREMIUM=false   # userlar ko'paygach true qiling (TG Stars to'lovi)
PREMIUM_PRICE_STARS=2500
```

`ai_config` jadvali (model nomi, token, sarf hisobi) admin panelда CRUD qilinadi —
AI qo'shilganда tayyor turadi. Qaror **doim formula** bilan, AI faqat kontent uchun
([data science vs AI roli](#)).

## Risk nazorati (`.env` da)

| Sozlama | Vazifa |
|---------|--------|
| `MODE` | `paper` (demo) yoki `live` (real pul) |
| `POSITION_SIZE_USD` | Har bir savdoga ajratiladigan summa |
| `MAX_OPEN_POSITIONS` | Bir vaqtda nechta ochiq pozitsiya |
| `MAX_CAPITAL_USD` | Live'da jami ochiq pul chegarasi — xavfsizlik to'ri |
| `STOP_LOSS_PCT` | Avtomatik zarardan chiqish |
| `TAKE_PROFIT_PCT` | Avtomatik foydadan chiqish |

## Strategiya (sozlanadigan, `.env` da `STRATEGY=`)

Ikki strategiya, bitta shaffof manba (`compute_signals` — live va backtest bir xil):

**`ema`** — EMA crossover + RSI (oddiy, har timeframe):
- BUY: tez EMA sekin EMA'ni pastdan kessa va RSI ortiqcha yuqori emas.
- SELL: tez EMA sekin EMA'ni yuqoridan kessa va RSI ortiqcha past emas.

**`hma`** — CoinQuant Hull MA + RSI + LinReg (4h uchun, kuchliroq):
- BUY: tez HMA(16) sekin HMA(65)'ni pastdan kessa, RSI > 52, narx LinReg'dan yuqori.
- SELL: tez HMA sekin HMA'ni yuqoridan kessa.
- HMA — kechikishi kam, kuchli trend filtri. `TIMEFRAME=4h` tavsiya etiladi.

```bash
python backtest.py BTC/USDT 4h               # EMA (standart)
STRATEGY=hma python backtest.py BTC/USDT 4h  # HMA bilan solishtiring
```

## Yo'l xaritasi

- [x] 1-bosqich: Signal bot (hozir) — bot maslahat beradi, siz savdo qilasiz
- [ ] 2-bosqich: Paper trading — bot soxta pul bilan avtonom savdo qiladi
- [ ] 3-bosqich: Real savdo (minimal $10) — to'liq sinovdan keyin
- [ ] 4-bosqich: Strategiyani yaxshilash (ko'proq indikator, ML)

## Loyiha tuzilishi

```
config.py          — barcha sozlamalar (.env dan)
main.py            — botni ishga tushirish (demo yoki real)
backtest.py        — strategiyani tarixiy ma'lumotda sinash
simulate.py        — demo savdoni tezkor ko'rsatish
src/
  exchange.py      — Binance'dan narx olish (ccxt)
  indicators.py    — RSI, EMA, MACD (sof pandas)
  strategy.py      — signal qoidalari
  engine.py        — bozorni skanерlash yadrosi
  broker.py        — PaperBroker (demo) va LiveBroker (real) bir interfeys
  trader.py        — signal->order, stop-loss/take-profit, risk nazorati
  storage.py       — signal/pozitsiya/savdolarni SQLite'ga yozish
  forecast.py      — eski datadan prognoz (ATR, trend, kalit darajalar)
  publisher.py     — kanalga chiroyli post (bozor holati, prognoz)
  subscription.py  — majburiy obuna middleware
  bot.py           — Telegram bot (aiogram)
  notifier.py      — xabar formati
```
