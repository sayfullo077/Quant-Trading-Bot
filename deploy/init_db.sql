-- TradingBot — ma'lumotlar bazasini yaratish (PostgreSQL, postgres superuser bilan)
--
-- VPS'da ishga tushirish:
--     sudo -u postgres psql -f deploy/init_db.sql
--
-- Eslatma: jadvallarni dasturning o'zi yaratadi (storage.init()),
-- shuning uchun bu yerda faqat bazani yaratamiz.

-- Bazani faqat mavjud bo'lmasa yaratadi (idempotent):
SELECT 'CREATE DATABASE tradingbot'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'tradingbot')\gexec

-- TCP orqali ulanish uchun postgres parolini o'rnating (agar hali yo'q bo'lsa).
-- Pastdagi qatorni oching va KUCHLI_PAROL ni o'zingiznikiga almashtiring:
--
-- ALTER USER postgres WITH PASSWORD 'KUCHLI_PAROL';
