# RC holati

- Jonli Telegram, ikkinchi akkaunt, doimiy hosting va haqiqiy HTTP endpoint bilan sinov o‘tkazilmagan. Lokal testlar Telegram va DNS uchun soxta transport yoki javoblardan foydalanadi.
- Testlar kodning 70% va kirish himoyasi modulining 98% qismini qamradi. Xizmatlar bo‘yicha 90% maqsadga erishilmadi. Har bir ichki tugma va validatsiya bo‘lagi avtomatik tekshirilmagan.
- Monitoring interval bo‘yicha tashqi HTTP(S) statusini tekshiradi. TLS sertifikati tugash sanasini ko‘rsatish va lokal CPU/RAM ekrani ushbu yig‘ilmada mavjud emas. Uptime ulushi amalda bajarilgan tekshiruvlardan olinadi. Bo‘shliqlar soni joriy interval bilan taxmin qilinadi.
- PNG hisobotda xarajatlar va vaqt kalit ko‘rsatkichlari bor. Odat kalendari odatning shu haftadagi matnli ko‘rinishida. Kengaytirilgan kalendar va loyiha jarayoni PNG grafiklari qoldirilgan.
- Har bir transfer manba va qabul qiluvchi hisobni bog‘lovchi bitta atomik ledger yozuvida saqlanadi. Hisobotlar transferni kirim/chiqimdan chiqaradi. Scope SQLite’dagi bitta owner orqali bog‘lanadi. Migratsiya sxemasi hozircha `0001`.
- Matnli formadagi har maydon bir qator. Telegram draftlari va tugmalar xotirada saqlanadi, restartda yangi menyu ochiladi. Uzoq tarix yoki katta ro‘yxatlarda jadvallarning bir qismi xotirada saralanadi.
- Telegram so‘rovdan keyin tarmoq javobi yo‘qolsa, eslatma yetkazilganini aniqlab bo‘lmasligi mumkin. Bounded retry ayrim holatlarda takroriy xabar berishi mumkin. Fayllar Telegram serverida mavjud bo‘lmasa, asosiy manba saqlangan lokal nusxa.
- Mavjud bazaning egasini ko‘chirish uchun avtomatik offline migratsiya yo‘li qo‘shilmagan. Tiklash amaldagi owner va `0001` sxemasiga tegishli zaxira orqali bajariladi.
