# LIFE OS 1.0 RC · 06.12.2026

Yig‘ilma bitta Telegram egasi uchun mo‘ljallangan. Asosiy bot, 14 bo‘limli menyu, SQLite migratsiyasi, namuna konfiguratsiya, lokal backup/restore, rejalashtirilgan ishlar, tekshiruvlar va Ubuntu/systemd qo‘llanmasi arxivga kiritildi.

## Sinov natijalari

| Tekshiruv | Natija |
| --- | --- |
| Dastlabki to‘liq paket sinovi | 42 testdan 40 tasi o‘tdi. Backupda SQLite owner turi va Telegram inaccessible callback tekshiruvlari tuzatildi. |
| Toza bazada asosiy suite | Exit 0, 42 test. Bu sinovdan keyin UI, yuklash va DNS regressiyalari qo‘shildi. |
| Birinchi ajratilgan Python 3.12 venv | `make setup`, `make migrate`, `make health`, `make backup`, `make lint` va `make test` exit 0. O‘sha reviziyada 48 test. |
| Yakuniy suite | Exit 0, 50 test. Umumiy coverage 70%, `app/security.py` 98%, `app/db.py` 100%. |
| Restart va mavjud sxema | Idempotent Alembic upgrade, egasi boshqa bo‘lsa stoppage, persistent taymer va outbox testlari o‘tdi. |
| Zaxiradan tiklash | Fayl hash bilan backup yaratish, ZIP validatsiyasi, offline tiklash va bog‘liq disk baytlarini qayta ochish o‘tdi. |
| Telegram | Fake startup va inbound/outbound testlari o‘tdi. Live ikki akkauntli tekshiruv NOT RUN. |
| Monitoring | Public/blocked DNS, canonical URL va uzilish/tiklanish holatlari lokal testda o‘tdi. Tashqi endpoint sinovi NOT RUN. |
| Bog‘liqliklar auditi | `pip-audit` dastlabki aiohttp va pytest versiyalarida ma’lum zaifliklarni topdi. Aiogram 3.34.0, aiohttp 3.14.5 va pytest 9.2.0 ga o‘tilgach, locked bog‘liqliklar bo‘yicha qayta audit exit 0 va ma’lum zaiflik topilmadi. |

## Operatorga qolgan ish

Ubuntu’da `make setup`, `.env` ichiga `BOT_TOKEN` va `ADMIN_ID`, so‘ng `make run`. Jonli Telegram tekshiruvi `README_UZ.md` bo‘yicha bajariladi. RC holatining tafovutlari va qamrov cheklovlari `KNOWN_ISSUES.md` va `REQUIREMENTS_TRACEABILITY.md`da keltirilgan.
