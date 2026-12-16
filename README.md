# بات تلگرام CloudGPU

بات تمرین دوم برای ثبت مدل GPU و پلن اجاره. جدول `plan` با کلید خارجی
`model_id` به جدول `gpu_model` وصل است. فیلتر مدل با `JOIN` نام پلن و
مشخصات GPU را کنار هم نشان می‌دهد و نتیجه را با نرخ ساعتی مرتب می‌کند.

## دمو

در [بات تلگرام](https://t.me/Gpuclouddbbot) با `/start` منو را باز کنید،
یک مدل GPU ثبت کنید، با دکمهٔ **📦 ثبت پلن** برای همان مدل دو پلن با نرخ
متفاوت بسازید و با **🔎 پلن‌های یک مدل** نتیجه را ببینید.
نسخهٔ آنلاین به شناسه‌های تلگرام مجاز محدود است.

## راه‌اندازی

1. وابستگی‌ها را با `python -m pip install -r requirements.txt` نصب کنید.
2. محتوای [sql/schema.sql](sql/schema.sql) را یک بار در SQL Editor یک
   دیتابیس خالی PostgreSQL یا Neon اجرا کنید.
3. پروژه را به‌عنوان FastAPI روی Vercel منتشر کنید. در تنظیمات محیط
   `DATABASE_URL` (رشتهٔ اتصال PostgreSQL)،
   `TELEGRAM_ALLOWED_USER_IDS` (شناسه‌های عددی با کاما) و
   `TELEGRAM_WEBHOOK_SECRET` (رشتهٔ تصادفی) را تنظیم کنید.
4. برای ثبت webhook، این دستور را با آدرس پروژهٔ خود اجرا کنید.
   اسکریپت توکن BotFather و کلید webhook را به‌صورت خصوصی می‌گیرد.

   ```text
   python scripts/configure-telegram.py https://your-project.vercel.app/telegram/webhook
   ```

برای پیدا کردن شناسهٔ عددی، پیش از ثبت webhook در چت خصوصی بات `/start`
بفرستید و همان اسکریپت را بدون آرگومان اجرا کنید.

## تست

```text
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

برای اجرای تست‌های دیتابیس، `TEST_DATABASE_URL` را روی اتصال یک سرور تست
با مجوز ساخت دیتابیس تنظیم کنید. هر تست دیتابیس موقت خودش را می‌سازد.
