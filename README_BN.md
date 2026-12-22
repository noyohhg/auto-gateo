# ⚡ QuickPay mini bot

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
- **SMS App (Android):** `android/` ফোল্ডারে পুরো app, GitHub Actions
  দিয়ে APK build হয় (`.github/workflows/build-apk.yml`)। যেই ফোনে
  বিকাশ/নগদ/রকেটের টাকা-আসা SMS আসে, সেই ফোনে app বসালে TrxID
  নিজে নিজে সার্ভারে যাবে। প্রতি মেম্বারের **নিজের আলাদা SMS Secret
  Key** মিনি অ্যাপের API পেজে থাকে — একজনের key দিয়ে আরেকজনের
  ডিপোজিট/পেমেন্ট যাচাই করা যাবে না।
- **SMS endpoint:** `POST /api/sms` — Header `X-SMS-Secret`
  (মেম্বারের নিজের key), body `trx_id`, `amount`, `method`, `sender`,
  `phone`, `raw`। TrxID মিললে ডিপোজিট নিজে নিজে অনুমোদন হবে।
  `POST /api/sms/ping` দিয়ে app সংযোগ পরীক্ষা করে।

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

## 📱 SMS App: APK পাওয়া আর মেম্বার setup

**মালিক (তুমি) — APK বের করে লিংক বসানো:**

1. GitHub repo → **Actions** ট্যাব → **APK বানাও (QuickPay SMS)** →
   **Run workflow** চাপ দাও (android code push হলেও নিজে নিজে চলবে)।
2. Build শেষ হলে ওই run-এর নিচে **Artifacts → autopay-sms-app**
   থেকে ZIP নামাও, ভিতরে `app-debug.apk` আছে।
3. APK ফাইলটা কোথাও আপলোড করে (যেমন Telegram channel / GitHub
   Release) ডাউনলোড লিংক নাও।
4. বটে `/admin` → এডমিন প্যানেল → সেটিংস → **SMS App APK ডাউনলোড
   লিংক**-এ লিংক বসিয়ে সেভ করো। মেম্বাররা মিনি অ্যাপের API পেজে
   **SMS App ডাউনলোড** বাটনে পেয়ে যাবে।

**মেম্বার — নিজের ফোনে setup:**

1. মিনি অ্যাপ → **API** পেজ → **SMS App ডাউনলোড** → install করো
   (Android জিজ্ঞেস করলে "এই উৎস থেকে install অনুমতি" দাও)।
2. একই API পেজ থেকে **Server URL** আর **নিজের SMS Secret Key**
   কপি করে app-এ বসাও।
3. নিজের বিকাশ/নগদ/রকেট নম্বর বসাও (মিনি অ্যাপের সেটিংসেও একই
   নম্বর রাখো), **সেভ** চাপ দাও, চালু switch **ON** করো।
4. **SMS permission দিন** → Allow। **ব্যাটারি সাশ্রয় বন্ধ করুন**
   → Allow (না হলে ফোন app বন্ধ করে দিতে পারে)।
5. **সংযোগ পরীক্ষা** চাপ দাও — ✅ আসলেই setup শেষ।
6. এরপর ওই ফোনে টাকা আসার SMS এলেই TrxID সার্ভারে যাবে, ডিপোজিট/
   পেমেন্ট অটো যাচাই হবে। ফোনে ইন্টারনেট থাকতে হবে; না থাকলে
   app queue-তে রেখে পরে আবার পাঠাবে।

⚠️ Secret Key কাউকে দিও না। App শুধু বিকাশ/নগদ/রকেটের টাকা-আসা
SMS পড়ে, অন্য SMS পড়ে না, টাকা পাঠানোর SMS-ও ধরে না।
