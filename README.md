# Blackjack Online (Telegram Mini App)

5 kishilik stollar, yopiq xonalar, do'stni taklif qilish, reyting. Faqat virtual chiplar.

## Render.com'ga qo'yish (bepul)
1. @BotFather -> /newbot -> tokenni nusxalang.
2. render.com ga GitHub orqali kiring -> New -> Web Service -> BlackJack repository.
3. Language: Python 3
   Build Command: `pip install -r requirements.txt`
   Start Command: `python server.py`
   Instance Type: Free
4. Environment Variables: `BOT_TOKEN` = tokeningiz. Tokenni GitHub'ga yozmang.
5. Deploy. Tugagach botga /start yuboring.

## Bepul tarif cheklovlari
- Uzoq vaqt hech kim kirmasa server uxlaydi; birinchi ochilish 1 daqiqagacha cho'ziladi.
- Server qayta ishga tushsa balanslar 1000 ga qaytadi. Saqlanishi uchun ma'lumotlar bazasi kerak.

## Kompyuterda sinash
    DEV=1 python server.py
Brauzerda: http://localhost:8000/?dev=1 (ikkinchi o'yinchi: ?dev=2)
