# ⚡ AutoPay mini bot

Telegram mini app অটোপে সাইট + বট, একটাই server-এ। Python stdlib + SQLite,
কোনো বাইরের package লাগে না।

## কী কী আছে

- **মেম্বার অ্যাপ:** হোম (ওয়ালেট ব্যালেন্স, আজকের কালেকশন, লেনদেন),
  প্ল্যান (ফ্রি/প্রো/প্রিমিয়াম, মাসিক-বার্ষিক), ডিপোজিট (বিকাশ/নগদ/রকেট,
  TrxID যাচাই), API (Brand Key, create/verify endpoint), সেটিংস
  (ব্র্যান্ডের নাম ও নিজের পেমেন্ট নম্বর)।
- **এডমিন প্যানেল:** বটে `/admin` কমান্ড দিলে খুলবে (শুধু এডমিন) —
  ড্যাশবোর্ড, ইউজার (খোঁজা/ব্যালেন্স/ব্যান), ডিপোজিট অনুমোদন/বাতিল,
  প্ল্যানের দাম, সাইট সেটিংস, ব্রডকাস্ট।
- **Payment API:**
  - `POST /api/payment/create` — Header `BRAND-KEY`, body `amount`, `method`
  - `POST /api/payment/verify` — Header `BRAND-KEY`, body `payment_id`, `trx_id`
  - এক TrxID একবারই কাজ করবে, double credit হবে না।
- **SMS endpoint:** `POST /api/sms` — Header `X-SMS-Secret`,
  body `trx_id`, `amount`, `method`। SMS app থেকে TrxID এলে মিল থাকা
  ডিপোজিট নিজে নিজে অনুমোদন হয়ে ব্যালেন্স যোগ হবে।

## Railway-তে চালানো (ধাপে ধাপে)

1. Railway-তে **New Project → Deploy from GitHub repo** → এই repo বেছে নাও।
2. Service-এ **Volume** যোগ করো, mount path দাও **`/data`**
   (না দিলে redeploy-তে ব্যালেন্স/ডেটা মুছে যাবে)।
3. **Variables**-এ বসাও (token কখনো chat/code-এ না):
   - `BOT_TOKEN` — BotFather থেকে নতুন বটের token
   - `ADMIN_IDS` — তোমার Telegram ID
   - `SECRET_KEY` — লম্বা random গোপন লেখা, পরে বদলাবে না
   - `DB_PATH` — `/data/data.db`
4. **Settings → Networking → Generate Domain** দিয়ে domain বানাও।
5. Variables-এ `PUBLIC_URL=https://তোমার-domain` বসিয়ে আবার deploy করো।
   Server নিজেই webhook আর মেনু বাটন সেট করে দেবে।
6. বটে `/start` দাও → অ্যাপ খুলবে। `/admin` দিলে এডমিন প্যানেল।
7. এডমিন প্যানেল → সেটিংস-এ বিকাশ/নগদ/রকেট ডিপোজিট নম্বর আর
   প্ল্যানের দাম বসিয়ে সেভ করো।

## Local test

```bash
ALLOW_DEMO=1 ADMIN_IDS=111 SECRET_KEY=testsecret12345678901234567890 \
DB_PATH=/tmp/autopay.db PORT=8080 python3 server.py
# browser: http://localhost:8080/?demo=111
python3 test_api.py
```

⚠️ `ALLOW_DEMO=1` শুধু local test-এর জন্য, live-এ কখনো দেবে না।
