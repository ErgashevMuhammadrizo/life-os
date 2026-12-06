# LIFE OS

LIFE OS — bitta egaga mo‘ljallangan, AI xizmatlarisiz ishlaydigan Telegram bot. Bot menyusi o‘zbek tilida. Vaqt standarti Asia/Tashkent, pul birligi so‘m. Vazifalar, loyihalar, moliya, mijozlar, odatlar, maqsadlar, eslatmalar, monitoring, fayllar va hisobotlar SQLite bazasida saqlanadi.

## Ubuntu’da ishga tushirish

Ubuntu 24.04 uchun:

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv make unzip
unzip LIFE-OS-rc.zip
cd life-os
make setup
nano .env
```

1. Telegram’da rasmiy **@BotFather** orqali bot yarating. Tokenni `.env` faylidagi `BOT_TOKEN=` qatoriga kiriting.
2. O‘zingizning musbat raqamli Telegram ID’ingizni `ADMIN_ID=` qatoriga yozing. Telegram username’ini yozmang. ID noma’lum bo‘lsa, yangi botni Telegram’da shaxsiy chatda ochib `/start` yuboring va shu lokal buyruqni ishlating:

   ```bash
   .venv/bin/python -m app.main admin-id
   ```

   Buyruq Telegram API navbatidagi private sender ID’larini chiqaradi. Yangi bot bilan xabarni faqat o‘zingiz yuborganingizga ishonch hosil qiling. Eski botda bir nechta ID chiqsa, to‘g‘ri ID’ni aniqlamasdan `.env`ga yozmang. Shu token bilan boshqa polling jarayoni ishlayotgan bo‘lsa, uni avval to‘xtating. Webhook’dan ko‘chishda operator ataylab quyidagi buyruqni ishlatishi mumkin. Navbatdagi xabarlar saqlanadi.

   ```bash
   .venv/bin/python -m app.main clear-webhook
   ```

3. BotFather sozlamalarida botni guruhlarga qo‘shishni o‘chiring (`/setjoingroups`). Inline rejimi ishlatilgan bo‘lsa, `/setinline` orqali o‘chiring. Maxfiylik rejimini `/setprivacy` orqali yoqilgan holda qoldiring.
4. Botni ishga tushiring, keyin shaxsiy Telegram chatdan `/start` yuboring.

   ```bash
   make run
   ```

`make run` sxemani yangilaydi va pollingni ishga tushiradi. `Ctrl+C` to‘xtatadi. Qayta boshlash uchun yana `make run` buyrug‘ini ishlating. `make setup` mavjud `.env`ni saqlab qoladi. `make test` va `make lint` tekshiruvlarni bajaradi. `make health` sxema, disk va scheduler heartbeat holatini chiqaradi.

Long polling uchun Telegram API’ga internet kerak. Mahalliy kompyuter uyquga ketganda yoki o‘chiq turganda tekshiruvlar va yuborishlar to‘xtaydi. Doimiy ish uchun internetga ulangan serverdan foydalaning.

## Telegram menyusi

- **Vazifalar**. Ro‘yxatdagi ID’ni boshqa yozuvga bog‘lash mumkin. Muddati, holati, ustuvorligi, loyiha, teg va takror jadvalini kiriting. Sana shakli `31.12.2026`.
- **Loyihalar va mijozlar**. Har bir bo‘limda bog‘langan xatolar, bosqichlar, buyurtmalar va to‘lovlarni ochish mumkin. Masalan oldin mijoz oching, so‘ng buyurtmada uning ID’sini kiriting.
- **Moliya**. Avval hisob oching. O‘tkazma uchun ikki xil hisob tanlang. Qarz va buyurtmadagi **To‘lov** tugmasi bog‘langan pul harakatini yozadi. Tahrir va o‘chirishdan keyin qoldiq qayta hisoblanadi. Budjet nomini chiqim kategoriyasi bilan bir xil yozing.
- **Odatlar, maqsadlar va vaqt**. Odat kunlari dushanbadan boshlab `1–7` bilan belgilanadi. Taymerni ishga tushirishda `-` yuborsangiz, u loyiha yoki vazifaga bog‘lanmasdan boshlanadi.
- **Eslatmalar va monitoring**. Muddati o‘tgan bir martalik eslatma ishga qaytgach navbatga olinadi. Takroriy jadvalda eng so‘nggi o‘tgan hodisa navbatga olinadi. Monitoring URL uchun oddiy HTTP 80 yoki HTTPS 443 porti ishlatiladi. Redirect yakuniy manzilga ulanmasdan dastlabki javob statusi sifatida hisoblanadi. Monitoring intervali bo‘sh bo‘lsa 5 daqiqa.
- **Fayllar**. Telegram orqali 15 MB gacha hujjat yoki rasm jo‘nating, so‘ng toifa yoki teglarni yozuvga kiriting. Lokal fayl asosiy nusxa. Standart kvota 500 MB.
- **Hisobotlar va sozlamalar**. Belgilangan yoki maxsus davr bo‘yicha matn, CSV va PNG. Standart hisobotlar har kuni 08:00 va 21:00, dushanba 08:30 va oy boshida 09:00. Vaqt o‘rniga `-` tegishli jadvalni o‘chiradi.

Formalarda har bir maydon uchun alohida qator ishlating. Ixtiyoriy qiymat o‘rniga `-` kiriting. Tahrirlash ko‘rinishi mavjud qiymatlar bilan ochiladi. `/cancel` formani bekor qiladi. Forma muddat tugagach yoki bot qayta boshlanganda yangidan ochiladi. Yozuvlar va ishga tushirilgan taymer SQLite’da qoladi. Qidiruvda ID, masalan `#42`, yoki nom va teg ishlatish mumkin.

