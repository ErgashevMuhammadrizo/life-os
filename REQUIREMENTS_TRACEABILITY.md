# Talablar va dalillar

**PASS** – asosiy talab kod va lokal dalil bilan bajarildi. **PARTIAL** – ishlaydigan asosiy oqim va qayd etilgan tafovut bor. **NOT RUN** – muhit yoki credential talab qiladigan sinov bajarilmadi.

| ID | Holat | Kod va dalil |
| --- | --- | --- |
| F01 | PARTIAL | `app/db.py`, `app/models.py`, `app/services.py`. SQLAlchemy async tranzaksiyalari, indekslar, tarixga FK. Papkalar funksional Python modullari bo‘yicha ixchamlashtirilgan. Umumiy yozuvlardagi turli bog‘lanishlar service orqali tekshiriladi. |
| F02 | PASS | `.env.example`, `app/config.py`, `app/main.py`, `Makefile`. Noto‘g‘ri konfiguratsiya va token redaction testlari bor. |
| F03 | PASS | `app/security.py`. Default middleware’lardan oldin owner gate va outbound guard. Begona kirish, guruh, kanal, inline, business va noto‘g‘ri callback uchun testlar bor. |
| F04 | PARTIAL | `app/bot.py`, `app/services.py`, `app/storage.py`. Menyu, draft expiry, stale callback, o‘chirish/restore tasdig‘i. Record, form va taymer mutatsiyalari himoyalangan. Har UI kombinatsiyasi alohida sinovdan o‘tmagan. |
| F05 | PASS | `app/db.py`, `app/schema.py`, `app/services.py`. Baza egasini almashtirishga qarshi test, Asia/Tashkent, integer so‘m. |
| F06 | PASS | `tests/test_security.py`. Telegram API mock, middleware spy va real temp SQLite. |
| C01 | PASS | `app/schema.py`, `app/bot.py`, `app/services.py`, `app/jobs.py`. Vazifani yaratish/tugatish/o‘chirish va kalendar oxiri takror testi. |
| C02 | PARTIAL | `app/schema.py`, `app/bot.py`, `app/services.py`. Loyiha, xato va bosqich CRUD, bog‘lanishlar ko‘rinishi, sinovda canceled vazifani hisobdan chiqarish. Xatolarni maxsus severity filtri orqali emas, qidiruv va status bo‘yicha topish mumkin. |
| C03 | PARTIAL | `app/services.py`, `app/reports.py`, `app/jobs.py`. Transfer atomik bitta ledger yozuvi, parallel duplicate test, qarz qoldig‘i, rollback, kategoriya budjeti va CSV BOM. Juft fizik yozuv o‘rniga yagona transfer yozuvi. |
| C04 | PASS | `app/schema.py`, `app/services.py`, `app/bot.py`, `app/jobs.py`. Buyurtma, bog‘langan to‘lov, aloqa eslatmasi va mijozdagi bog‘lanishlar. Telegram yozish faqat ownerga. |
| C05 | PASS | `app/schema.py`, `app/services.py`, `app/bot.py`. Target va progress tarixi. Nol target rad qilish testi. |
| C06 | PASS | `app/services.py`, `app/bot.py`. Lokal kun, haftalik/oylik tahlil, streak, undo testlari. |
| C07 | PASS | `app/services.py`, `app/reports.py`. Parallel taymer, overlap va SQLite qayta ochilganda to‘xtatish testi. |
| C08 | PASS | `app/bot.py`, `app/services.py`. Teglar, pin, qayd eksporti, g‘oyadan yaratilgan loyiha bog‘i va takrorni servisda tekshirish. |
| A01 | PASS | `app/jobs.py`, `app/services.py`. Persistent outbox, snooze, retry, catch-up va restart. Tarmoq bo‘yicha exactly-once kafolati berilmaydi. |
| A02 | PARTIAL | `app/monitor.py`, `app/jobs.py`. URL validatsiyasi, public DNS pinning testi, monitoring sikli va recovery. TLS tugash sanasi va host resurslari ekrani qoldirilgan, jonli endpoint sinovi yo‘q. |
| A03 | PASS | `app/storage.py`, `app/bot.py`. Upload mock, kvota va diskda baytlar testi, rename/search/download/delete, hash va lokal nusxa. |
| A04 | PASS | `app/storage.py`, `app/main.py`, `app/jobs.py`. SQLite online backup va offline restore, hash, ZIP path va vaqtinchalik bazadan tiklash testi. |
| A05 | PASS | `app/jobs.py`, `app/bot.py`. Standart davrlar, sozlamalar, scheduler dedup va schedule regressive test. |
| U01 | PASS | `app/jobs.py`, `app/bot.py`. Baza raqamlaridan dashboard, testda 14 bosh menyu tugmasi ochiladi. |
| U02 | PARTIAL | `app/bot.py`, `app/schema.py`. Pagination, markup escaping, tokenlar, vaqt va pul formati. O‘zbek matnlar modul ichida joylashgan va hammasi bitta tarjima fayliga ko‘chirilmagan. |
| U03 | PARTIAL | `app/reports.py`. Matn, CSV, PNG, custom range, Agg va bo‘sh data testlari. To‘liq grafiklar to‘plami yo‘q. |
| U04 | PASS | `app/bot.py`, `app/jobs.py`. Vaqt, reporting, backup, limitlar, scheduler, budjet, yordam. Admin va token chat orqali tahrirlanmaydi. |
| D01 | PASS | `README_UZ.md`, `Makefile`, `requirements.txt`. Alohida katalogdagi Python 3.12 venv’da to‘liq o‘rnatish. |
| D02 | PARTIAL | `deploy/life-os.service`, `app/main.py`, `app/db.py`. Real SQLite WAL, instance lock, health va soxta polling startup. Tizim darajasida systemd bilan deploy qilinmagan. |
| D03 | PARTIAL | `tests/`. Real temp SQLite, mock Telegram, concurrency, scheduler, vaqt, fayllar, PNG. Har bir submenu uchun to‘liq traversal testlari yo‘q. |
| D04 | PARTIAL | `RELEASE_REPORT.md`. Compile, lint, format, dependency audit, fresh/migration/backup/restore, regression. Kod qamrovi maqsadidan past. |
| D05 | NOT RUN | Jonli ikki akkauntli Telegram va HTTP smoke sinovi. Qo‘llanma `README_UZ.md`da. |
