# Blackjack Telegram bot (virtual chiplar)

## 1. Bot oching
Telegram'da @BotFather -> /newbot -> nom bering -> tokenni nusxalang.
Tokenni hech kimga yubormang.

## 2. Mini App'ni internetga qo'ying (bepul, GitHub Pages)
1. github.com da yangi public repository oching: `blackjack`
2. `index.html` faylini yuklang (Add file -> Upload files)
3. Settings -> Pages -> Branch: `main` -> Save
4. 1-2 daqiqadan keyin manzil chiqadi: https://USERNAME.github.io/blackjack/

## 3. Botni ishga tushiring (Python 3.8+)
Windows (PowerShell):

    $env:BOT_TOKEN="token"
    $env:WEBAPP_URL="https://USERNAME.github.io/blackjack/"
    python bot.py

Linux / macOS:

    BOT_TOKEN="token" WEBAPP_URL="https://USERNAME.github.io/blackjack/" python3 bot.py

Bot ishlashi uchun bot.py ishlab turishi kerak. 24/7 uchun uni serverga (VPS) qo'ying.

## Eslatma
Balans o'yinchining Telegram'ida saqlanadi, shuning uchun bilimdon o'yinchi uni
o'zgartira oladi. Reyting yoki turnir qo'shsangiz, o'yin hisobini serverga ko'chirish kerak.