## Zaxira va tiklash

Bot lokal zaxirani 03:00 da yaratadi. Yettita kunlik va undan eski davr uchun to‘rtta haftalik nusxagacha avtomatik saqlaydi. Menyudagi **Sozlamalar → Backup yaratish** ish jarayonida zaxira yaratadi. CLI orqali qo‘lda nusxa olish va tiklashdan oldin botni to‘xtating.

```bash
make backup
.venv/bin/python -m app.main verify data/backups/FAYL.zip
.venv/bin/python -m app.main restore data/backups/FAYL.zip --confirm
make health
make run
```

Tiklash mavjud bazaning zaxirasini avval yaratadi, ZIP vaqtincha ochilib SHA-256, sxema, fayllar va egasi tekshiriladi. Muhim nusxalarni boshqa himoyalangan diskka ko‘chiring. Shu owner ID va bir xil sxema bilan tiklash kerak. `.env` yoki tokenni zaxira arxiviga qo‘shmang.

## systemd

`deploy/life-os.service` fayli `/opt/life-os` va `lifeos` nomli ajratilgan tizim foydalanuvchisiga moslangan. Mahalliy ishlab turgan botni to‘xtatgandan keyin xizmatni sozlang. Avval loyiha fayllarini tanlagan serveringizga ko‘chiring.

```bash
sudo useradd --system --home-dir /opt/life-os --shell /usr/sbin/nologin lifeos
sudo chown -R lifeos:lifeos /opt/life-os
cd /opt/life-os
sudo -u lifeos make setup
sudo -u lifeos nano .env
sudo install -m 644 deploy/life-os.service /etc/systemd/system/life-os.service
sudo systemctl daemon-reload
sudo systemctl enable --now life-os
sudo systemctl status life-os
journalctl -u life-os -n 50
```

`sudo systemctl stop life-os` to‘xtatadi. `sudo systemctl restart life-os` qayta boshlaydi. Telegram “Conflict” bersa, shu token bilan boshqa qurilma yoki serverda ishlab turgan nusxani to‘xtating. Baza egasi mos kelmasa, asl `ADMIN_ID`ni tekshiring. Mavjud yozuvlar bilan egani almashtirish uchun dasturda avtomatik amal yo‘q.

## Jonli tekshiruv

1. Egasi sifatida `/start` va 14 ta menyu tugmasini oching. Ikkinchi akkauntdan `/start`, matn va hujjat jo‘nating. Botdan xabar va javob kelmasligi kerak. Guruhga qo‘shish BotFather’da bloklangan bo‘ladi. Sinov guruhida bot avvaldan bo‘lsa, u yerdagi admin buyrug‘iga ham javob bo‘lmasligi kerak.
2. Ikki hisob oching, transfer, qarz va qisman to‘lov kiriting. Hisob balanslari va hisobotni tekshiring.
3. Loyiha, vazifa, odat, eslatma va taymer yarating. Eslatma kelishini, so‘ng restartdan keyin yozuvlar va taymer qolishini tekshiring.
4. Ochiq test URL manzilini qo‘shing. Kuzatuvda status va latency chiqishini tekshiring. O‘zingiz boshqaradigan test endpointida uzilish va tiklanish xabarini ko‘ring.
5. Rasm yoki hujjat yuklang, uni Telegram’dan qayta oching. Sozlamalardan backup yarating. Ishlab turgan bazadan alohida sinov yo‘lida tiklashni sinab ko‘ring.
