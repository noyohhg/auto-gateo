#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QuickPay mini bot — Telegram mini app + bot + payment API, একটাই server।
শুধু Python stdlib, SQLite database। Railway-তে সহজে চলে।

Env:
  BOT_TOKEN    BotFather token (code-এ কখনো না)
  ADMIN_IDS    admin Telegram ID, কমা দিয়ে (যেমন 111,222)
  SECRET_KEY   লম্বা random গোপন লেখা (webhook/SMS secret-এর ভিত্তি)
  PUBLIC_URL   https://তোমার-domain (mini app + webhook-এর জন্য)
  DB_PATH      database ফাইল (Railway volume-এ /data/data.db)
  PORT         Railway নিজে দেয়
  SMS_SECRET   (ঐচ্ছিক) SMS app-এর secret; না দিলে SECRET_KEY থেকে তৈরি হয়
  ALLOW_DEMO   1 দিলে browser demo login (শুধু local test-এ, live-এ কখনো না)
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_IDS = {x.strip() for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
def _resolve_db_path():
    """Database সবসময় Railway Volume-এ থাকবে, যাতে bot update/redeploy-এ
    user, balance, Brand Key, SMS Secret Key কিছুই না মুছে।
    ১) DB_PATH variable থাকলে সেটাই। ২) না থাকলে Railway Volume-এর
    mount path (RAILWAY_VOLUME_MOUNT_PATH) নিজে নিজে ধরে নেবে।
    ৩) /data folder থাকলে (volume mount) সেটা। ৪) শেষে local ফাইল।"""
    env = os.environ.get("DB_PATH", "").strip()
    if env:
        return env
    vol = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    if vol:
        return os.path.join(vol, "data.db")
    if os.path.isdir("/data"):
        return "/data/data.db"
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.db")


DB_PATH = _resolve_db_path()
VOLUME_MOUNT = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()


def db_on_volume():
    """DB আসলেই volume-এ আছে কিনা — না থাকলে redeploy-এ data মুছতে পারে।"""
    if VOLUME_MOUNT:
        return os.path.abspath(DB_PATH).startswith(
            os.path.abspath(VOLUME_MOUNT) + os.sep)
    # Railway-তে volume থাকলে RAILWAY_VOLUME_MOUNT_PATH আসবেই; না এলে
    # /data শুধু container-এর folder, redeploy-এ মুছে যাবে — নিরাপদ না।
    if os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_SERVICE_ID"):
        return False
    return os.path.abspath(DB_PATH).startswith("/data/")
PORT = int(os.environ.get("PORT", "8080"))
ALLOW_DEMO = os.environ.get("ALLOW_DEMO", "") == "1"
SMS_SECRET = os.environ.get("SMS_SECRET", "").strip() or (
    hashlib.sha256(("sms:" + SECRET_KEY).encode()).hexdigest()[:40] if SECRET_KEY else "")
WEBHOOK_SECRET = hashlib.sha256(("webhook:" + SECRET_KEY).encode()).hexdigest()[:32] if SECRET_KEY else "dev"
BASE = os.path.dirname(os.path.abspath(__file__))
# সব মোবাইল ব্যাংকিং মাধ্যম (SMS দিয়ে যাচাই) + Binance Pay ($/USDT)
METHODS = ("bkash", "nagad", "rocket", "upay", "cellfin", "tap",
           "surecash", "mcash", "okwallet")
PAY_METHODS = METHODS + ("binance",)    # Binance Pay: SMS নেই, Order ID দিয়ে যাচাই
METHOD_BN = {"bkash": "বিকাশ", "nagad": "নগদ", "rocket": "রকেট",
             "upay": "উপায়", "cellfin": "সেলফিন", "tap": "ট্যাপ",
             "surecash": "শিওরক্যাশ", "mcash": "এমক্যাশ",
             "okwallet": "ওকে ওয়ালেট", "binance": "Binance Pay"}
BINANCE_DEFAULT_RATE = 120  # 1 USDT = কত টাকা (মেম্বার/এডমিন বদলাতে পারবে)
# Binance কাস্টমার list-এ দেখাবে শুধু ON + UID/Pay ID/wallet address
# (BEP20/TRC20/ERC20 ইত্যাদি) বসানো থাকলে; সেটআপ screen-এ সবসময় থাকবে।
BINANCE_FIELDS = (("uid", "Binance UID"), ("pay_id", "Binance Pay ID"),
                  ("bep20", "BEP20 (BSC)"), ("trc20", "TRC20 (Tron)"),
                  ("erc20", "ERC20 (Ethereum)"), ("polygon", "Polygon"),
                  ("arbitrum", "Arbitrum"), ("solana", "Solana"))
BINANCE_SETTING_KEYS = tuple("binance_" + k for k, _ in BINANCE_FIELDS
                             if k != "pay_id")  # pay_id = পুরনো binance_number
BINANCE_USER_COLS = tuple("binance_" + k for k, _ in BINANCE_FIELDS
                          if k != "pay_id")
PLANS = ("free", "pro", "premium")

# ------------------------------------------------------------ SMS App update
# নতুন App version বের করলে শুধু এই দুটো বাড়ালেই হবে (সঙ্গে android
# build.gradle-এর versionCode/versionName + নতুন APK static-এ বসানো):
# member-দের পুরনো App খুললেই "আপডেট করুন" popup আসবে, Update চাপলেই
# নতুন APK download হয়ে install screen খুলবে।
APP_VERSION_CODE = 28
APP_VERSION_NAME = "5.7"
# এর চেয়ে পুরনো App হলে update বাধ্যতামূলক (popup বন্ধ করা যাবে না)।
# 0 = কখনো বাধ্যতামূলক না, member "পরে করব" বলতে পারবে।
APP_MIN_VERSION_CODE = 28  # force update: popup miss ঠিক করা হয়েছে
APP_UPDATE_MESSAGE = ("নতুন update v5.7: ডিপোজিট ফি এখন প্রতি মেম্বার নিজে "
                      "App-এর প্রোফাইল থেকে ON/OFF + % সেট করতে পারবেন — "
                      "আপনার নিজের পেমেন্ট পেজে আপনার ফি-ই চলবে (১০০ নিতে "
                      "১% ফিতে কাস্টমার পাঠাবে ১০১, ব্যালেন্সে যোগ ১০০); "
                      "ফি বন্ধ রাখলে ফ্রি। আগের setup/নম্বর/history সব "
                      "থেকে যাবে। Update না করলে App চলবে না।")

# SMS ধরার পর verify করার সময়সীমা: ৩০ মিনিট (আগে ৫ মিনিট ছিল —
# কাস্টমার দেরি করলে / queue দেরিতে পৌঁছালে SMS miss হয়ে যেত)।
# পার হলে বা App থেকে remove করলে ওই TrxID আর verify হবে না।
# এক TrxID একবারই credit হবে (used flag), তাই সময় বাড়ালেও
# double credit হবে না।
SMS_EXPIRY_SECONDS = 1800
SMS_EXPIRED_MSG = "৩০ মিনিট পার হয়ে গেছে — এই TrxID আর verify হবে না"
SMS_REMOVED_MSG = "এই মেসেজ remove করা হয়েছে — এই TrxID আর verify হবে না"

_BN_DIGITS_TRX = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def clean_trx(v):
    """TrxID পরিষ্কার: বাংলা সংখ্যা, space, hyphen, label মিশে গেলেও ঠিক ID।"""
    t = str(v or "").translate(_BN_DIGITS_TRX).upper()
    t = re.sub(r"[^A-Z0-9]", "", t)
    for p in ("TRXID", "TXNID", "TRANSACTIONID"):
        if t.startswith(p) and len(t) > len(p) + 5:
            t = t[len(p):]
    return t

_lock = threading.Lock()


def db():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init_db():
    # পুরনো local database থাকলে আর নতুন জায়গায় (volume) না থাকলে
    # copy করে নেবে — Secret Keyসহ সব data থেকে যাবে, আবার সেট লাগবে না।
    try:
        legacy = os.path.join(BASE, "data.db")
        if os.path.abspath(DB_PATH) != os.path.abspath(legacy) \
                and not os.path.isfile(DB_PATH) and os.path.isfile(legacy):
            os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
            with open(legacy, "rb") as src, open(DB_PATH, "wb") as dst:
                dst.write(src.read())
    except Exception:
        pass
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      tg_id TEXT PRIMARY KEY, name TEXT DEFAULT '', username TEXT DEFAULT '',
      balance REAL DEFAULT 0, plan TEXT DEFAULT 'free', plan_expires INTEGER DEFAULT 0,
      brand_key TEXT DEFAULT '', brand_name TEXT DEFAULT '',
      bkash TEXT DEFAULT '', nagad TEXT DEFAULT '', rocket TEXT DEFAULT '',
      banned INTEGER DEFAULT 0, created INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS transactions(
      id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id TEXT, type TEXT, amount REAL,
      note TEXT DEFAULT '', trx_id TEXT DEFAULT '', created INTEGER);
    CREATE TABLE IF NOT EXISTS deposits(
      id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id TEXT, method TEXT, amount REAL,
      trx_id TEXT UNIQUE, status TEXT DEFAULT 'pending', created INTEGER);
    CREATE TABLE IF NOT EXISTS payments(
      id TEXT PRIMARY KEY, tg_id TEXT, amount REAL, method TEXT DEFAULT '',
      trx_id TEXT DEFAULT '', status TEXT DEFAULT 'pending',
      metadata TEXT DEFAULT '', created INTEGER, paid_at INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sms_trx(
      trx_id TEXT PRIMARY KEY, method TEXT DEFAULT '', amount REAL DEFAULT 0,
      sender TEXT DEFAULT '', raw TEXT DEFAULT '', used INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS force_channels(
      id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT UNIQUE,
      link TEXT DEFAULT '', title TEXT DEFAULT '',
      active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0, created INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS plans(
      id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT UNIQUE, name TEXT,
      price_month REAL DEFAULT 0, price_year REAL DEFAULT 0,
      features TEXT DEFAULT '', sort INTEGER DEFAULT 0,
      active INTEGER DEFAULT 1, created INTEGER DEFAULT 0);
    """)
    defaults = {
        "site_name": "QuickPay", "min_deposit": "10",
        "bkash_number": "", "nagad_number": "", "rocket_number": "",
        "bkash_on": "1", "nagad_on": "1", "rocket_on": "1",
        "upay_number": "", "cellfin_number": "", "tap_number": "",
        "surecash_number": "", "mcash_number": "", "okwallet_number": "",
        "upay_on": "1", "cellfin_on": "1", "tap_on": "1",
        "surecash_on": "1", "mcash_on": "1", "okwallet_on": "1",
        # ডিপোজিট ফি: admin ON করলে ব্যালেন্সের টাকার উপর % ফি যোগ
        # করে পাঠাতে হবে (১০০ নিতে ১% ফিতে ১০১); OFF = ফ্রি (১০০=১০০)
        "deposit_fee_on": "0", "deposit_fee_percent": "1",
        "binance_on": "1", "binance_number": "",
        "binance_uid": "", "binance_bep20": "", "binance_trc20": "",
        "binance_erc20": "", "binance_polygon": "",
        "binance_arbitrum": "", "binance_solana": "",
        "binance_rate": str(BINANCE_DEFAULT_RATE),
        "autopay_on": "1", "registration_on": "1", "maintenance": "0",
        "plan_pro_month": "299", "plan_pro_year": "2990",
        "plan_premium_month": "599", "plan_premium_year": "5990",
        "welcome_text": "স্বাগতম! নিচের বাটনে ট্যাপ করে অ্যাপ খুলুন।",
        "sms_app_url": "",
        "live_channel": "", "live_channel_on": "0",
        "force_channel": "", "force_channel_link": "", "force_join_on": "0",
        "referral_on": "1", "referral_percent": "10", "bot_username": "",
        "referral_fixed_amount": "0", "referral_lifetime_on": "1",
        "referral_days": "0", "admin_brand_key": "",
        "manual_deposit_on": "1",
        "welcome_photo_on": "1", "welcome_photo_url": "",
        "welcome_photo_b64": "", "welcome_photo_type": "image/jpeg",
        "welcome_photo_ts": "0",
        "live_on_deposit": "1", "live_on_plan": "1",
        "live_on_member": "1", "live_on_payment": "1",
        "effect_on": "1", "panel_effect": "glow",
    }
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)", (k, v))
    # নাম বদল: পুরনো default নাম থাকলে QuickPay হয়ে যাবে
    # (এডমিন নিজে অন্য নাম বসালে সেটা বদলাবে না)
    c.execute("UPDATE settings SET v='QuickPay' WHERE k='site_name' "
              "AND v IN ('AutoPay BD','AutoPay','AUTO PA BD')")
    # ফোর্স জয়েন: আগের একটা চ্যানেল থাকলে নতুন তালিকায় চলে যাবে,
    # এরপর এডমিন একটা একটা করে যত খুশি চ্যানেল যোগ করতে পারবে
    if not c.execute("SELECT 1 FROM force_channels LIMIT 1").fetchone():
        _fc = channel_norm(setting(c, "force_channel"))
        if _fc:
            c.execute("INSERT OR IGNORE INTO force_channels"
                      "(channel,link,title,active,sort,created) VALUES(?,?,?,?,1,?)",
                      (_fc, setting(c, "force_channel_link"), _fc, 1, now()))
    # প্ল্যানের নতুন field: FREE/PAID, লেনদেন limit, মেয়াদ (দিন), note
    plcols = {r[1] for r in c.execute("PRAGMA table_info(plans)")}
    for col, ddl in (("is_paid", "INTEGER DEFAULT 0"), ("txn_limit", "INTEGER DEFAULT 0"),
                     ("days", "INTEGER DEFAULT 30"), ("note", "TEXT DEFAULT ''")):
        if col not in plcols:
            c.execute(f"ALTER TABLE plans ADD COLUMN {col} {ddl}")
            if col == "is_paid":
                c.execute("UPDATE plans SET is_paid=1 WHERE price_month>0 OR price_year>0")
            if col == "txn_limit":
                c.execute("UPDATE plans SET txn_limit=100 WHERE slug='free'")
    # ইউজারের plan ব্যবহার + refer
    uucols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
    for col, ddl in (("plan_used", "INTEGER DEFAULT 0"), ("plan_used_key", "TEXT DEFAULT ''"),
                     ("referred_by", "TEXT DEFAULT ''"), ("ref_code", "TEXT DEFAULT ''"),
                     ("ref_commission_count", "INTEGER DEFAULT 0"),
                     ("photo_url", "TEXT DEFAULT ''")):
        if col not in uucols:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    for r in c.execute("SELECT tg_id FROM users WHERE ref_code='' OR ref_code IS NULL").fetchall():
        c.execute("UPDATE users SET ref_code=? WHERE tg_id=?",
                  (secrets.token_hex(4).upper(), r["tg_id"]))
    # প্ল্যান: এডমিন নিজে তৈরি/ডিলিট করতে পারবে; প্রথমবার আগের ৩টা বসে যাবে
    if not c.execute("SELECT 1 FROM plans LIMIT 1").fetchone():
        seed = [
            ("free", "ফ্রি", 0, 0,
             "Payment API\nTrxID যাচাই\n১০০টা লেনদেন", 1),
            ("pro", "প্রো", float(setting(c, "plan_pro_month", "299") or 299),
             float(setting(c, "plan_pro_year", "2990") or 2990),
             "সব ফ্রি সুবিধা\nআনলিমিটেড পেমেন্ট\nSMS অটো যাচাই\nঅগ্রাধিকার সাপোর্ট", 2),
            ("premium", "প্রিমিয়াম", float(setting(c, "plan_premium_month", "599") or 599),
             float(setting(c, "plan_premium_year", "5990") or 5990),
             "সব প্রো সুবিধা\nকাস্টম ব্র্যান্ডিং\nWebhook\nVIP সাপোর্ট", 3),
        ]
        for slug, name, pm, py, feat, sort in seed:
            c.execute("INSERT OR IGNORE INTO plans(slug,name,price_month,price_year,"
                      "features,sort,active,created,is_paid,txn_limit,days,note) "
                      "VALUES(?,?,?,?,?,?,1,?,?,?,?,?)",
                      (slug, name, pm, py, feat, sort, now(),
                       1 if pm > 0 else 0, 100 if slug == "free" else 0, 30,
                       "শুরু করার জন্য" if slug == "free" else ""))
    # ডিজাইনে emoji নয়: পুরনো প্ল্যানের নাম/সুবিধা/নোট থেকে emoji সরিয়ে দাও
    _emoji_re = re.compile(r"[\U0001F000-\U0001FAFF\u2190-\u2BFF\uFE0F]")
    for r in c.execute("SELECT id,name,features,note FROM plans").fetchall():
        cleaned = tuple(re.sub(r"[ \t]{2,}", " ",
                               _emoji_re.sub("", r[k] or "")).strip()
                        for k in ("name", "features", "note"))
        if cleaned != (r["name"], r["features"], r["note"]):
            c.execute("UPDATE plans SET name=?,features=?,note=? WHERE id=?",
                      (*cleaned, r["id"]))
    # পুরনো database-এর জন্য migration: প্রতি মেম্বারের আলাদা SMS secret
    ucols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
    if "sms_secret" not in ucols:
        c.execute("ALTER TABLE users ADD COLUMN sms_secret TEXT DEFAULT ''")
    if "numbers_json" not in ucols:
        # App থেকে add করা সব নম্বর (প্রতি method-এ একাধিক)
        c.execute("ALTER TABLE users ADD COLUMN numbers_json TEXT DEFAULT ''")
    # Binance Pay: মেম্বারের নিজের Pay ID/UID + USDT rate + (ঐচ্ছিক)
    # read-only API key/secret — secret encrypted থাকে, কখনো বাইরে যায় না
    # callback_url: পেমেন্ট paid হলে মেম্বারের নিজের বট/panel-এ খবর যাবে
    for col, ddl in (("binance_pay_id", "TEXT DEFAULT ''"),
                     ("binance_uid", "TEXT DEFAULT ''"),
                     ("binance_bep20", "TEXT DEFAULT ''"),
                     ("binance_trc20", "TEXT DEFAULT ''"),
                     ("binance_erc20", "TEXT DEFAULT ''"),
                     ("binance_polygon", "TEXT DEFAULT ''"),
                     ("binance_arbitrum", "TEXT DEFAULT ''"),
                     ("binance_solana", "TEXT DEFAULT ''"),
                     ("binance_rate", "REAL DEFAULT 0"),
                     ("binance_api_key", "TEXT DEFAULT ''"),
                     ("binance_api_secret", "TEXT DEFAULT ''"),
                     ("callback_url", "TEXT DEFAULT ''"),
                     ("methods_off", "TEXT DEFAULT ''"),
                     # প্রতি মেম্বারের নিজের ডিপোজিট ফি (App/প্রোফাইল থেকে)
                     ("deposit_fee_on", "INTEGER DEFAULT 0"),
                     ("deposit_fee_percent", "REAL DEFAULT 1"),
                     ("deposit_fee_set", "INTEGER DEFAULT 0")):
        if col not in ucols:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    # payment page থেকে বট/panel-এ ফেরার লিংক (autopay-return: success/cancel URL)
    pcols = {r[1] for r in c.execute("PRAGMA table_info(payments)")}
    if "success_url" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN success_url TEXT DEFAULT ''")
    if "cancel_url" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN cancel_url TEXT DEFAULT ''")
    # review কলাম পুরনো ডেটার জন্য রাখা — Binance এখন শুধু অটো যাচাই
    if "review" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN review INTEGER DEFAULT 0")
    if "submitted_at" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN submitted_at INTEGER DEFAULT 0")
    # প্রতি পেমেন্টের নিজের callback লিংক (create-এ দিলে) + পাঠানো হয়েছে কিনা,
    # যাতে paid খবর একবারই যায়, fail হলে আবার চেষ্টা হয়
    if "callback_url" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN callback_url TEXT DEFAULT ''")
    if "callback_sent" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN callback_sent INTEGER DEFAULT 0")
    # ফি: amount = ব্যালেন্সে যোগ হবে, send_amount = পাঠাতে হবে
    for _tbl in ("deposits", "payments"):
        _cols = {r[1] for r in c.execute(f"PRAGMA table_info({_tbl})")}
        for _col in ("send_amount", "fee"):
            if _col not in _cols:
                c.execute(f"ALTER TABLE {_tbl} ADD COLUMN {_col} REAL DEFAULT 0")
        c.execute(f"UPDATE {_tbl} SET send_amount=amount "
                  "WHERE COALESCE(send_amount,0)=0")
    scols = {r[1] for r in c.execute("PRAGMA table_info(sms_trx)")}
    if "tg_id" not in scols:
        c.execute("ALTER TABLE sms_trx ADD COLUMN tg_id TEXT DEFAULT ''")
    # ৫ মিনিট expiry + remove: expires_at পার হলে বা removed=1 হলে
    # ওই TrxID আর verify হবে না। পুরনো row-তে created থেকে হিসাব।
    if "expires_at" not in scols:
        c.execute("ALTER TABLE sms_trx ADD COLUMN expires_at INTEGER DEFAULT 0")
    if "removed" not in scols:
        c.execute("ALTER TABLE sms_trx ADD COLUMN removed INTEGER DEFAULT 0")
    c.execute("UPDATE sms_trx SET expires_at=COALESCE(created,0)+? "
              "WHERE COALESCE(expires_at,0)=0", (SMS_EXPIRY_SECONDS,))
    # আগের ৫-মিনিটের row-ও ৩০ মিনিট পর্যন্ত বাড়বে (used/remove বাদে)
    c.execute("UPDATE sms_trx SET expires_at=COALESCE(created,0)+? "
              "WHERE COALESCE(used,0)=0 AND COALESCE(removed,0)=0 "
              "AND COALESCE(expires_at,0)<COALESCE(created,0)+?",
              (SMS_EXPIRY_SECONDS, SMS_EXPIRY_SECONDS))
    # একই TrxID আলাদা মেম্বারের নামে আলাদা row থাকবে, যাতে কেউ অন্যের
    # TrxID আগে পাঠিয়ে আটকে দিতে না পারে: primary key (trx_id, tg_id)
    pk = {r[1] for r in c.execute("PRAGMA table_info(sms_trx)") if r[5]}
    if pk != {"trx_id", "tg_id"}:
        c.executescript("""
        CREATE TABLE sms_trx_new(
          trx_id TEXT, method TEXT DEFAULT '', amount REAL DEFAULT 0,
          sender TEXT DEFAULT '', raw TEXT DEFAULT '', used INTEGER DEFAULT 0,
          created INTEGER, tg_id TEXT DEFAULT '',
          expires_at INTEGER DEFAULT 0, removed INTEGER DEFAULT 0,
          PRIMARY KEY(trx_id, tg_id));
        INSERT OR IGNORE INTO sms_trx_new
          SELECT trx_id,method,amount,sender,raw,used,created,tg_id,
                 expires_at,removed FROM sms_trx;
        DROP TABLE sms_trx;
        ALTER TABLE sms_trx_new RENAME TO sms_trx;
        """)
    c.commit()
    c.close()


def setting(c, k, default=""):
    r = c.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def set_setting(c, k, v):
    c.execute("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
              (k, str(v)))


def now():
    return int(time.time())


_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def money(x):
    # বাংলা সংখ্যা (১০০), কমা, ৳ চিহ্ন দিলেও চলবে; ভুল লেখা হলে 0
    # (আগে float() crash করে 500 error দিত, লিংক তৈরি হতো না)
    try:
        s = str(x or 0).translate(_BN_DIGITS)
        s = s.replace(",", "").replace("৳", "").strip()
        return round(float(s or 0) + 1e-9, 2)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- auth
def verify_init_data(init_data):
    """Telegram WebApp initData HMAC যাচাই। ঠিক হলে user dict, না হলে None।"""
    if not init_data or not BOT_TOKEN:
        return None
    try:
        pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        got = pairs.pop("hash", "")
        check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if now() - int(pairs.get("auth_date", 0)) > 86400:
            return None
        return json.loads(pairs.get("user", "{}"))
    except Exception:
        return None


def get_or_create_user(c, tg, ref_code=""):
    tg_id = str(tg.get("id", ""))
    if not tg_id:
        return None
    row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    if row is None:
        if setting(c, "registration_on", "1") != "1" and tg_id not in ADMIN_IDS:
            return None
        name = (tg.get("first_name", "") + " " + tg.get("last_name", "")).strip()
        referred_by = ""
        rc = str(ref_code or "").strip().upper()
        if rc.startswith("REF_"):
            rc = rc[4:]
        if rc:
            ref = c.execute("SELECT tg_id FROM users WHERE UPPER(ref_code)=?",
                            (rc,)).fetchone()
            if ref and str(ref["tg_id"]) != tg_id:
                referred_by = str(ref["tg_id"])
        c.execute("INSERT INTO users(tg_id,name,username,brand_key,sms_secret,created,"
                  "ref_code,referred_by) VALUES(?,?,?,?,?,?,?,?)",
                  (tg_id, name, tg.get("username", ""), secrets.token_hex(20),
                   secrets.token_hex(20), now(), secrets.token_hex(4).upper(), referred_by))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
        _rows = [("🙂", "মেম্বার", user_label(row))]
        if referred_by:
            _rows.append(("🎁", "", "রেফার দিয়ে এসেছেন"))
        live_notify(c, live_card("🎉", "নতুন মেম্বার যোগ দিয়েছেন", _rows),
                    "member")
        # রেফার fixed বোনাস: নতুন মেম্বার এলেই রেফারকারী একবার নির্দিষ্ট টাকা পাবে
        _fixed = money(setting(c, "referral_fixed_amount", "0"))
        if referred_by and _fixed > 0 and setting(c, "referral_on", "1") == "1" \
                and c.execute("SELECT 1 FROM users WHERE tg_id=? AND banned=0",
                              (referred_by,)).fetchone():
            credit(c, referred_by, _fixed, "referral",
                   f"রেফার বোনাস (নতুন মেম্বার {user_label(row)})")
            c.commit()
            threading.Thread(target=tg_pretty, args=(referred_by,
                f"{pe('🎁')} <b>রেফার বোনাস পেয়েছেন!</b>\n{DIVIDER}\n"
                f"{pe('🙂')} <b>নতুন মেম্বার:</b> {hesc(user_label(row))}\n"
                f"{pe('💰')} <b>বোনাস:</b> <code>৳{_fixed:.2f}</code>\n"
                f"{pe('✅')} টাকাটা আপনার ব্যালেন্সে যোগ হয়েছে।\n{DIVIDER}\n"
                f"{pe('⚡')} <b>QuickPay</b> · অটো পেমেন্ট সার্ভিস"),
                daemon=True).start()
    if not row["ref_code"]:
        c.execute("UPDATE users SET ref_code=? WHERE tg_id=?",
                  (secrets.token_hex(4).upper(), tg_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    # বট চালু করলেই ওর Telegram নাম/username/প্রোফাইল ছবি তাজা থাকবে
    _nm = (tg.get("first_name", "") + " " + tg.get("last_name", "")).strip()
    _un = tg.get("username", "") or ""
    _ph = tg.get("photo_url", "") or ""
    if (_nm and _nm != row["name"]) or (_un and _un != row["username"]) or \
            (_ph and "photo_url" in row.keys() and _ph != row["photo_url"]):
        c.execute("UPDATE users SET name=?,username=?,photo_url=? WHERE tg_id=?",
                  (_nm or row["name"], _un or row["username"],
                   _ph or (row["photo_url"] if "photo_url" in row.keys() else ""),
                   tg_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    if not (row["brand_key"] or "").strip():
        # পুরনো/restore করা account-এ Brand Key খালি থাকলে লিংক তৈরি
        # "Invalid Brand Key" দিয়ে আটকে যেত — নিজে নিজে নতুন Key বসবে
        c.execute("UPDATE users SET brand_key=? WHERE tg_id=?",
                  (secrets.token_hex(20), tg_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    if not row["sms_secret"]:
        c.execute("UPDATE users SET sms_secret=? WHERE tg_id=?",
                  (secrets.token_hex(20), tg_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    return row


def is_admin(tg_id):
    return str(tg_id) in ADMIN_IDS


def plan_active(u):
    # মেয়াদ 0 = আজীবন; মেয়াদ শেষ হলে ফ্রি প্ল্যানে ফিরে যাবে
    if u["plan"] and (not u["plan_expires"] or u["plan_expires"] > now()):
        return u["plan"]
    return "free"


def get_plans(c, active_only=False):
    q = "SELECT * FROM plans"
    if active_only:
        q += " WHERE active=1"
    q += " ORDER BY sort, id"
    return [dict(r) for r in c.execute(q)]


def plan_row(c, slug):
    return c.execute("SELECT * FROM plans WHERE slug=?", (slug,)).fetchone()


def user_label(u):
    if not u:
        return "ইউজার"
    name = (u["name"] or "ইউজার") if "name" in u.keys() else "ইউজার"
    un = u["username"] if "username" in u.keys() else ""
    return name + (f" (@{un})" if un else "")


def plan_usage(c, u):
    """চলমান প্ল্যান + লেনদেন limit ব্যবহার। limit 0 = আনলিমিটেড।"""
    slug = plan_active(u)
    row = plan_row(c, slug)
    if row is None:  # প্ল্যান ডিলিট হয়ে গেলে ফ্রি-র নিয়ম
        row = plan_row(c, "free")
        slug = "free"
    limit = int(row["txn_limit"] or 0) if row else 0
    key = f"{slug}:{u['plan_expires']}"
    used = int(u["plan_used"] or 0) if (u["plan_used_key"] or "") == key else 0
    return {"slug": slug, "name": row["name"] if row else slug,
            "is_paid": int(row["is_paid"] or 0) if row else 0,
            "limit": limit, "used": used,
            "left": None if limit == 0 else max(0, limit - used),
            "exhausted": bool(limit and used >= limit),
            "days": int(row["days"] or 0) if row else 0,
            "note": (row["note"] or "") if row else "",
            "expires": u["plan_expires"] if slug == u["plan"] else 0,
            "key": key}


LIMIT_MSG = ("আপনার প্ল্যানের লেনদেন লিমিট শেষ হয়ে গেছে। "
             "আগে প্ল্যান কিনুন, তারপর আবার যাচাই হবে।")


def count_txn(c, tg_id):
    """সফল পেমেন্ট যাচাই = ১টা লেনদেন। Caller-এর transaction-এ চলবে।"""
    u = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    if not u:
        return
    use = plan_usage(c, u)
    c.execute("UPDATE users SET plan_used=?, plan_used_key=? WHERE tg_id=?",
              (use["used"] + 1, use["key"], tg_id))


def channel_norm(v):
    """@channel / https://t.me/channel / -100123 — সব এক আকারে।"""
    v = str(v or "").strip()
    v = re.sub(r"^https?://t\.me/", "", v).strip("/")
    if v and not v.startswith(("@", "-")) and v.replace("_", "").isalnum():
        v = "@" + v
    return v[:80]


def channel_link(c, which="force"):
    link = setting(c, which + "_channel_link").strip()
    if link.startswith("https://"):
        return link
    ch = channel_norm(setting(c, which + "_channel"))
    return "https://t.me/" + ch[1:] if ch.startswith("@") else ""


def force_channel_rows(c, active_only=False):
    """ফোর্স জয়েন চ্যানেলের তালিকা — যত খুশি যোগ করা যায়।"""
    q = "SELECT * FROM force_channels"
    if active_only:
        q += " WHERE active=1"
    q += " ORDER BY sort,id"
    out = []
    for r in c.execute(q).fetchall():
        ch = channel_norm(r["channel"])
        if not ch:
            continue
        link = (r["link"] or "").strip()
        if not link.startswith("https://"):
            link = "https://t.me/" + ch[1:] if ch.startswith("@") else ""
        out.append({"id": r["id"], "channel": ch, "link": link,
                    "title": (r["title"] or "").strip() or ch,
                    "active": bool(r["active"])})
    return out


def sync_legacy_force_channel(c):
    """পুরনো এক-চ্যানেল setting-টা প্রথম চালু চ্যানেলের সঙ্গে মিলিয়ে রাখা,
    যাতে আগের test/পুরনো জায়গা ভাঙে না।"""
    rows = force_channel_rows(c, active_only=True)
    if rows:
        set_setting(c, "force_channel", rows[0]["channel"])
        set_setting(c, "force_channel_link", rows[0]["link"])


# ---- Telegram message সাজানো: premium emoji + বড় card ----
# শুধু Telegram message-এ; panel/payment page-এ emoji নেই (SVG icon)।
# ID গুলো user-এর অন্য বটে আগেই ব্যবহৃত আসল premium emoji।
PREMIUM_EMOJI = {
    "⚡": "5456140674028019486", "💰": "5039789890133296083",
    "💎": "5427168083074628963", "👑": "5217822164362739968",
    "🎉": "5461151367559141950", "✅": "5039793437776282663",
    "❌": "5042112436648281096", "🔔": "5039599902254957590",
    "📌": "5039600026809009149", "🎁": "6242498410822244114",
    "📢": "5424818078833715060", "💸": "5233326571099534068",
    "🔥": "5424972470023104089", "⭐": "5438496463044752972",
    "✨": "5325547803936572038", "🛡": "5251203410396458957",
    "🔗": "5042101437237036298", "💵": "5409048419211682843",
    "🏠": "5416041192905265756", "⚙": "5341715473882955310",
    "📊": "5042290883949495533", "🆕": "5382357040008021292",
    "🔒": "5041837837914211014", "👉": "6149680070156886393",
    "🙂": "5461117441612462242", "⏳": "5042036407137207122",
    "⚠": "5039665997506675838", "🛒": "5039730920232322000",
}
DIVIDER = "━━━━━━━━━━━━━━━━━━━━"


def pe(emoji):
    """Premium emoji tag; ID না থাকলে সাধারণ emoji-ই যাবে।"""
    eid = PREMIUM_EMOJI.get(emoji)
    return f'<tg-emoji emoji-id="{eid}">{emoji}</tg-emoji>' if eid else emoji


def hesc(v):
    return (str(v).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def pe_wrap_plain(text):
    """Admin-এর লেখা plain text: escape করে পরিচিত emoji premium করা।"""
    out = hesc(text)
    for e in sorted(PREMIUM_EMOJI, key=len, reverse=True):
        out = out.replace(e, pe(e))
    return out


def _plain_of(html_text):
    t = re.sub(r'<tg-emoji[^>]*>(.*?)</tg-emoji>', r'\1', html_text)
    t = re.sub(r'<[^>]+>', '', t)
    return (t.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&amp;", "&"))


def tg_pretty(chat, html_text, kb=None):
    """সাজানো HTML message; Telegram premium emoji না নিলে plain আবার।"""
    payload = {"chat_id": chat, "text": html_text, "parse_mode": "HTML"}
    if kb:
        payload["reply_markup"] = kb
    r = tg_api("sendMessage", payload)
    if r and r.get("ok"):
        return r
    payload = {"chat_id": chat, "text": _plain_of(html_text)}
    if kb:
        payload["reply_markup"] = kb
    return tg_api("sendMessage", payload)


def live_card(emoji, title, rows):
    """Live channel/group-এর বড় সাজানো card।
    rows: [(emoji, label, value), ...] label খালি হলে শুধু value।"""
    lines = [f"{pe(emoji)} <b>{hesc(title)}</b>", DIVIDER]
    for e, label, value in rows:
        if label:
            lines.append(f"{pe(e)} <b>{hesc(label)}:</b> {hesc(value)}")
        else:
            lines.append(f"{pe(e)} {hesc(value)}")
    lines += [DIVIDER, f"{pe('⚡')} <b>QuickPay</b> · অটো পেমেন্ট সার্ভিস"]
    return "\n".join(lines)



LIVE_EVENTS = {"deposit": "live_on_deposit", "plan": "live_on_plan",
               "member": "live_on_member", "payment": "live_on_payment"}


def live_notify(c, text, event=""):
    """লাইভ/অর্ডার চ্যানেলে খবর: ডিপোজিট, প্ল্যান, নতুন মেম্বার, পেমেন্ট।
    এডমিন প্রতিটা খবর আলাদা ON/OFF করতে পারবে। ব্যর্থ হলে চুপ।"""
    try:
        if setting(c, "live_channel_on") != "1":
            return
        key = LIVE_EVENTS.get(event)
        if key and setting(c, key, "1") != "1":
            return
        ch = channel_norm(setting(c, "live_channel"))
        if not ch:
            return
    except Exception:
        return
    threading.Thread(target=tg_pretty, args=(ch, text),
                     daemon=True).start()


def force_join_status(c, tg_id, fresh=False):
    """Force join চালু থাকলে সব চালু চ্যানেলে আছে কিনা — প্রতিবারই
    Telegram-কে fresh জিজ্ঞেস করা হয়, কোনো cache নেই। যত খুশি চ্যানেল
    যোগ করা যায়; একটাতেও না থাকলে/leave নিলে আবার জয়েন করতে বলবে।
    Bot admin না হলে/API ভুল হলে ওই চ্যানেল আটকাবে না (fail-open),
    নাহলে সবাই লক হয়ে যাবে — admin panel-এর টেস্ট বাটনে যাচাই করা যায়।"""
    out = {"required": False, "channel": "", "link": "",
           "channels": [], "missing": [], "total": 0}
    rows = force_channel_rows(c, active_only=True)
    out["channels"] = rows
    out["total"] = len(rows)
    if rows:
        out.update(channel=rows[0]["channel"], link=rows[0]["link"])
    if setting(c, "force_join_on") != "1" or is_admin(tg_id) or not rows:
        return out
    if not BOT_TOKEN:
        return out
    missing = []
    for row in rows:
        r = tg_api("getChatMember", {"chat_id": row["channel"],
                                     "user_id": int(tg_id)})
        if not r or not r.get("ok"):
            continue
        res = r.get("result") or {}
        status = res.get("status", "")
        if status in ("left", "kicked") or (
                status == "restricted" and not res.get("is_member")):
            missing.append(row)
    out["missing"] = missing
    out["required"] = bool(missing)
    if missing:
        out.update(channel=missing[0]["channel"], link=missing[0]["link"])
    return out

# ---------------------------------------------------------------- money

def clean_number(v):
    """নম্বর পরিষ্কার করে: +8801... -> 01..., শুধু সংখ্যা রাখে।"""
    d = re.sub(r"\D", "", str(v or ""))
    if d.startswith("880") and len(d) > 11:
        d = d[2:]
    return d if 11 <= len(d) <= 12 and d.startswith("01") else ""


def parse_numbers(raw, u=None):
    """numbers_json থেকে {method: [নম্বর...]}; না থাকলে পুরনো একক নম্বর থেকে।"""
    out = {m: [] for m in METHODS}
    try:
        data = json.loads(raw or "{}")
        for m in METHODS:
            for v in data.get(m, [])[:10]:
                n = clean_number(v)
                if n and n not in out[m]:
                    out[m].append(n)
    except Exception:
        pass
    if u is not None:
        for m in METHODS:
            if not out[m] and m in u.keys() and clean_number(u[m]):
                out[m] = [clean_number(u[m])]
    return out

def member_fee(c, u):
    """(on, percent) মেম্বারের নিজের ফি। নিজে সেট না করলে ফ্রি —
    এডমিনের global ফি মেম্বারের পেজে যাবে না। এডমিন নিজে সেট না
    করলে তার নিজের পেজে admin panel-এর global ফি-ই default।"""
    if u is not None and "deposit_fee_set" in u.keys() \
            and int(u["deposit_fee_set"] or 0) == 1:
        return (int(u["deposit_fee_on"] or 0) == 1,
                min(max(money(u["deposit_fee_percent"]), 0), 100))
    if u is None or is_admin(u["tg_id"]):
        return (setting(c, "deposit_fee_on", "0") == "1",
                min(max(money(setting(c, "deposit_fee_percent", "1")), 0), 100))
    return False, 0.0


def deposit_fee(c, amount, u=None):
    """(fee, send_amount): মালিকের ফি ON থাকলে amount-এর উপর % যোগ
    করে পাঠাতে হবে; OFF/ফ্রি হলে send = amount। ১০০ + ১% = ১০১
    পাঠালে ব্যালেন্সে ১০০ যোগ হবে। u = যার পেজে টাকা যাচ্ছে।"""
    amount = money(amount)
    on, pct = member_fee(c, u)
    if not on:
        return 0.0, amount
    fee = money(amount * pct / 100)
    return fee, money(amount + fee)


def admin_user_row(c):
    for aid in ADMIN_IDS:
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (aid,)).fetchone()
        if row:
            return row
    return None


def row_send_amount(row):
    """Row-এর পাঠানোর পরিমাণ; পুরনো row-তে send_amount না থাকলে amount।"""
    try:
        v = money(row["send_amount"]) if "send_amount" in row.keys() else 0
    except Exception:
        v = 0
    return v if v > 0 else money(row["amount"])


def credit(c, tg_id, amount, typ, note, trx_id=""):
    """Caller-এর transaction-এর ভিতরে balance যোগ + history।"""
    c.execute("UPDATE users SET balance=ROUND(balance+?,2) WHERE tg_id=?", (money(amount), tg_id))
    c.execute("INSERT INTO transactions(tg_id,type,amount,note,trx_id,created) VALUES(?,?,?,?,?,?)",
              (tg_id, typ, money(amount), note, trx_id, now()))


def approve_deposit(c, dep):
    """Pending deposit একবারই approve হবে (double credit বন্ধ)। True হলে credit হয়েছে।"""
    cur = c.execute("UPDATE deposits SET status='approved' WHERE id=? AND status='pending'", (dep["id"],))
    if cur.rowcount != 1:
        return False
    credit(c, dep["tg_id"], dep["amount"], "deposit",
           f"{METHOD_BN.get(dep['method'], dep['method'])} ডিপোজিট", dep["trx_id"])
    return True


def sms_expires_at(row):
    """Row-এর expiry সময়; পুরনো row-তে expires_at না থাকলে created+৫ মিনিট।"""
    exp = int(row["expires_at"] or 0) if "expires_at" in row.keys() else 0
    return exp or int(row["created"] or 0) + SMS_EXPIRY_SECONDS


def sms_blocked_reason(c, trx_id, tg_id=""):
    """TrxID remove/expire হয়ে থাকলে কারণ ('removed'/'expired'), নাহলে ''।
    নিজের row বা মালিকের global row (tg_id ফাঁকা) — যেকোনো একটা
    remove হলেই ওই মেম্বারের জন্য আর verify হবে না।"""
    rows = c.execute(
        "SELECT * FROM sms_trx WHERE trx_id=? AND (tg_id='' OR tg_id=?)",
        (trx_id, str(tg_id))).fetchall()
    if any(int(r["removed"] or 0) for r in rows
           if "removed" in r.keys()):
        return "removed"
    live = [r for r in rows if not int(r["used"] or 0)]
    if live and all(sms_expires_at(r) <= now() for r in live):
        return "expired"
    return ""


def match_sms(c, trx_id, amount, tg_id=""):
    """SMS-এ আসা TrxID মিললে used করে True। এক TrxID একবারই কাজ করবে।
    মেম্বারের নিজের SMS secret দিয়ে আসা TrxID শুধু ওই মেম্বারেরই কাজে লাগবে;
    মালিকের global secret দিয়ে আসাটা (tg_id ফাঁকা) সবার জন্য।
    মেসেজ ধরার ৫ মিনিট পার হলে বা App থেকে remove করলে আর মিলবে না।"""
    if sms_blocked_reason(c, trx_id, tg_id):
        return False
    row = c.execute(
        "SELECT * FROM sms_trx WHERE trx_id=? AND used=0 "
        "AND COALESCE(removed,0)=0 "
        "AND (CASE WHEN COALESCE(expires_at,0)>0 THEN expires_at "
        "          ELSE COALESCE(created,0)+? END) > ? "
        "AND (tg_id='' OR tg_id=?) "
        "ORDER BY (tg_id='') ASC LIMIT 1",
        (trx_id, SMS_EXPIRY_SECONDS, now(), str(tg_id))).fetchone()
    if not row:
        return False
    if money(row["amount"]) != money(amount):
        return False
    # এই TrxID-র সব row used — একই TrxID দিয়ে দ্বিতীয়বার credit হবে না
    cur = c.execute("UPDATE sms_trx SET used=1 WHERE trx_id=? AND used=0", (trx_id,))
    return cur.rowcount >= 1


def sms_diagnose(c, trx_id, amount, tg_id=""):
    """Verify না হলে আসল কারণ বাংলায় — যাতে মালিক বুঝতে পারে SMS
    app চলছে কিনা, amount মিলেছে কিনা, নাকি অন্য account-এর SMS।"""
    rows = c.execute("SELECT * FROM sms_trx WHERE trx_id=?", (trx_id,)).fetchall()
    if not rows:
        return ("এখনো SMS server-এ আসেনি। টাকা পাঠানো হলে SMS App চালু "
                "আছে কিনা দেখুন (app-এ ON + সংযোগ পরীক্ষা), তারপর আবার "
                "যাচাই করুন। এই পেজ খোলা রাখলে SMS এলেই নিজে যাচাই হবে।")
    mine = [r for r in rows if not r["tg_id"] or str(r["tg_id"]) == str(tg_id)]
    if not mine:
        return ("এই TrxID-র SMS অন্য QuickPay account-এ জমা হয়েছে। SMS "
                "App-এ এই পেমেন্টের মালিকের নিজের SMS Secret Key বসানো "
                "আছে কিনা দেখুন।")
    if any(int(r["used"] or 0) for r in mine):
        return "এই TrxID আগেই ব্যবহার হয়ে গেছে, আবার verify হবে না।"
    live = [r for r in mine if not int(r["removed"] or 0)
            and sms_expires_at(r) > now()]
    if live and all(money(r["amount"]) != money(amount) for r in live):
        got = money(live[0]["amount"])
        return (f"SMS এসেছে কিন্তু টাকার পরিমাণ মেলেনি — SMS-এ ৳{got:.2f}, "
                f"পেমেন্টে লাগবে ৳{money(amount):.2f}। ঠিক পরিমাণ পাঠিয়ে "
                "নতুন TrxID দিয়ে যাচাই করুন।")
    return ("এখনো SMS মেলেনি। কয়েক সেকেন্ড পর আবার যাচাই করুন, "
            "TrxID ঠিক আছে কিনা দেখুন।")


def try_auto_approve(c, dep):
    if setting(c, "autopay_on", "1") != "1":
        return False
    if match_sms(c, dep["trx_id"], row_send_amount(dep), dep["tg_id"]):
        return approve_deposit(c, dep)
    return False


# ---------------------------------------------------------------- Binance Pay
def binance_rate_of(c, u=None):
    """1 USDT = কত টাকা। মেম্বারের নিজের rate থাকলে সেটা, নাহলে এডমিনের।"""
    rate = 0
    if u is not None and "binance_rate" in u.keys():
        rate = float(u["binance_rate"] or 0)
    if rate <= 0:
        rate = float(setting(c, "binance_rate", str(BINANCE_DEFAULT_RATE)) or 0)
    return rate if rate > 0 else float(BINANCE_DEFAULT_RATE)


def binance_usdt(amount_bdt, rate):
    return round(float(amount_bdt or 0) / rate + 1e-9, 2) if rate > 0 else 0


def _secret_cipher(data, nonce):
    """SECRET_KEY থেকে তৈরি key দিয়ে XOR stream (encrypt/decrypt একই)।"""
    key = hashlib.sha256(("binance-secret:" + (SECRET_KEY or "local")).encode()).digest()
    out, counter = bytearray(), 0
    while len(out) < len(data):
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(data, out))


def encrypt_secret(plain):
    if not plain:
        return ""
    nonce = secrets.token_bytes(12)
    cipher = _secret_cipher(plain.encode(), nonce)
    mac = hmac.new(hashlib.sha256(("binance-mac:" + (SECRET_KEY or "local")).encode()).digest(),
                   nonce + cipher, hashlib.sha256).digest()[:16]
    return "enc1:" + base64.b64encode(nonce + mac + cipher).decode()


def decrypt_secret(stored):
    try:
        if not stored or not stored.startswith("enc1:"):
            return ""
        raw = base64.b64decode(stored[5:])
        nonce, mac, cipher = raw[:12], raw[12:28], raw[28:]
        want = hmac.new(hashlib.sha256(("binance-mac:" + (SECRET_KEY or "local")).encode()).digest(),
                        nonce + cipher, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(mac, want):
            return ""
        return _secret_cipher(cipher, nonce).decode()
    except Exception:
        return ""


def binance_api_set(u):
    """মেম্বারের Binance API Key+Secret দুটোই বসানো আছে কিনা।
    Binance শুধু অটো যাচাই — manual approve নেই, তাই Key ছাড়া
    Binance অপশনই চালু হবে না।"""
    return bool(u is not None and "binance_api_key" in u.keys()
                and (u["binance_api_key"] or "").strip()
                and (u["binance_api_secret"] or "").strip())


def binance_auto_owner(c):
    """ডিপোজিটের Binance অটো যাচাইয়ের জন্য এডমিনের নিজের অ্যাকাউন্ট
    (প্রোফাইলে Pay ID + read-only API Key বসানো থাকতে হবে)।"""
    for aid in ADMIN_IDS:
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (aid,)).fetchone()
        if row and binance_api_set(row):
            return row
    return None


BINANCE_SETUP_MSG = ("Binance UID / Pay ID / BEP20 wallet address এখনো "
                     "বসানো হয়নি — প্রোফাইলের Binance সেটআপে UID, Pay ID, "
                     "BEP20/TRC20/ERC20 address বসিয়ে সেভ করুন।")


def binance_destinations(c, u=None):
    """Binance-এ টাকা পাঠানোর ঠিকানা: UID/Pay ID/BEP20/TRC20/ERC20 ইত্যাদি।
    u থাকলে মেম্বারের নিজের; না থাকলে এডমিন settings (+ এডমিন প্রোফাইল)।
    খালি ঘর বাদ। ঠিকানা না থাকলে কাস্টমার list-এ Binance দেখাবে না।"""
    vals = {}
    if u is not None:
        keys = u.keys()
        vals["uid"] = (u["binance_uid"] or "") if "binance_uid" in keys else ""
        vals["pay_id"] = (u["binance_pay_id"] or "") if "binance_pay_id" in keys else ""
        for k, _ in BINANCE_FIELDS:
            if k not in vals:
                col = "binance_" + k
                vals[k] = (u[col] or "") if col in keys else ""
        if is_admin(u["tg_id"]):
            for k, _ in BINANCE_FIELDS:
                if not str(vals.get(k) or "").strip():
                    sk = "binance_number" if k == "pay_id" else "binance_" + k
                    vals[k] = setting(c, sk)
    else:
        for k, _ in BINANCE_FIELDS:
            sk = "binance_number" if k == "pay_id" else "binance_" + k
            vals[k] = setting(c, sk)
        if not any(str(v or "").strip() for v in vals.values()):
            for aid in ADMIN_IDS:
                row = c.execute("SELECT * FROM users WHERE tg_id=?",
                                (aid,)).fetchone()
                if row:
                    return binance_destinations(c, row)
    return [{"key": k, "label": label, "value": str(vals.get(k) or "").strip()}
            for k, label in BINANCE_FIELDS if str(vals.get(k) or "").strip()]


def methods_off_of(u):
    """মেম্বার নিজে App/প্রোফাইল থেকে যেসব মাধ্যম OFF করেছেন।"""
    if u is None or "methods_off" not in u.keys():
        return set()
    try:
        return {m for m in json.loads(u["methods_off"] or "[]")
                if m in PAY_METHODS}
    except Exception:
        return set()


def clean_methods_off(raw):
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, (list, tuple, set)):
        return []
    return [m for m in PAY_METHODS if m in {str(x).lower() for x in raw}]


def member_method_number(c, u, m):
    """মেম্বারের নিজের নম্বরই শুধু — এডমিনের global নম্বর মেম্বারের
    পেজে যাবে না। মালিক নিজে এডমিন হলে তার global নম্বরই তার নিজের।"""
    nums = parse_numbers(u["numbers_json"], u) if u is not None \
        and "numbers_json" in u.keys() else {}
    number = (nums.get(m) or [""])[0]
    if not number and u is not None and is_admin(u["tg_id"]):
        number = setting(c, m + "_number")
    return number


def method_visible(c, m, configured, u=None):
    """কাস্টমার/মেম্বার list-এ মাধ্যম দেখাবে শুধু: চালু (global ON) +
    নম্বর/UID বসানো + মেম্বার নিজে OFF করেননি।"""
    return (setting(c, m + "_on", "1") == "1" and bool(configured)
            and m not in methods_off_of(u))


def binance_api_verify(u, order_id, expected_usdt, since_ts):
    """মেম্বারের read-only Binance API দিয়ে Pay লেনদেন মেলানো।
    True = মিলেছে, False = মেলেনি/যোগ্যতা নেই। কোনো error-এ False —
    manual approve নেই, ভুল করে credit হবে না, আবার চেষ্টা করা যাবে।"""
    api_key = (u["binance_api_key"] or "").strip() \
        if "binance_api_key" in u.keys() else ""
    api_secret = decrypt_secret(u["binance_api_secret"] or "") \
        if "binance_api_secret" in u.keys() else ""
    if not api_key or not api_secret or expected_usdt <= 0:
        return False
    try:
        params = {
            "startTime": str(max(0, (int(since_ts or 0) - 3600)) * 1000),
            "endTime": str(now() * 1000 + 60000),
            "limit": "100",
            "timestamp": str(now() * 1000),
            "recvWindow": "10000",
        }
        query = urllib.parse.urlencode(params)
        params["signature"] = hmac.new(api_secret.encode(), query.encode(),
                                       hashlib.sha256).hexdigest()
        url = "https://api.binance.com/sapi/v1/pay/transactions?" + \
            urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"X-MBX-APIKEY": api_key})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read().decode())
        rows = data.get("data") or []
        want = str(order_id).strip().upper()
        for row in rows:
            ids = {str(row.get(k, "")).strip().upper()
                   for k in ("orderId", "transactionId")}
            if want not in ids:
                continue
            if str(row.get("currency", "USDT")).upper() != "USDT":
                continue
            got = abs(float(row.get("amount") or 0))
            # কাস্টমার ঠিক USDT পাঠালে বা একটু বেশি পাঠালেই মিলবে
            if got + 0.01 >= expected_usdt:
                return True
        return False
    except Exception:
        return False


def binance_order_used(c, order_id, exclude_pid=""):
    """একই Binance Order ID দিয়ে দ্বিতীয়বার credit হবে না।"""
    row = c.execute(
        "SELECT 1 FROM payments WHERE method='binance' AND trx_id=? "
        "AND status='paid' AND id!=? LIMIT 1", (order_id, exclude_pid)).fetchone()
    if row:
        return True
    return bool(c.execute(
        "SELECT 1 FROM deposits WHERE method='binance' AND trx_id=? "
        "AND status='approved' LIMIT 1", (order_id,)).fetchone())


def settle_payment_paid(c, pay, trx_id, method):
    """Pending payment একবারই paid + মালিকের balance-এ credit।
    Caller-এর transaction-এর ভিতরে ডাকতে হবে। True হলে credit হয়েছে।"""
    cur = c.execute(
        "UPDATE payments SET status='paid', trx_id=?, paid_at=?, method=?, review=0 "
        "WHERE id=? AND status='pending'", (trx_id, now(), method, pay["id"]))
    if cur.rowcount != 1:
        return False
    credit(c, pay["tg_id"], pay["amount"], "collection", "পেমেন্ট কালেকশন", trx_id)
    count_txn(c, pay["tg_id"])
    return True


# ------------------------------------------------------------ callback
# মেম্বার API পেজে নিজের Callback/Webhook লিংক বসালে পেমেন্ট paid
# হলেই ওই লিংকে POST যাবে — মেম্বারের বট/panel তখন নিজে নিজে
# কাস্টমারকে সার্ভিস/ব্যালেন্স দিয়ে দিতে পারবে, verify ডাকার অপেক্ষা না।
CALLBACK_ERR = ("Callback লিংক ঠিক নেই — https:// দিয়ে শুরু হওয়া "
                "আপনার বট/panel-এর আসল লিংক বসান")


def valid_callback_url(v):
    """ঠিক থাকলে লিংক, খালি হলে '', ভুল হলে None।
    শুধু https (local test-এ ALLOW_DEMO থাকলে localhost http চলবে),
    ভিতরের/private ঠিকানায় server কখনো POST পাঠাবে না।"""
    url = str(v or "").strip()
    if not url:
        return ""
    if len(url) > 500 or any(ch.isspace() for ch in url):
        return None
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
        _ = p.port  # ভুল port হলে এখানেই error
    except Exception:
        return None
    if not host or p.username or p.password:
        return None
    local = host in ("localhost", "127.0.0.1", "::1")
    if p.scheme == "http" and ALLOW_DEMO and local:
        return url
    if p.scheme != "https" or local or host.endswith(".local"):
        return None
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            return None
    except ValueError:
        pass  # সাধারণ domain নাম
    return url


def _callback_host_public(url):
    """Domain-টা আসলেই বাইরের ঠিকানায় যায় কিনা (ভিতরের server-এ
    POST পাঠিয়ে দেওয়া আটকাতে)।"""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if ALLOW_DEMO and host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except Exception:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            if not ipaddress.ip_address(info[4][0]).is_global:
                return False
        except Exception:
            return False
    return True


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_callback_http(url, payload, brand_key):
    """Callback লিংকে POST। ফেরত: (সফল কিনা, HTTP status বা 0)।
    Header-এ Brand Key দিয়ে বানানো signature যাবে, যাতে মেম্বারের
    panel যাচাই করতে পারে খবরটা সত্যিই QuickPay থেকে এসেছে।"""
    if valid_callback_url(url) != url or not _callback_host_public(url):
        return False, 0
    body = json.dumps(payload, ensure_ascii=False,
                      separators=(",", ":")).encode()
    sig = hmac.new(str(brand_key or "").encode(), body,
                   hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "User-Agent": "QuickPay-Callback/1.0",
        "X-QuickPay-Event": str(payload.get("event", "")),
        "X-QuickPay-Signature": "sha256=" + sig})
    try:
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(req, timeout=8) as r:
            r.read(4096)
            return 200 <= r.status < 300, r.status
    except urllib.error.HTTPError as e:
        return False, e.code
    except Exception:
        return False, 0


def dispatch_payment_callback(payment_id):
    """Paid পেমেন্টের খবর মেম্বারের callback লিংকে একবারই পাঠায়।
    Fail হলে চিহ্ন তুলে দেয়, যাতে পরের verify-তে আবার চেষ্টা হয়।"""
    c = db()
    try:
        pay = c.execute("SELECT * FROM payments WHERE id=?",
                        (payment_id,)).fetchone()
        if not pay or pay["status"] != "paid":
            return False
        owner = c.execute("SELECT * FROM users WHERE tg_id=?",
                          (pay["tg_id"],)).fetchone()
        url = ((pay["callback_url"] if "callback_url" in pay.keys() else "")
               or (owner["callback_url"] if owner
                   and "callback_url" in owner.keys() else "") or "")
        url = valid_callback_url(url)
        if not url:
            return False
        c.execute("BEGIN IMMEDIATE")
        cur = c.execute(
            "UPDATE payments SET callback_sent=1 WHERE id=? "
            "AND status='paid' AND COALESCE(callback_sent,0)=0", (payment_id,))
        c.commit()
        if cur.rowcount != 1:
            return False  # আগেই পাঠানো হয়েছে
        try:
            meta = json.loads(pay["metadata"] or "")
        except Exception:
            meta = ""
        payload = {"event": "payment.paid", "status": "paid",
                   "payment_id": pay["id"], "amount": money(pay["amount"]),
                   "method": pay["method"] or "", "trx_id": pay["trx_id"] or "",
                   "metadata": meta, "created": pay["created"],
                   "paid_at": pay["paid_at"] or 0}
        ok, _status = send_callback_http(
            url, payload, owner["brand_key"] if owner else "")
        if not ok:
            c.execute("UPDATE payments SET callback_sent=0 WHERE id=?",
                      (payment_id,))
            c.commit()
        return ok
    except Exception:
        return False
    finally:
        c.close()


def queue_payment_callback(payment_id):
    """Paid হলেই পিছনে callback পাঠাও — কাস্টমারকে অপেক্ষা করাবে না।"""
    if payment_id:
        threading.Thread(target=dispatch_payment_callback,
                         args=(payment_id,), daemon=True).start()


_photo_cache = {}


def fetch_tg_photo(tg_id):
    """Bot API দিয়ে ইউজারের প্রোফাইল ছবি এনে data URL বানায়।
    ফাইল নামানোর লিংকে bot token থাকে, তাই লিংকটা কখনো client-এ
    পাঠানো হয় না — ছবির data-ই শুধু যায়।"""
    try:
        r = tg_api("getUserProfilePhotos", {"user_id": int(tg_id), "limit": 1})
        photos = (((r or {}).get("result") or {}).get("photos") or [])
        if not photos or not photos[0]:
            return ""
        sizes = sorted(photos[0], key=lambda x: x.get("width", 0))
        pick = sizes[-1]
        for sz in sizes:
            if sz.get("width", 0) >= 160:
                pick = sz
                break
        f = tg_api("getFile", {"file_id": pick["file_id"]})
        path = (((f or {}).get("result") or {}).get("file_path") or "")
        if not path:
            return ""
        url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{path}"
        with urllib.request.urlopen(url, timeout=15) as resp:
            raw = resp.read(600000)
        if not raw:
            return ""
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    except Exception:
        return ""

# ---------------------------------------------------------------- telegram
def tg_api(method, payload):
    if not BOT_TOKEN:
        return None
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


_app_send_cooldown = {}


def tg_send_document(chat_id, file_bytes=None, file_id="", filename="QuickPay-SMS-App.apk",
                     caption=""):
    """Bot chat-এ ফাইল পাঠায়। file_id থাকলে সেটা দিয়েই (instant),
    না থাকলে multipart upload করে নতুন file_id ফেরত দেয়।"""
    if not BOT_TOKEN:
        return None
    if file_id:
        r = tg_api("sendDocument", {"chat_id": chat_id, "document": file_id,
                                    "caption": caption,
                                    "parse_mode": "HTML"})
        return r
    boundary = "----autopay" + secrets.token_hex(8)
    parts = []
    for name, val in (("chat_id", str(chat_id)), ("caption", caption),
                      ("parse_mode", "HTML")):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{name}"\r\n\r\n{val}\r\n'.encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f'name="document"; filename="{filename}"\r\n'
                 "Content-Type: application/vnd.android.package-archive\r\n\r\n".encode())
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendDocument",
            data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


def send_app_to_chat(chat_id):
    """SMS App ফাইলটা bot chat-এ পাঠায় — Chrome/browser লাগবে না,
    chat থেকেই install করা যাবে। একবার upload হলে file_id cache থাকে।"""
    c = db()
    try:
        caption = (f"{pe('⚡')} <b>QuickPay SMS App</b> "
                   f"<code>v{APP_VERSION_NAME}</code>\n{DIVIDER}\n"
                   f"{pe('👉')} এই ফাইলে tap করে install করুন।\n"
                   f"{pe('🛡')} Install-এর সময় অনুমতি চাইলে Allow করুন।\n"
                   f"{pe('🔒')} তারপর App খুলে mini app-এর প্রোফাইল পেজ "
                   "থেকে Server URL + Secret Key বসিয়ে setup করুন।\n"
                   f"{DIVIDER}\n"
                   f"{pe('💰')} বিকাশ / নগদ / রকেট SMS এলেই অটো যাচাই হবে।")
        cached = setting(c, "app_file_id")
        cached_ver = setting(c, "app_file_version")
        if cached and cached_ver == str(APP_VERSION_CODE):
            r = tg_send_document(chat_id, file_id=cached, caption=caption)
            if r and r.get("ok"):
                return True
        p = os.path.join(BASE, "static", "autopay-sms.apk.b64")
        if not os.path.isfile(p):
            return False
        with open(p, "rb") as f:
            body = base64.b64decode(f.read())
        r = tg_send_document(chat_id, file_bytes=body, caption=caption)
        if r and r.get("ok"):
            try:
                fid = r["result"]["document"]["file_id"]
                set_setting(c, "app_file_id", fid)
                set_setting(c, "app_file_version", str(APP_VERSION_CODE))
                c.commit()
            except Exception:
                pass
            return True
        return False
    finally:
        c.close()


PANEL_EFFECTS = ("none", "glow", "shine", "sparkle", "snow", "float",
                 "gradient", "pulse")


def welcome_photo_src(c):
    """Welcome pic-এর ঠিকানা: এডমিনের দেওয়া https লিংক, অথবা upload করা
    ছবি server-এর /img/welcome থেকে। না থাকলে ''।"""
    if setting(c, "welcome_photo_on", "1") != "1":
        return ""
    url = setting(c, "welcome_photo_url").strip()
    if url.startswith("https://"):
        return url
    if setting(c, "welcome_photo_b64") and PUBLIC_URL:
        return f"{PUBLIC_URL}/img/welcome?v={setting(c, 'welcome_photo_ts', '0')}"
    return ""


def user_dashboard(c, u):
    """SMM panel-এর মতো dashboard তথ্য: ব্যালেন্স, প্ল্যান, আজকের সংগ্রহ,
    রেফার কতজন/কত আয়, লেনদেন limit।"""
    if not u:
        return {}
    day = now() - now() % 86400
    use = plan_usage(c, u)
    return {
        "balance": money(u["balance"]), "plan": use["name"],
        "plan_slug": use["slug"], "plan_expires": use["expires"],
        "today_collection": money(c.execute(
            "SELECT COALESCE(SUM(amount),0) s FROM payments WHERE tg_id=? "
            "AND status='paid' AND paid_at>=?", (u["tg_id"], day)).fetchone()["s"]),
        "refer_count": c.execute(
            "SELECT COUNT(*) n FROM users WHERE referred_by=?",
            (u["tg_id"],)).fetchone()["n"],
        "refer_earned": money(c.execute(
            "SELECT COALESCE(SUM(amount),0) s FROM transactions "
            "WHERE tg_id=? AND type='referral'", (u["tg_id"],)).fetchone()["s"]),
        "used": use["used"], "limit": use["limit"], "left": use["left"],
    }


def dashboard_kb():
    """প্রতিটা কাজের আলাদা button, আলাদা সারিতে সাজানো।"""
    if not PUBLIC_URL:
        return None
    def wa(text, emoji, view, style="primary"):
        return {"text": text, "style": style,
                "icon_custom_emoji_id": int(PREMIUM_EMOJI[emoji]),
                "web_app": {"url": PUBLIC_URL + "/?view=" + view}}
    return {"inline_keyboard": [
        [wa("অ্যাপ খুলুন", "⚡", "home", "success")],
        [wa("অটো ডিপোজিট", "💰", "api"), wa("ডিপোজিট", "💵", "deposit")],
        [wa("প্ল্যান কিনুন", "👑", "plan"), wa("API / Key", "🔗", "api")],
        [{"text": "SMS App নিন", "style": "primary",
          "icon_custom_emoji_id": int(PREMIUM_EMOJI["📢"]),
          "callback_data": "send_app"},
         {"text": "রেফার লিংক", "style": "primary",
          "icon_custom_emoji_id": int(PREMIUM_EMOJI["🎁"]),
          "callback_data": "my_refer"}],
        [{"text": "আমার Dashboard", "style": "success",
          "icon_custom_emoji_id": int(PREMIUM_EMOJI["📊"]),
          "callback_data": "my_dashboard"},
         wa("প্রোফাইল", "🙂", "settings")],
    ]}


def dashboard_text(c, u, welcome=""):
    site = setting(c, "site_name", "QuickPay")
    d = user_dashboard(c, u)
    plan_line = d["plan"] + (" · আজীবন" if not d["plan_expires"] else
        " · মেয়াদ " + time.strftime("%d/%m/%Y", time.localtime(d["plan_expires"])))
    limit_line = ("আনলিমিটেড" if not d["limit"] else
                  f"{d['used']}/{d['limit']}টা · বাকি {d['left']}টা")
    lines = [f"{pe('⚡')} <b>{hesc(site)}</b> · অটো পেমেন্ট সার্ভিস", DIVIDER]
    if welcome:
        lines.append(f"{pe('🎉')} <b>{hesc(welcome)}</b>")
    lines += [
        f"{pe('🙂')} <b>{hesc(user_label(u))}</b>",
        f"{pe('📌')} <b>ID:</b> <code>{hesc(u['tg_id'])}</code>",
        DIVIDER,
        f"{pe('📊')} <b>আপনার Dashboard</b>",
        f"{pe('💰')} <b>ব্যালেন্স:</b> <code>৳{d['balance']:.2f}</code>",
        f"{pe('👑')} <b>প্ল্যান:</b> {hesc(plan_line)}",
        f"{pe('💵')} <b>আজকের সংগ্রহ:</b> <code>৳{d['today_collection']:.2f}</code>",
        f"{pe('🎁')} <b>রেফার:</b> {d['refer_count']} জন · আয় <code>৳{d['refer_earned']:.2f}</code>",
        f"{pe('🔔')} <b>লেনদেন limit:</b> {hesc(limit_line)}",
        DIVIDER,
        f"{pe('📌')} <b>কিভাবে শুরু করবেন</b>",
        f"{pe('👉')} <b>১)</b> অ্যাপ খুলুন — অ্যাকাউন্ট নিজে তৈরি, ফ্রি প্ল্যান চালু",
        f"{pe('👉')} <b>২)</b> SMS App নামিয়ে install করুন",
        f"{pe('👉')} <b>৩)</b> প্রোফাইল থেকে Secret Key App-এ বসান",
        f"{pe('👉')} <b>৪)</b> App-এ নিজের নম্বর যোগ করুন",
        f"{pe('👉')} <b>৫)</b> অটো ডিপোজিট লিংক বানিয়ে কাস্টমারকে দিন",
        DIVIDER,
        f"{pe('💎')} বিকাশ / নগদ / রকেট / Binance — টাকা পাঠালেই অটো যাচাই!",
    ]
    return "\n".join(lines)


def send_join_gate(chat, c, st):
    """যেই যেই চ্যানেলে জয়েন নেই, প্রতিটার আলাদা button। /start, /app,
    /balance, callback — সব জায়গা থেকে একই মেসেজ যাবে।"""
    site = setting(c, "site_name", "QuickPay")
    missing = st.get("missing") or (
        [{"channel": st.get("channel", ""), "link": st.get("link", ""),
          "title": st.get("channel", "")}] if st.get("link") else [])
    rows = []
    for i, ch in enumerate(missing, 1):
        if ch.get("link"):
            rows.append([{"text": f"চ্যানেল {i} জয়েন করুন — {ch.get('title') or ch.get('channel')}",
                          "url": ch["link"], "style": "success",
                          "icon_custom_emoji_id": int(PREMIUM_EMOJI["📢"])}])
    rows.append([{"text": "সব জয়েন করেছি, আবার দেখুন",
                  "callback_data": "check_join", "style": "primary",
                  "icon_custom_emoji_id": int(PREMIUM_EMOJI["✅"])}])
    names = "\n".join(
        f"{pe('👉')} <b>{i}.</b> {hesc(ch.get('title') or ch.get('channel'))}"
        for i, ch in enumerate(missing, 1)) or f"{pe('👉')} আমাদের চ্যানেল"
    tg_pretty(chat,
              f"{pe('⚡')} <b>{hesc(site)}</b>\n{DIVIDER}\n"
              f"{pe('📢')} <b>আগে সব চ্যানেলে জয়েন করুন</b>\n"
              f"{names}\n{DIVIDER}\n"
              f"{pe('✅')} সবগুলোতে জয়েন করে নিচের বাটন চাপুন।\n"
              f"{pe('🔔')} কোনো চ্যানেল ছেড়ে দিলে আবার জয়েন করতে হবে।\n"
              f"{DIVIDER}\n"
              f"{pe('💎')} <b>QuickPay</b> · অটো পেমেন্ট সার্ভিস",
              {"inline_keyboard": rows})

def send_welcome(chat, c, text, kb=None):
    """বট চালু করলে welcome picসহ মেসেজ; pic না থাকলে/ব্যর্থ হলে
    আগের মতো শুধু লেখা যাবে।"""
    src = welcome_photo_src(c)
    if src:
        payload = {"chat_id": chat, "photo": src, "caption": text[:1024],
                   "parse_mode": "HTML"}
        if kb:
            payload["reply_markup"] = kb
        r = tg_api("sendPhoto", payload)
        if r and r.get("ok"):
            return True
        payload = {"chat_id": chat, "photo": src,
                   "caption": _plain_of(text)[:1024]}
        if kb:
            payload["reply_markup"] = kb
        r = tg_api("sendPhoto", payload)
        if r and r.get("ok"):
            return True
    tg_pretty(chat, text, kb)
    return False


def setup_bot():
    if BOT_TOKEN:
        me = tg_api("getMe", {})
        un = ((me or {}).get("result") or {}).get("username", "")
        if un:
            c = db()
            try:
                set_setting(c, "bot_username", un)
                c.commit()
            finally:
                c.close()
    if not (BOT_TOKEN and PUBLIC_URL):
        return
    tg_api("setWebhook", {"url": f"{PUBLIC_URL}/webhook/{WEBHOOK_SECRET}",
                          "allowed_updates": ["message", "callback_query"]})
    tg_api("setChatMenuButton", {"menu_button": {
        "type": "web_app", "text": "Open App",
        "web_app": {"url": PUBLIC_URL + "/"}}})


def handle_update(upd):
    cb = upd.get("callback_query") or {}
    if cb:
        chat = ((cb.get("message") or {}).get("chat") or {}).get("id")
        if cb.get("data") == "check_join" and chat:
            c = db()
            try:
                st = force_join_status(c, (cb.get("from") or {}).get("id"), fresh=True)
                site = setting(c, "site_name", "QuickPay")
            finally:
                c.close()
            if st["required"]:
                tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id"),
                       "text": "এখনো জয়েন হয়নি, আগে চ্যানেলে জয়েন করুন", "show_alert": True})
            else:
                tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id"),
                       "text": "জয়েন হয়েছে!"})
                c = db()
                try:
                    u = get_or_create_user(c, cb.get("from") or {})
                    send_welcome(chat, c,
                                 dashboard_text(c, u, "ধন্যবাদ! সব চ্যানেলে জয়েন সম্পন্ন হয়েছে"),
                                 dashboard_kb())
                finally:
                    c.close()
            return
        if chat and cb.get("data") in ("my_refer", "send_app", "my_dashboard"):
            c = db()
            try:
                st = force_join_status(c, (cb.get("from") or {}).get("id"), fresh=True)
                if st["required"]:
                    tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id"),
                           "text": "আগে চ্যানেলে জয়েন করুন", "show_alert": True})
                    send_join_gate(chat, c, st)
                    return
            finally:
                c.close()
        if cb.get("data") == "my_dashboard" and chat:
            c = db()
            try:
                u = get_or_create_user(c, cb.get("from") or {})
                tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id")})
                send_welcome(chat, c, dashboard_text(c, u), dashboard_kb())
            finally:
                c.close()
            return
        if cb.get("data") == "my_refer" and chat:
            c = db()
            try:
                u = get_or_create_user(c, cb.get("from") or {})
                un = setting(c, "bot_username")
                pct = setting(c, "referral_percent", "10")
                fixed = money(setting(c, "referral_fixed_amount", "0"))
                lifetime = setting(c, "referral_lifetime_on", "1") == "1"
                ref_days = int(money(setting(c, "referral_days", "0")))
                d = user_dashboard(c, u) if u else {}
                link = f"https://t.me/{un}?start=ref_{u['ref_code']}" if un and u else ""
            finally:
                c.close()
            tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id")})
            tg_pretty(chat,
                      f"{pe('🎁')} <b>আপনার রেফার লিংক</b>\n{DIVIDER}\n"
                      + (f"{pe('🔗')} <code>{hesc(link)}</code>" if link
                         else f"{pe('⚠')} লিংক তৈরি হয়নি, অ্যাপের হোমে দেখুন")
                      + f"\n{DIVIDER}\n{pe('🎁')} <b>রেফার বোনাস</b>\n"
                        + (f"{pe('💵')} নতুন মেম্বার এলেই <b>৳{fixed:.2f}</b>\n" if fixed else "")
                        + f"{pe('💰')} বন্ধু প্ল্যান কিনলে <b>{hesc(pct)}%</b> commission\n"
                        + f"{pe('🔔')} Commission: <b>{'আজীবন (lifetime)' if lifetime and not ref_days else (str(ref_days) + ' দিন পর্যন্ত' if lifetime else 'শুধু প্রথম প্ল্যান কেনায়')}</b>\n"
                        + f"{pe('📊')} আপনার রেফার: <b>{d.get('refer_count', 0)} জন</b> · আয় <code>৳{d.get('refer_earned', 0):.2f}</code>")
            return
        if cb.get("data") == "send_app" and chat:
            tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id"),
                                           "text": "App পাঠানো হচ্ছে…"})
            if not send_app_to_chat(chat):
                tg_pretty(chat, f"{pe('❌')} <b>App পাঠানো যায়নি</b>\n"
                                f"{pe('⏳')} কিছুক্ষণ পর আবার চেষ্টা করুন।")
        return
    msg = upd.get("message") or {}
    chat = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    frm = msg.get("from") or {}
    if not chat or not text.startswith("/"):
        return
    cmd = text.split()[0].split("@")[0].lower()
    c = db()
    try:
        site = setting(c, "site_name", "QuickPay")
        welcome = setting(c, "welcome_text", "স্বাগতম!")
        if cmd == "/start":
            payload = text.split(maxsplit=1)[1] if len(text.split()) > 1 else ""
            u = get_or_create_user(c, frm, payload)
            st = force_join_status(c, frm.get("id"), fresh=True)
            if st["required"]:
                send_join_gate(chat, c, st)
                return
            if u:
                send_welcome(chat, c, dashboard_text(c, u, welcome),
                             dashboard_kb())
            else:
                tg_pretty(chat, f"{pe('🔒')} <b>নতুন রেজিস্ট্রেশন এখন বন্ধ আছে।</b>")
        elif cmd == "/admin":
            if is_admin(frm.get("id")):
                kb = {"inline_keyboard": [[
                    {"text": "এডমিন প্যানেল খুলুন", "style": "success",
                     "icon_custom_emoji_id": int(PREMIUM_EMOJI["👑"]),
                     "web_app": {"url": PUBLIC_URL + "/admin"}}]]} if PUBLIC_URL else None
                tg_pretty(chat,
                          f"{pe('👑')} <b>QuickPay এডমিন প্যানেল</b>\n"
                          f"{DIVIDER}\n"
                          f"{pe('⚙')} সব কন্ট্রোল এক জায়গায় — ইউজার, "
                          "প্ল্যান, ডিপোজিট, পেমেন্ট, সেটিংস।\n"
                          f"{pe('📊')} লাইভ চ্যানেল, Welcome Pic, Effect — "
                          "সব এখান থেকে বদলানো যাবে।", kb)
            else:
                tg_pretty(chat, f"{pe('🔒')} <b>এই কমান্ড শুধু এডমিনের জন্য।</b>")
        elif cmd in ("/app", "/balance") and \
                (st := force_join_status(c, frm.get("id"), fresh=True))["required"]:
            send_join_gate(chat, c, st)
        elif cmd == "/app":
            if not send_app_to_chat(chat):
                tg_pretty(chat, f"{pe('❌')} <b>App পাঠানো যায়নি</b>\n"
                                f"{pe('⏳')} কিছুক্ষণ পর আবার চেষ্টা করুন।")
        elif cmd == "/balance":
            u = get_or_create_user(c, frm)
            if u:
                send_welcome(chat, c, dashboard_text(c, u), dashboard_kb())
    finally:
        c.close()



# ---------------------------------------------------------------- security
# SMM panel-এর মতো page gate: member/admin আসল HTML শুধু Telegram
# initData যাচাই হলেই যাবে। Browser/fetch/curl-এ শুধু ছোট loader page
# যাবে — তাতে panel-এর design/code কিছুই নেই। Server code, BOT_TOKEN,
# SECRET_KEY, Brand Key, database কখনো HTML-এ যায় না; ওগুলো সবসময়
# server-এই থাকে। সৎ কথা: design HTML-টা Telegram webview-তে যেতেই
# হয় (না গেলে page দেখাই যাবে না), কিন্তু link খুলে বা view-source
# করে কেউ সেটা পাবে না, আর server code/key/data বের করা যাবে না।
PAGE_COOKIE_TTL = 12 * 3600
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://telegram.org; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com data:; "
       "img-src 'self' data: https:; connect-src 'self'; media-src 'self' data:; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; "
       "frame-ancestors https://web.telegram.org https://*.telegram.org")

# Member/admin/payment page-এ right-click, Ctrl+U, F12, Ctrl+Shift+I
# বন্ধ — সাধারণভাবে source দেখা আটকাবে।
SHIELD_JS = ("<script>(function(){"
             "document.addEventListener('contextmenu',function(e){e.preventDefault()});"
             "document.addEventListener('keydown',function(e){var k=(e.key||'').toLowerCase();"
             "if(e.key==='F12'||((e.ctrlKey||e.metaKey)&&(k==='u'||k==='s'))||"
             "((e.ctrlKey||e.metaKey)&&e.shiftKey&&(k==='i'||k==='j'||k==='c')))"
             "{e.preventDefault();e.stopPropagation()}});})();</script>")


def _page_sign(payload):
    key = (SECRET_KEY or BOT_TOKEN or "autopay-dev").encode()
    return hmac.new(key, ("page:" + payload).encode(), hashlib.sha256).hexdigest()


def make_page_cookie(page, tg_id):
    exp = now() + PAGE_COOKIE_TTL
    payload = f"{page}.{tg_id}.{exp}"
    return payload + "." + _page_sign(payload)


def check_page_cookie(page, cookie_header):
    """Signed cookie ঠিক + মেয়াদ আছে কিনা। Admin page-এ admin-ই লাগবে।"""
    try:
        cookies = {}
        for part in (cookie_header or "").split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                cookies[k] = v
        val = cookies.get("ap_page_" + page, "")
        bits = val.rsplit(".", 1)
        if len(bits) != 2:
            return False
        payload, sig = bits
        if not hmac.compare_digest(sig, _page_sign(payload)):
            return False
        p, tg_id, exp = payload.split(".")
        if p != page or int(exp) < now():
            return False
        if page == "admin" and not is_admin(tg_id):
            return False
        return True
    except Exception:
        return False


def strip_html_comments(html):
    return re.sub(r"<!--.*?-->", "", html, flags=re.S)


def loader_html(page):
    """Browser/fetch-এ যাওয়া ছোট loader — panel-এর কোনো code এতে নেই।
    Telegram-এর ভিতরে খুললে initData যাচাই করে আসল page আসবে।"""
    title = "এডমিন প্যানেল — QuickPay" if page == "admin" else "QuickPay"
    return ("""<!DOCTYPE html><html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>body{margin:0;font-family:sans-serif;background:#eef3ff;color:#123;
display:flex;min-height:100vh;align-items:center;justify-content:center}
.card{background:#fff;border-radius:18px;padding:28px 22px;text-align:center;
max-width:320px;margin:16px;box-shadow:0 8px 30px rgba(0,0,0,.08)}
.logo{width:72px;height:72px;border-radius:18px;margin:0 auto 12px;overflow:hidden;box-shadow:0 8px 20px rgba(10,36,114,.35);
background:linear-gradient(135deg,#155eef,#1d7fe0);color:#fff;font-size:30px;
line-height:58px;font-weight:800}
.spin{width:34px;height:34px;border:4px solid #d3e0fa;border-top-color:#155eef;
border-radius:50%;margin:14px auto;animation:s 1s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}
a.btn{display:block;background:#155eef;color:#fff;text-decoration:none;
padding:13px;border-radius:12px;font-weight:700;margin-top:14px}
p{color:#567;font-size:14px;line-height:1.6}</style></head><body>
<div class="card"><div class="logo"><img src="/logo.jpg" alt="QuickPay logo" style="width:100%;height:100%;object-fit:cover;display:block"></div><b>__TITLE__</b>
<div id="wait"><div class="spin"></div><p>একটু অপেক্ষা করুন…</p></div>
<div id="no" style="display:none"><p>এই page শুধু Telegram বটের ভিতর থেকে
খুলবে। বটে গিয়ে মেনু বাটন চাপুন।</p>
<a class="btn" href="/download/app.apk">SMS App ডাউনলোড</a></div></div>
<script>(function(){
var page="__PAGE__";
function fail(){document.getElementById('wait').style.display='none';
document.getElementById('no').style.display='block'}
var tg=window.Telegram&&window.Telegram.WebApp;
var init=tg?tg.initData:"";
if(tg){try{tg.ready();tg.expand()}catch(e){}}
if(!init){fail();return}
var tries=0;try{tries=+sessionStorage.getItem('ap_gate_'+page)||0}catch(e){}
fetch('/api/page/verify',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({page:page,initData:init,inject:tries>=1})})
.then(function(r){return r.json()}).then(function(d){
if(!d.ok){fail();return}
if(d.html){document.open();document.write(d.html);document.close();return}
try{sessionStorage.setItem('ap_gate_'+page,tries+1)}catch(e){}
location.reload();
}).catch(fail);
})();</script></body></html>""").replace("__PAGE__", page).replace("__TITLE__", title)


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy",
                         "camera=(), microphone=(), geolocation=(), display-capture=(self)")
        self.send_header("Strict-Transport-Security",
                         "max-age=31536000; includeSubDomains")

    def send_json(self, obj, code=200, extra_headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode())
        except Exception:
            return dict(urllib.parse.parse_qsl(raw.decode(errors="ignore")))

    def auth_user(self, c, body):
        """initData থেকে user; demo শুধু ALLOW_DEMO=1 হলে।"""
        init = self.headers.get("X-Init-Data") or body.get("initData", "")
        tg = verify_init_data(init)
        if tg is None and ALLOW_DEMO:
            demo = self.headers.get("X-Demo-User") or body.get("demo_user", "")
            if demo:
                tg = {"id": demo, "first_name": "Demo", "username": "demo"}
        if not tg:
            return None
        u = get_or_create_user(c, tg)
        if u is None or u["banned"]:
            return None
        return u

    # ------------------------------------------------------------ GET
    def do_HEAD(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/download/app.apk", "/download/sms-app.apk"):
            return self.download_apk(head_only=True)
        if path == "/logo.jpg":
            return self.serve_logo(head_only=True)
        if path in self.BRAND_IMAGES:
            return self.serve_brand_image(path, head_only=True)
        if path in ("/", "/index.html"):
            return self.serve_page("member", head_only=True)
        if path == "/admin":
            return self.serve_page("admin", head_only=True)
        if self.pay_page_id(path):
            return self.serve_file("static/pay.html", "text/html; charset=utf-8",
                                   head_only=True)
        return self.send_json({"ok": False, "error": "পাওয়া যায়নি"}, 404)

    @staticmethod
    def pay_page_id(path):
        """'/pay/<id>' হলে id, না হলে ''।"""
        parts = [p for p in path.split("/") if p]
        if len(parts) == 2 and parts[0] == "pay" and \
                all(ch.isalnum() or ch in "_-" for ch in parts[1]):
            return parts[1]
        return ""

    def app_version_info(self, c):
        """SMS App-এর সর্বশেষ version — App খুললেই এটা check করে popup দেখায়।"""
        url = setting(c, "sms_app_url").strip()
        if not url:
            url = (PUBLIC_URL + "/download/app.apk") if PUBLIC_URL else "/download/app.apk"
        return {"ok": True,
                "version_code": APP_VERSION_CODE,
                "version_name": APP_VERSION_NAME,
                "min_version_code": APP_MIN_VERSION_CODE,
                "download_url": url,
                "message": APP_UPDATE_MESSAGE}

    def api_app_version(self):
        c = db()
        try:
            self.send_json(self.app_version_info(c))
        finally:
            c.close()

    def download_apk(self, head_only=False):
        """SMS App APK download: admin আলাদা লিংক বসালে সেটায় যাবে, না হলে
        server নিজেই APK দেবে (static/autopay-sms.apk.b64)। Member mini
        app-এর API পেজ থেকে এক tap-এই নামাতে পারবে।"""
        c = db()
        try:
            url = setting(c, "sms_app_url").strip()
        finally:
            c.close()
        if url:
            self.send_response(302)
            self.send_header("Location", url)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        p = os.path.join(BASE, "static", "autopay-sms.apk.b64")
        if not os.path.isfile(p):
            return self.send_json({"ok": False, "error": "APK এখনো বসানো হয়নি"}, 404)
        with open(p, "rb") as f:
            body = base64.b64decode(f.read())
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.android.package-archive")
        self.send_header("Content-Disposition",
                         'attachment; filename="quickpay-sms.apk"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/download/app.apk", "/download/sms-app.apk"):
            return self.download_apk()
        if path == "/logo.jpg":
            return self.serve_logo()
        if path == "/img/welcome":
            return self.serve_welcome_photo()
        if path in self.BRAND_IMAGES:
            return self.serve_brand_image(path)
        # Code/data ফাইল link দিয়ে কখনো যাবে না
        if path.startswith("/static/") or path.endswith(
                (".py", ".db", ".sqlite", ".env", ".b64", ".key", ".pem")):
            return self.send_json({"ok": False, "error": "পাওয়া যায়নি"}, 403)
        if path in ("/", "/index.html"):
            return self.serve_page("member")
        if path == "/admin":
            return self.serve_page("admin")
        if path == "/api/app/version":
            return self.api_app_version()
        if path == "/health":
            return self.send_json({"ok": True, "bot": bool(BOT_TOKEN),
                                   "admins": len(ADMIN_IDS),
                                   "db_on_volume": db_on_volume(),
                                   "volume_mount": VOLUME_MOUNT,
                                   "db_path": DB_PATH})
        if path == "/api/payment/verify":
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            return self.payment_verify(q)
        if path.startswith("/api/pay/"):
            return self.pay_info(path.rsplit("/", 1)[-1])
        if self.pay_page_id(path):
            return self.serve_file("static/pay.html", "text/html; charset=utf-8")
        return self.send_json({"ok": False, "error": "পাওয়া যায়নি"}, 404)

    def page_html(self, page):
        rel = "static/admin.html" if page == "admin" else "static/index.html"
        with open(os.path.join(BASE, rel), encoding="utf-8") as f:
            html = strip_html_comments(f.read())
        return html.replace("</body>", SHIELD_JS + "</body>", 1)

    def serve_page(self, page, head_only=False):
        """আসল member/admin HTML শুধু যাচাই করা cookie থাকলেই যাবে;
        না হলে ছোট loader (panel-এর code তাতে নেই)।"""
        if ALLOW_DEMO or check_page_cookie(page, self.headers.get("Cookie")):
            body = self.page_html(page).encode()
        else:
            body = loader_html(page).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def api_page_verify(self, body):
        """Loader থেকে initData যাচাই; ঠিক হলে signed cookie, admin
        page-এ শুধু admin। Cookie না টিকলে loader inject চাইবে।"""
        page = str(body.get("page", "member"))
        if page not in ("member", "admin"):
            return self.send_json({"ok": False, "error": "পাওয়া যায়নি"}, 404)
        tg = verify_init_data(body.get("initData", ""))
        if not tg or not tg.get("id"):
            return self.send_json(
                {"ok": False, "error": "বটের ভিতর থেকে খুলুন"}, 403)
        if page == "admin" and not is_admin(tg["id"]):
            return self.send_json({"ok": False, "error": "এডমিন নয়"}, 403)
        if body.get("inject"):
            return self.send_json({"ok": True, "html": self.page_html(page)})
        secure = ("; Secure" if PUBLIC_URL.startswith("https://") or
                  self.headers.get("X-Forwarded-Proto") == "https" else "")
        cookie = (f"ap_page_{page}={make_page_cookie(page, tg['id'])}; "
                  f"Path=/; Max-Age={PAGE_COOKIE_TTL}; HttpOnly; "
                  f"SameSite=Lax{secure}")
        self.send_json({"ok": True}, extra_headers=[("Set-Cookie", cookie)])

    # User-এর দেওয়া real বিকাশ/নগদ/রকেট pic (static/*-logo.b64 থেকে)
    BRAND_IMAGES = {
        "/img/bkash.png": ("bkash-logo.b64", "image/png"),
        "/img/nagad.jpg": ("nagad-logo.b64", "image/jpeg"),
        "/img/rocket.jpg": ("rocket-logo.b64", "image/jpeg"),
    }

    def serve_brand_image(self, path, head_only=False):
        fname, ctype = self.BRAND_IMAGES[path]
        p = os.path.join(BASE, "static", fname)
        if not os.path.isfile(p):
            return self.send_json({"ok": False, "error": "ফাইল নেই"}, 404)
        with open(p, "rb") as f:
            body = base64.b64decode(f.read())
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def serve_welcome_photo(self, head_only=False):
        """এডমিনের upload করা welcome pic (Telegram এখান থেকে নেয়)।"""
        c = db()
        try:
            b64 = setting(c, "welcome_photo_b64")
            ctype = setting(c, "welcome_photo_type", "image/jpeg")
        finally:
            c.close()
        if not b64:
            return self.send_json({"ok": False, "error": "ছবি নেই"}, 404)
        try:
            body = base64.b64decode(b64)
        except Exception:
            return self.send_json({"ok": False, "error": "ছবি নেই"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=300")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def serve_logo(self, head_only=False):
        """QuickPay logo pic (static/quickpay-logo.b64 থেকে)।"""
        p = os.path.join(BASE, "static", "quickpay-logo.b64")
        if not os.path.isfile(p):
            return self.send_json({"ok": False, "error": "ফাইল নেই"}, 404)
        with open(p, "rb") as f:
            body = base64.b64decode(f.read())
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def serve_file(self, rel, ctype, head_only=False):
        p = os.path.join(BASE, rel)
        if not os.path.isfile(p):
            return self.send_json({"ok": False, "error": "ফাইল নেই"}, 404)
        with open(p, "rb") as f:
            body = f.read()
        if ctype.startswith("text/html"):
            html = strip_html_comments(body.decode("utf-8", "ignore"))
            body = html.replace("</body>", SHIELD_JS + "</body>", 1).encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self.read_body()
        if path.startswith("/webhook/"):
            if not hmac.compare_digest(path.rsplit("/", 1)[-1], WEBHOOK_SECRET):
                return self.send_json({"ok": False}, 403)
            threading.Thread(target=handle_update, args=(body,), daemon=True).start()
            return self.send_json({"ok": True})
        routes = {
            "/api/page/verify": self.api_page_verify,
            "/api/me": self.api_me,
            "/api/join-check": self.api_join_check,
            "/api/my-photo": self.api_my_photo,
            "/api/deposit/create": self.api_deposit,
            "/api/plan/buy": self.api_plan_buy,
            "/api/settings/save": self.api_settings_save,
            "/api/callback/test": self.api_callback_test,
            "/api/brand/regenerate": self.api_brand_regen,
            "/api/app/send": self.api_app_send,
            "/api/payment/create": self.payment_create,
            "/api/payment/create-link": self.payment_create_link,
            "/api/payment/key-check": self.payment_key_check,
            "/api/brand/check": self.payment_key_check,
            "/api/payment/verify": lambda b: self.payment_verify(b),
            "/api/payment/check-link": self.payment_check_link,
            "/api/payment/decide": self.payment_decide,
            "/api/sms": self.api_sms,
            "/api/sms/remove": self.api_sms_remove,
            "/api/sms/ping": self.api_sms_ping,
            "/api/sms/status": self.api_sms_status,
            "/api/sms/numbers": self.api_sms_numbers,
            "/api/admin/dashboard": self.admin_dashboard,
            "/api/admin/users": self.admin_users,
            "/api/admin/user/balance": self.admin_user_balance,
            "/api/admin/user/ban": self.admin_user_ban,
            "/api/admin/user/delete": self.admin_user_delete,
            "/api/admin/user/detail": self.admin_user_detail,
            "/api/admin/user/update": self.admin_user_update,
            "/api/admin/user/plan": self.admin_user_plan,
            "/api/admin/user/brand_regen": self.admin_user_brand_regen,
            "/api/admin/plans": self.admin_plans,
            "/api/admin/plan/save": self.admin_plan_save,
            "/api/admin/plan/delete": self.admin_plan_delete,
            "/api/admin/deposits": self.admin_deposits,
            "/api/admin/deposit/decide": self.admin_deposit_decide,
            "/api/admin/deposit/delete": self.admin_deposit_delete,
            "/api/admin/payments": self.admin_payments,
            "/api/admin/payment/decide": self.admin_payment_decide,
            "/api/admin/payment/delete": self.admin_payment_delete,
            "/api/admin/transactions": self.admin_transactions,
            "/api/admin/transaction/delete": self.admin_transaction_delete,
            "/api/admin/settings/save": self.admin_settings_save,
            "/api/admin/welcome-photo": self.admin_welcome_photo,
            "/api/admin/live-test": self.admin_live_test,
            "/api/admin/force-join-test": self.admin_force_join_test,
            "/api/admin/force-channel/save": self.admin_force_channel_save,
            "/api/admin/force-channel/delete": self.admin_force_channel_delete,
            "/api/admin/force-channel/toggle": self.admin_force_channel_toggle,
            "/api/admin/brand-key": self.admin_brand_key,
            "/api/admin/broadcast": self.admin_broadcast,
            "/api/admin/db/backup": self.admin_db_backup,
            "/api/admin/db/restore": self.admin_db_restore,
        }
        fn = routes.get(path)
        if not fn and path.startswith("/api/pay/") and path.endswith("/verify"):
            pid = path[len("/api/pay/"):-len("/verify")]
            fn = lambda b, pid=pid: self.pay_verify_public(pid, b)
        if not fn:
            return self.send_json({"ok": False, "error": "পাওয়া যায়নি"}, 404)
        try:
            with _lock:
                fn(body)
        except Exception as e:
            self.send_json({"ok": False, "error": f"সার্ভার সমস্যা: {e}"}, 500)

    # ------------------------------------------------------------ member
    def public_settings(self, c):
        keys = ["site_name", "min_deposit", "autopay_on", "maintenance",
                "deposit_fee_on", "deposit_fee_percent"] + \
               [m + "_number" for m in METHODS] + [m + "_on" for m in METHODS] + [
                "binance_on", "binance_number", "binance_rate",
                "binance_uid", "binance_bep20", "binance_trc20",
                "binance_erc20", "binance_polygon", "binance_arbitrum",
                "binance_solana",
                "plan_pro_month", "plan_pro_year", "plan_premium_month", "plan_premium_year",
                "sms_app_url", "referral_on", "referral_percent", "bot_username",
                "referral_fixed_amount", "referral_lifetime_on", "referral_days",
                "manual_deposit_on", "effect_on", "panel_effect"]
        out = {k: setting(c, k) for k in keys}
        # QuickPay ব্যালেন্স ডিপোজিটে এডমিনের নিজের ফি দেখাবে
        _aon, _apct = member_fee(c, admin_user_row(c))
        out["deposit_fee_on"] = "1" if _aon else "0"
        out["deposit_fee_percent"] = str(_apct)
        # ডিপোজিট list-এ Binance শুধু ON + ঠিকানা বসানো থাকলে দেখাবে;
        # সেটআপ screen-এ সবসময় থাকবে যাতে বসানো/ON-OFF করা যায়
        out["binance_auto_on"] = out["binance_on"]
        out["binance_api_on"] = "1" if binance_auto_owner(c) else "0"
        out["binance_destinations"] = binance_destinations(c)
        if not out["sms_app_url"].strip():
            # admin আলাদা লিংক না বসালে server-এর নিজের download route
            out["sms_app_url"] = "/download/app.apk"
        return out

    def api_my_photo(self, body):
        """নিজের Telegram প্রোফাইল ছবি। initData-তে photo_url থাকলে সেটাই,
        না থাকলে বট দিয়ে ছবি এনে server নিজে পাঠায় (token কখনো বাইরে যায় না)।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            ph = (u["photo_url"] if "photo_url" in u.keys() else "") or ""
            if ph.startswith("https://"):
                return self.send_json({"ok": True, "photo": ph})
            tg_id = str(u["tg_id"])
            hit = _photo_cache.get(tg_id)
            if hit and hit[0] > now():
                return self.send_json({"ok": True, "photo": hit[1]})
            data = fetch_tg_photo(tg_id)
            if data:
                _photo_cache[tg_id] = (now() + 3600, data)
            self.send_json({"ok": True, "photo": data or ""})
        finally:
            c.close()

    def api_me(self, body):
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            txns = [dict(r) for r in c.execute(
                "SELECT * FROM transactions WHERE tg_id=? ORDER BY id DESC LIMIT 30", (u["tg_id"],))]
            deps = [dict(r) for r in c.execute(
                "SELECT * FROM deposits WHERE tg_id=? ORDER BY id DESC LIMIT 20", (u["tg_id"],))]
            today = c.execute(
                "SELECT COALESCE(SUM(amount),0) s FROM payments WHERE tg_id=? AND status='paid' "
                "AND paid_at>=?", (u["tg_id"], now() - now() % 86400)).fetchone()["s"]
            app = self.app_version_info(c)
            use = plan_usage(c, u)
            un = setting(c, "bot_username")
            refer = {"code": u["ref_code"],
                     "link": f"https://t.me/{un}?start=ref_{u['ref_code']}" if un else "",
                     "count": c.execute("SELECT COUNT(*) n FROM users WHERE referred_by=?",
                                        (u["tg_id"],)).fetchone()["n"],
                     "earned": money(c.execute(
                         "SELECT COALESCE(SUM(amount),0) s FROM transactions "
                         "WHERE tg_id=? AND type='referral'", (u["tg_id"],)).fetchone()["s"]),
                     "percent": setting(c, "referral_percent", "10"),
                     "fixed_amount": money(setting(c, "referral_fixed_amount", "0")),
                     "lifetime_on": setting(c, "referral_lifetime_on", "1") == "1",
                     "days": int(money(setting(c, "referral_days", "0"))),
                     "on": setting(c, "referral_on", "1") == "1"}
            self.send_json({"ok": True, "settings": self.public_settings(c),
                            "usage": use, "refer": refer,
                            "dashboard": user_dashboard(c, u),
                            "force_join": force_join_status(c, u["tg_id"], fresh=True),
                            "plans": get_plans(c, active_only=True),
                            "app": {"version_code": app["version_code"],
                                    "version_name": app["version_name"],
                                    "download_url": app["download_url"]},
                            "user": {"tg_id": u["tg_id"], "name": u["name"],
                                     "username": u["username"],
                                     "photo_url": (u["photo_url"] if "photo_url" in u.keys() else "") or "",
                                     "balance": money(u["balance"]),
                                     "plan": plan_active(u), "plan_expires": u["plan_expires"],
                                     "brand_key": u["brand_key"], "brand_name": u["brand_name"],
                                     "callback_url": (u["callback_url"]
                                                      if "callback_url" in u.keys() else "") or "",
                                     "sms_secret": u["sms_secret"],
                                     "bkash": u["bkash"], "nagad": u["nagad"],
                                     "rocket": u["rocket"],
                                     "numbers": parse_numbers(u["numbers_json"], u),
                                     "methods_off": sorted(methods_off_of(u)),
                                     "deposit_fee_on": member_fee(c, u)[0],
                                     "deposit_fee_percent": member_fee(c, u)[1],
                                     "binance_pay_id": u["binance_pay_id"] or "",
                                     **{col: (u[col] or "") if col in u.keys() else ""
                                        for col in BINANCE_USER_COLS},
                                     "binance_destinations":
                                         binance_destinations(c, u),
                                     "binance_rate": float(u["binance_rate"] or 0),
                                     "binance_api_set": bool(
                                         (u["binance_api_key"] or "").strip()
                                         and (u["binance_api_secret"] or "").strip()),
                                     "is_admin": is_admin(u["tg_id"])},
                            "today_collection": money(today),
                            "transactions": txns, "deposits": deps,
                            "public_url": PUBLIC_URL})
        finally:
            c.close()

    def join_blocked(self, c, u):
        return force_join_status(c, u["tg_id"], fresh=True)["required"]

    def api_join_check(self, body):
        """Mini app খোলা থাকা অবস্থায়/ফিরে এলেই হালকা fresh check —
        চ্যানেল leave নিলে সঙ্গে সঙ্গে আবার জয়েনের পর্দা আসবে।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            self.send_json({"ok": True,
                            "force_join": force_join_status(c, u["tg_id"], fresh=True)})
        finally:
            c.close()

    def api_deposit(self, body):
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            if setting(c, "maintenance") == "1" and not is_admin(u["tg_id"]):
                return self.send_json({"ok": False, "error": "মেইনটেন্যান্স চলছে, পরে চেষ্টা করুন"})
            method = str(body.get("method", "")).lower()
            amount = money(body.get("amount"))
            trx = clean_trx(body.get("trx_id", ""))
            if method not in PAY_METHODS or setting(c, method + "_on", "1") != "1":
                return self.send_json({"ok": False, "error": "এই মেথড এখন বন্ধ"})
            if method != "binance" and not setting(c, method + "_number"):
                return self.send_json({"ok": False, "error":
                    f"{METHOD_BN[method]} নম্বর এখনো এডমিন বসাননি — "
                    "অন্য মাধ্যমে ডিপোজিট করুন।"})
            if method != "binance" and setting(c, "autopay_on", "1") != "1" \
                    and setting(c, "manual_deposit_on", "1") != "1":
                return self.send_json({"ok": False, "error":
                    "ডিপোজিট এখন বন্ধ আছে — অটো ও ম্যানুয়াল দুটোই বন্ধ।"})
            if amount < money(setting(c, "min_deposit", "10")):
                return self.send_json({"ok": False,
                                       "error": f"সর্বনিম্ন ডিপোজিট ৳{setting(c, 'min_deposit', '10')}"})
            if len(trx) < 6:
                return self.send_json({"ok": False, "error":
                    "সঠিক Binance Order ID দিন" if method == "binance"
                    else "সঠিক TrxID দিন"})
            if c.execute("SELECT 1 FROM deposits WHERE trx_id=?", (trx,)).fetchone():
                return self.send_json({"ok": False, "error": "এই TrxID আগেই ব্যবহার হয়েছে"})
            if method == "binance" and binance_order_used(c, trx):
                return self.send_json({"ok": False,
                                       "error": "এই Binance Order ID আগেই ব্যবহার হয়েছে"})
            blocked = "" if method == "binance" else sms_blocked_reason(c, trx, u["tg_id"])
            if blocked:
                return self.send_json({"ok": False, "status": blocked,
                                       "error": SMS_REMOVED_MSG if blocked == "removed"
                                                else SMS_EXPIRED_MSG})
            fee, send_amount = deposit_fee(c, amount, admin_user_row(c))
            binance_auto = False
            if method == "binance":
                # API key থাকলে অটো যাচাই; না মিললে/না থাকলে UID/BEP20-তে
                # পাঠানোর প্রমাণ (Order ID/TxID) pending যাবে, এডমিন
                # approve করলে একবারই credit (trx UNIQUE + pending guard)
                if not binance_destinations(c) and not binance_auto_owner(c):
                    return self.send_json({"ok": False, "error":
                        "Binance UID/Pay ID/BEP20 address এখনো এডমিন "
                        "বসাননি — এডমিনকে জানান, অন্য মাধ্যমে ডিপোজিট করুন।"})
                owner = binance_auto_owner(c)
                usdt = binance_usdt(send_amount, binance_rate_of(c))
                binance_auto = bool(owner and binance_api_verify(
                    owner, trx, usdt, now() - 82800))
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute("INSERT INTO deposits(tg_id,method,amount,trx_id,created,send_amount,fee) VALUES(?,?,?,?,?,?,?)",
                            (u["tg_id"], method, amount, trx, now(), send_amount, fee))
            dep = c.execute("SELECT * FROM deposits WHERE id=?", (cur.lastrowid,)).fetchone()
            auto = approve_deposit(c, dep) if (method == "binance"
                                               and binance_auto) \
                else (False if method == "binance"
                      else try_auto_approve(c, dep))
            c.commit()
            live_notify(c, live_card(
                "💰", "ডিপোজিট যোগ হয়েছে" if auto else "নতুন ডিপোজিট এসেছে",
                [("🙂", "মেম্বার", user_label(u)),
                 ("💵", "পরিমাণ", f"৳{amount:.2f}"),
                 ("📌", "মাধ্যম", METHOD_BN[method]),
                 ("✅" if auto else "⏳", "অবস্থা",
                  "অটো যাচাই হয়ে ব্যালেন্সে যোগ হয়েছে" if auto
                  else "যাচাইয়ের অপেক্ষায়")]), "deposit")
            self.send_json({"ok": True, "auto_approved": auto,
                            "amount": amount, "fee": fee,
                            "send_amount": send_amount,
                            "msg": "ডিপোজিট যোগ হয়েছে!" if auto else
                                   ("ডিপোজিট পাঠানো হয়েছে, অটো যাচাই হলেই ব্যালেন্স যোগ হবে।"
                                    if setting(c, "manual_deposit_on", "1") != "1" else
                                    "ডিপোজিট পাঠানো হয়েছে, যাচাই হলে ব্যালেন্স যোগ হবে।")})
        finally:
            c.close()

    def api_plan_buy(self, body):
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            slug = str(body.get("plan", "")).lower()
            cycle = "year" if body.get("cycle") == "year" else "month"
            plan = plan_row(c, slug)
            if not plan or not plan["active"]:
                return self.send_json({"ok": False, "error": "প্ল্যান পাওয়া যায়নি"})
            is_paid = int(plan["is_paid"] or 0) or money(plan["price_month"]) > 0
            if cycle == "year" and money(plan["price_year"]) > money(plan["price_month"]):
                price, days = money(plan["price_year"]), 365
            else:
                price = money(plan["price_month"]) if is_paid else 0
                days = int(plan["days"] or 0)
            c.execute("BEGIN IMMEDIATE")
            fresh = c.execute("SELECT * FROM users WHERE tg_id=?", (u["tg_id"],)).fetchone()
            use = plan_usage(c, fresh)
            # ফ্রি প্ল্যানে থাকা অবস্থায় আবার ফ্রি নিয়ে limit reset করা যাবে না
            if not is_paid and use["slug"] == slug and use["exhausted"]:
                c.rollback()
                return self.send_json({"ok": False, "error":
                    "ফ্রি প্ল্যানের লিমিট শেষ — আগে পেইড প্ল্যান কিনুন।"})
            if money(fresh["balance"]) < price:
                c.rollback()
                return self.send_json({"ok": False,
                                       "error": f"ব্যালেন্স কম: লাগবে ৳{price:.2f}, আছে ৳{money(fresh['balance']):.2f} — আগে ডিপোজিট করুন"})
            if days > 0:
                base = fresh["plan_expires"] if fresh["plan"] == slug else now()
                expires = max(now(), base) + days * 86400
            else:
                expires = 0  # আজীবন
            c.execute("UPDATE users SET balance=ROUND(balance-?,2), plan=?, plan_expires=?, "
                      "plan_used=0, plan_used_key=? WHERE tg_id=?",
                      (price, slug, expires, f"{slug}:{expires}", u["tg_id"]))
            if price:
                c.execute("INSERT INTO transactions(tg_id,type,amount,note,created) VALUES(?,?,?,?,?)",
                          (u["tg_id"], "plan", -price, f"{plan['name']} প্ল্যান", now()))
            #  রেফার বোনাস: যার লিংকে এসেছে সে % পাবে
            bonus, referrer = 0, ""
            if price and fresh["referred_by"] and setting(c, "referral_on", "1") == "1":
                pct = money(setting(c, "referral_percent", "10"))
                lifetime = setting(c, "referral_lifetime_on", "1") == "1"
                ref_days = int(money(setting(c, "referral_days", "0")))
                paid_count = int(fresh["ref_commission_count"] or 0) \
                    if "ref_commission_count" in fresh.keys() else 0
                # lifetime ON + দিন 0 = আজীবন প্রতিবার; দিন থাকলে ওই মেয়াদে;
                # lifetime OFF = শুধু প্রথম প্ল্যান কেনায় commission
                eligible = lifetime and (not ref_days or
                    now() - int(fresh["created"] or now()) <= ref_days * 86400)
                if not lifetime:
                    eligible = paid_count == 0
                bonus = money(price * pct / 100) if eligible else 0
                referrer = fresh["referred_by"]
                if bonus > 0 and c.execute("SELECT 1 FROM users WHERE tg_id=? AND banned=0",
                                           (referrer,)).fetchone():
                    credit(c, referrer, bonus, "referral",
                           f"রেফার commission ({user_label(fresh)})")
                    c.execute("UPDATE users SET ref_commission_count="
                              "COALESCE(ref_commission_count,0)+1 WHERE tg_id=?",
                              (u["tg_id"],))
                else:
                    bonus = 0
            c.commit()
            if bonus:
                tg_pretty(referrer,
                          f"{pe('🎁')} <b>রেফার বোনাস পেয়েছেন!</b>\n"
                          f"{DIVIDER}\n"
                          f"{pe('💰')} <b>বোনাস:</b> <code>৳{bonus:.2f}</code>\n"
                          f"{pe('✅')} টাকাটা আপনার ব্যালেন্সে যোগ হয়েছে।\n"
                          f"{DIVIDER}\n"
                          f"{pe('⚡')} <b>QuickPay</b> · অটো পেমেন্ট সার্ভিস")
            live_notify(c, live_card("👑", "প্ল্যান কেনা হয়েছে", [
                ("🙂", "মেম্বার", user_label(fresh)),
                ("💎", "প্ল্যান", plan['name']),
                ("💵", "দাম", f"৳{price:.2f}"),
                ("📌", "মেয়াদ", f"{days} দিন" if days else "আজীবন"),
            ]), "plan")
            self.send_json({"ok": True, "msg": f"{plan['name']} প্ল্যান চালু হয়েছে!"})
        finally:
            c.close()

    def api_app_send(self, body):
        """Mini app থেকে App নেওয়া: Chrome-এ না গিয়ে bot chat-এ ফাইল যাবে।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            last = _app_send_cooldown.get(u["tg_id"], 0)
            if now() - last < 10:
                return self.send_json({"ok": True,
                                       "msg": "App আগেই পাঠানো হয়েছে, বটের chat দেখুন"})
            _app_send_cooldown[u["tg_id"]] = now()
            tg_id = u["tg_id"]
        finally:
            c.close()
        if send_app_to_chat(tg_id):
            self.send_json({"ok": True,
                            "msg": "App বটের chat-এ পাঠিয়ে দিয়েছি — mini app বন্ধ করে chat থেকে install করুন"})
        else:
            self.send_json({"ok": False,
                            "error": "App পাঠানো যায়নি, বটে /app লিখে চেষ্টা করুন"})

    def api_settings_save(self, body):
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            # নম্বর শুধু SMS App থেকে add/edit/delete হয়, member panel থেকে নয় —
            # তাই এখানে brand name আর Binance তথ্য সেভ হয়, নম্বর ছোঁয়া হয় না।
            updates = {"brand_name": str(body.get("brand_name", u["brand_name"]))[:60]}
            if "methods_off" in body:
                updates["methods_off"] = json.dumps(
                    clean_methods_off(body.get("methods_off")))
            if "deposit_fee_on" in body or "deposit_fee_percent" in body:
                _pct = money(body.get("deposit_fee_percent",
                                      member_fee(c, u)[1]))
                if _pct < 0 or _pct > 100:
                    return self.send_json({"ok": False, "error":
                        "ডিপোজিট ফি 0–100%-এর মধ্যে হতে হবে"})
                updates["deposit_fee_on"] = 1 if str(
                    body.get("deposit_fee_on", "")).lower() in (
                    "1", "true", "on") else 0
                updates["deposit_fee_percent"] = _pct
                updates["deposit_fee_set"] = 1
            if "callback_url" in body:
                cb_url = valid_callback_url(body.get("callback_url"))
                if cb_url is None:
                    return self.send_json({"ok": False, "error": CALLBACK_ERR})
                updates["callback_url"] = cb_url
            if "binance_pay_id" in body:
                pay_id = str(body.get("binance_pay_id") or "").strip()
                if pay_id and not re.fullmatch(r"[A-Za-z0-9@._+\-]{4,60}", pay_id):
                    return self.send_json({"ok": False, "error":
                        "Binance Pay ID/UID ঠিক নেই — Binance app-এর Pay "
                        "পেজে যেই ID আছে সেটাই বসান"})
                updates["binance_pay_id"] = pay_id
            for _col in BINANCE_USER_COLS:
                if _col in body:
                    _v = str(body.get(_col) or "").strip()
                    if _v and not re.fullmatch(r"[A-Za-z0-9]{4,128}", _v):
                        return self.send_json({"ok": False, "error":
                            "Binance UID/wallet address ঠিক নেই — "
                            "Binance app থেকে copy করে বসান"})
                    updates[_col] = _v
            if "binance_rate" in body:
                try:
                    rate = float(body.get("binance_rate") or 0)
                except Exception:
                    rate = -1
                if rate != 0 and not (20 <= rate <= 1000):
                    return self.send_json({"ok": False, "error":
                        "USDT rate ঠিক নেই — 1 USDT = কত টাকা সেটা বসান, "
                        "অথবা খালি রাখুন"})
                updates["binance_rate"] = rate
            if body.get("binance_api_clear"):
                updates["binance_api_key"] = ""
                updates["binance_api_secret"] = ""
            else:
                api_key = str(body.get("binance_api_key") or "").strip()
                api_secret = str(body.get("binance_api_secret") or "").strip()
                if api_key or api_secret:
                    if not api_key or not api_secret:
                        return self.send_json({"ok": False, "error":
                            "Binance শুধু অটো যাচাই — API Key আর Secret "
                            "দুটোই বসাতে হবে। Manual approve নেই, Key "
                            "না বসালে অটো যাচাই হবে না, UID/BEP20 প্রমাণ এডমিন দেখবেন।"})
                    if len(api_key) < 20 or len(api_secret) < 20:
                        return self.send_json({"ok": False, "error":
                            "Binance API Key/Secret ঠিক মনে হচ্ছে না, "
                            "আবার copy করে বসান"})
                    updates["binance_api_key"] = api_key[:200]
                    updates["binance_api_secret"] = encrypt_secret(api_secret[:200])
            cols = ", ".join(f"{k}=?" for k in updates)
            c.execute(f"UPDATE users SET {cols} WHERE tg_id=?",
                      (*updates.values(), u["tg_id"]))
            c.commit()
            self.send_json({"ok": True, "msg": "সেভ হয়েছে"})
        finally:
            c.close()

    def api_callback_test(self, body):
        """API পেজের 'টেস্ট পাঠান' বাটন: callback লিংকে নমুনা খবর
        পাঠিয়ে সঙ্গে সঙ্গে বলে দেবে লিংকটা কাজ করছে কিনা।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            raw = body.get("callback_url")
            if raw is None:
                raw = u["callback_url"] if "callback_url" in u.keys() else ""
            url = valid_callback_url(raw)
            if not url:
                return self.send_json({"ok": False, "error":
                    "আগে Callback লিংক বসান — " + CALLBACK_ERR})
            payload = {"event": "callback.test", "status": "test",
                       "payment_id": "test", "amount": 0, "method": "",
                       "trx_id": "", "metadata": {},
                       "msg": "QuickPay callback টেস্ট — এই খবর পেলে "
                              "আপনার লিংক ঠিক আছে"}
            ok, status = send_callback_http(url, payload, u["brand_key"])
            if ok:
                return self.send_json({"ok": True, "status_code": status,
                    "msg": "টেস্ট খবর পৌঁছেছে — Callback লিংক ঠিক আছে"})
            return self.send_json({"ok": False, "status_code": status,
                "error": "টেস্ট খবর পৌঁছায়নি"
                         + (f" (আপনার সার্ভার {status} উত্তর দিয়েছে)"
                            if status else " — লিংকটা চালু আছে কিনা দেখুন")
                         + "। লিংক ঠিক করে আবার টেস্ট করুন।"})
        finally:
            c.close()

    def api_brand_regen(self, body):
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            key = secrets.token_hex(20)
            c.execute("UPDATE users SET brand_key=? WHERE tg_id=?", (key, u["tg_id"]))
            c.commit()
            self.send_json({"ok": True, "brand_key": key, "msg": "নতুন Brand Key তৈরি, পুরনোটা বন্ধ"})
        finally:
            c.close()

    # ------------------------------------------------------------ payment API
    def brand_key_raw(self, body):
        auth = str(self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            auth = auth[7:].strip()
        else:
            auth = ""
        return (self.headers.get("BRAND-KEY") or self.headers.get("X-Brand-Key")
                or self.headers.get("API-KEY") or self.headers.get("X-Api-Key")
                or auth or body.get("brand_key", "") or body.get("api_key", "")
                or body.get("key", "") or "")

    @staticmethod
    def clean_brand_key(raw):
        """কপি-পেস্টে label/space/quote মিশে গেলেও আসল Key বের হবে।
        Brand Key সবসময় 40 অক্ষরের hex (token_hex(20))।"""
        s = str(raw or "").strip().strip("\"'`")
        hexrun = ""
        best = ""
        for ch in s:
            if ch in "0123456789abcdefABCDEF":
                hexrun += ch
                if len(hexrun) > len(best):
                    best = hexrun
            else:
                hexrun = ""
        if len(best) >= 40:
            return best[:40].lower()
        return "".join(s.split()).strip("\"'`")

    def brand_user(self, c, body):
        raw = self.brand_key_raw(body)
        key = self.clean_brand_key(raw)
        self._brand_err = (
            "Brand Key পাঠানো হয়নি — header-এ BRAND-KEY বসিয়ে আবার চেষ্টা করুন"
            if not key else
            "Brand Key মিলছে না — QuickPay বটের প্রোফাইল/API পেজ থেকে "
            "Brand Key আবার কপি করে বসান (SMS Secret Key না, "
            "পুরনো/বদলানো Key-ও চলবে না)")
        if not key:
            return None
        row = c.execute("SELECT * FROM users WHERE brand_key=? AND banned=0",
                        (key,)).fetchone()
        if row:
            return row
        # SMS Secret Key বসালে আলাদা করে বলে দেওয়া — দুটোই 40 hex বলে
        # ভুল করে ওটাই বসিয়ে 401 খাওয়া সবচেয়ে সাধারণ কারণ
        sms_row = c.execute("SELECT tg_id FROM users WHERE sms_secret=?",
                            (key,)).fetchone()
        if sms_row:
            self._brand_err = (
                "এটা SMS Secret Key, Brand Key না — QuickPay বটের "
                "প্রোফাইল/API পেজ থেকে Brand Key কপি করে বসান")
        return None

    def payment_key_check(self, body):
        """Bot/site-এ Brand Key বসানোর সময়ই যাচাই — ভুল Key সেভ হয়ে
        পরে payment create-এ 401 খাবে না। কোনো গোপন তথ্য ফেরত যায় না।"""
        c = db()
        try:
            u = self.brand_user(c, body)
            if not u:
                return self.send_json({"ok": False,
                                       "error": getattr(self, "_brand_err",
                                                        "Invalid Brand Key")}, 401)
            return self.send_json({"ok": True, "status": "ok",
                                   "brand_name": u["brand_name"] or "",
                                   "msg": "Brand Key ঠিক আছে"})
        finally:
            c.close()

    def payment_create_link(self, body):
        """Member panel-এর অটো ডিপোজিট লিংক: Telegram login দিয়েই তৈরি
        হবে, Brand Key header লাগবে না (Key খালি/পুরনো হলেও আটকাবে না)।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            tg_id = u["tg_id"]
        finally:
            c.close()
        return self.payment_create(body, member_tg_id=tg_id)

    def payment_create(self, body, member_tg_id=None):
        c = db()
        try:
            if member_tg_id is not None:
                u = c.execute("SELECT * FROM users WHERE tg_id=? AND banned=0",
                              (member_tg_id,)).fetchone()
                if not u:
                    return self.send_json({"ok": False,
                                           "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            else:
                u = self.brand_user(c, body)
                if not u:
                    return self.send_json({"ok": False, "error": getattr(self, "_brand_err", "Invalid Brand Key")}, 401)
            if setting(c, "autopay_on", "1") != "1":
                return self.send_json({"ok": False, "error":
                    "অটো ডিপোজিট এখন বন্ধ আছে — এডমিন প্যানেলের সেটিংস "
                    "থেকে অটো ডিপোজিট চালু করুন"})
            if plan_usage(c, u)["exhausted"]:
                return self.send_json({"ok": False, "error": LIMIT_MSG,
                                       "status": "limit"})
            amount = money(body.get("amount"))
            method = str(body.get("method", "bkash")).lower()
            if amount <= 0:
                return self.send_json({"ok": False,
                                       "error": "সঠিক টাকার পরিমাণ দিন (যেমন 100)"})
            if method not in PAY_METHODS:
                return self.send_json({"ok": False, "error": "মাধ্যম ঠিক নেই"})
            if method in methods_off_of(u):
                return self.send_json({"ok": False, "error":
                    f"{METHOD_BN[method]} আপনি নিজে OFF করে রেখেছেন — "
                    "App/প্রোফাইল থেকে ON করুন, নাহলে অন্য মাধ্যম বেছে নিন"})
            if method != "binance" and setting(c, method + "_on", "1") != "1":
                return self.send_json({"ok": False, "error":
                    f"{METHOD_BN[method]} এখন বন্ধ আছে — অন্য মাধ্যম বেছে নিন"})
            if method == "binance":
                if setting(c, "binance_on", "1") != "1":
                    return self.send_json({"ok": False,
                                           "error": "Binance Pay এখন বন্ধ আছে"})
                if not binance_destinations(c, u):
                    return self.send_json({"ok": False,
                                           "error": BINANCE_SETUP_MSG})
            # autopay-return: পেমেন্ট শেষে কাস্টমারকে বট/panel-এ ফেরত পাঠানোর
            # লিংক — শুধু https, payment page সফল হলে ওখানে redirect করবে
            def _ret_url(v):
                v = str(v or "").strip()[:500]
                return v if v.startswith("https://") else ""
            success_url = _ret_url(body.get("success_url"))
            cancel_url = _ret_url(body.get("cancel_url"))
            # callback: এই পেমেন্টের জন্য আলাদা লিংক দিলে সেটাই, না দিলে
            # API পেজে সেভ করা মেম্বারের callback লিংকে paid খবর যাবে
            cb_raw = body.get("callback_url", body.get("webhook_url", ""))
            cb_url = valid_callback_url(cb_raw)
            if cb_url is None:
                return self.send_json({"ok": False, "error": CALLBACK_ERR})
            fee, send_amount = deposit_fee(c, amount, u)
            pid = "pay_" + secrets.token_hex(10)
            c.execute("INSERT INTO payments(id,tg_id,amount,method,metadata,created,success_url,cancel_url,callback_url,send_amount,fee) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (pid, u["tg_id"], amount, method,
                       json.dumps(body.get("metadata", ""), ensure_ascii=False)[:500], now(),
                       success_url, cancel_url, cb_url, send_amount, fee))
            c.commit()
            if method == "binance":
                rate = binance_rate_of(c, u)
                usdt = binance_usdt(send_amount, rate)
                return self.send_json({
                    "ok": True, "payment_id": pid, "amount": amount,
                    "fee": fee, "send_amount": send_amount,
                    "method": method,
                    "pay_to": (binance_destinations(c, u) or
                               [{"value": u["binance_pay_id"] or ""}])[0]["value"],
                    "binance_destinations": binance_destinations(c, u),
                    "usdt_amount": usdt, "usdt_rate": rate, "status": "pending",
                    "callback_url": cb_url or (u["callback_url"] if "callback_url" in u.keys() else "") or "",
                    "pay_url": (PUBLIC_URL + "/pay/" + pid) if PUBLIC_URL else "/pay/" + pid,
                    "msg": f"Binance UID/Pay ID/BEP20-তে {usdt:.2f} USDT "
                           f"পাঠিয়ে Order ID/TxID দিয়ে verify করুন"})
            number = member_method_number(c, u, method)
            warn = "" if number else (
                f"{METHOD_BN[method]} নম্বর এখনো বসানো হয়নি — SMS App-এর "
                "প্রোফাইলে নিজের নম্বর যোগ করুন, নাহলে কাস্টমার পেমেন্ট "
                "পেজে নম্বর দেখতে পাবে না।")
            self.send_json({"ok": True, "payment_id": pid, "amount": amount,
                            "fee": fee, "send_amount": send_amount, "method": method,
                            "pay_to": number, "status": "pending", "warning": warn,
                            "callback_url": cb_url or (u["callback_url"] if "callback_url" in u.keys() else "") or "",
                            "pay_url": (PUBLIC_URL + "/pay/" + pid) if PUBLIC_URL else "/pay/" + pid,
                            "msg": f"{METHOD_BN[method]} নম্বরে ৳{send_amount:.2f} পাঠিয়ে TrxID দিয়ে verify করুন"})
        finally:
            c.close()

    def binance_submit(self, c, pay, owner, order_id):
        """Binance Order ID জমা: শুধু অটো যাচাই, manual approve নেই।
        API দিয়ে মিললে paid; না মিললে pending-ই থাকবে, কাস্টমার একই
        Order ID দিয়ে আবার চেষ্টা করতে পারবে।
        ফেরত: (status, msg) — status paid/pending/used/rejected।"""
        order_id = str(order_id or "").strip().upper()
        if len(order_id) < 6:
            return "rejected", "সঠিক Binance Order ID দিন"
        if binance_order_used(c, order_id, pay["id"]):
            return "used", "এই Binance Order ID আগেই ব্যবহার হয়েছে"
        if not owner or (not binance_destinations(c, owner)
                         and not binance_api_set(owner)):
            return "rejected", ("মালিকের Binance UID/Pay ID/BEP20 সেটআপ "
                                "শেষ হয়নি — অন্য মাধ্যমে পেমেন্ট করুন")
        rate = binance_rate_of(c, owner)
        usdt = binance_usdt(row_send_amount(pay), rate)
        if binance_api_set(owner) and binance_api_verify(
                owner, order_id, usdt, pay["created"]):
            c.execute("BEGIN IMMEDIATE")
            fresh = c.execute("SELECT * FROM payments WHERE id=?",
                              (pay["id"],)).fetchone()
            done = fresh["status"] == "pending" and \
                settle_payment_paid(c, fresh, order_id, "binance")
            c.commit()
            if done or fresh["status"] == "paid":
                queue_payment_callback(pay["id"])
                live_notify(c, live_card("⚡", "Binance পেমেন্ট অটো যাচাই হয়েছে", [
                    ("🙂", "মেম্বার", user_label(owner)),
                    ("💵", "পরিমাণ", f"৳{money(pay['amount']):.2f}"),
                    ("✅", "অবস্থা", "PAID · অটো যাচাই সম্পন্ন"),
                ]), "payment")
                return "paid", "Binance পেমেন্ট যাচাই হয়েছে"
        c.execute("BEGIN IMMEDIATE")
        cur = c.execute(
            "UPDATE payments SET trx_id=?, method='binance', review=1, "
            "submitted_at=? WHERE id=? AND status='pending'",
            (order_id, now(), pay["id"]))
        c.commit()
        if cur.rowcount != 1:
            return "rejected", "এই পেমেন্ট আর pending নেই"
        return "pending", ("Order ID/TxID পাওয়া গেছে — ঠিক "
                           f"{usdt:.2f} USDT পাঠানো হয়েছে কিনা মালিক/এডমিন "
                           "যাচাই করে approve করলেই সফল হবে। API অটো "
                           "যাচাই থাকলে নিজে নিজেও মিলতে পারে।")

    def _binance_payment_decide(self, body, admin=False):
        """UID/BEP20 প্রমাণ pending পেমেন্ট approve/reject — একবারই credit।"""
        c = db()
        try:
            if admin:
                if not self.require_admin(c, body):
                    return
            else:
                u = self.auth_user(c, body)
                if not u:
                    return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            pay = c.execute("SELECT * FROM payments WHERE id=?",
                            (str(body.get("payment_id", "")),)).fetchone()
            if not pay or pay["status"] != "pending":
                return self.send_json({"ok": False, "error": "পেমেন্ট pending নেই"})
            if not admin and pay["tg_id"] != u["tg_id"]:
                return self.send_json({"ok": False, "error": "এটা আপনার পেমেন্ট না"}, 403)
            if body.get("action") == "reject":
                c.execute("UPDATE payments SET status='rejected' WHERE id=? "
                          "AND status='pending'", (pay["id"],)); c.commit()
                return self.send_json({"ok": True, "msg": "পেমেন্ট বাতিল হয়েছে"})
            trx = pay["trx_id"] or clean_trx(body.get("trx_id", ""))
            if trx and binance_order_used(c, trx, pay["id"]):
                return self.send_json({"ok": False, "error":
                    "এই Binance Order ID/TxID আগেই ব্যবহার হয়েছে"})
            c.execute("BEGIN IMMEDIATE")
            fresh = c.execute("SELECT * FROM payments WHERE id=?",
                              (pay["id"],)).fetchone()
            done = fresh["status"] == "pending" and settle_payment_paid(
                c, fresh, trx, "binance")
            c.commit()
            if done:
                queue_payment_callback(pay["id"])
            self.send_json({"ok": True, "msg": "Approve হয়েছে, ব্যালেন্স যোগ হয়েছে"
                            if done else "আগেই যোগ হয়েছে"})
        finally:
            c.close()

    def payment_decide(self, body):
        return self._binance_payment_decide(body, admin=False)

    def admin_payment_decide(self, body):
        return self._binance_payment_decide(body, admin=True)

    def payment_check_link(self, body):
        """Member panel থেকে transaction মিলিয়ে দেখা: Telegram login-এই
        হবে, Brand Key লাগবে না। Payment link/ID + TrxID দিলে মিলেছে
        কিনা (paid/pending + কারণ) দেখাবে, মিললে একবারই credit।"""
        c = db()
        try:
            u = self.auth_user(c, body)
            if not u:
                return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            if self.join_blocked(c, u):
                return self.send_json({"ok": False, "error": "আগে চ্যানেলে জয়েন করুন"})
            tg_id = u["tg_id"]
        finally:
            c.close()
        return self.payment_verify(body, member_tg_id=tg_id)

    def payment_verify(self, body, member_tg_id=None):
        c = db()
        try:
            if member_tg_id is not None:
                u = c.execute("SELECT * FROM users WHERE tg_id=? AND banned=0",
                              (member_tg_id,)).fetchone()
                if not u:
                    return self.send_json({"ok": False, "error": "বট থেকে অ্যাপ খুলুন"}, 401)
            else:
                u = self.brand_user(c, body)
                if not u:
                    return self.send_json({"ok": False, "error": getattr(self, "_brand_err", "Invalid Brand Key")}, 401)
            # payment_id সরাসরি বা পুরো pay link বসালেও চলবে
            pid = str(body.get("payment_id", "") or body.get("pay_url", "")).strip()
            if "/pay/" in pid:
                pid = pid.rsplit("/pay/", 1)[-1].split("/")[0].split("?")[0]
            trx = clean_trx(body.get("trx_id", ""))
            pay = c.execute("SELECT * FROM payments WHERE id=? AND tg_id=?", (pid, u["tg_id"])).fetchone()
            if not pay:
                return self.send_json({"ok": False, "error": "Payment পাওয়া যায়নি"}, 404)
            # create-এর metadata ফেরত — panel dep/user মিলিয়ে তবেই credit দেবে
            try:
                meta = json.loads(pay["metadata"] or "")
            except Exception:
                meta = ""
            if not isinstance(meta, dict):
                meta = {}
            if pay["status"] == "paid":
                queue_payment_callback(pid)
                return self.send_json({"ok": True, "status": "paid", "amount": money(pay["amount"]),
                                       "trx_id": pay["trx_id"], "metadata": meta})
            if pay["status"] == "rejected":
                return self.send_json({"ok": True, "status": "rejected",
                                       "amount": money(pay["amount"]), "metadata": meta,
                                       "msg": "পেমেন্ট বাতিল হয়েছে"})
            if trx and (pay["method"] == "binance"
                        or str(body.get("method", "")).lower() == "binance"):
                if plan_usage(c, u)["exhausted"]:
                    return self.send_json({"ok": False, "status": "limit",
                                           "error": LIMIT_MSG, "msg": LIMIT_MSG,
                                           "metadata": meta})
                status, msg = self.binance_submit(c, pay, u, trx)
                return self.send_json({"ok": status == "paid",
                                       "status": status,
                                       "amount": money(pay["amount"]),
                                       "trx_id": trx, "metadata": meta,
                                       "msg": msg, "error": msg})
            if trx:
                if plan_usage(c, u)["exhausted"]:
                    return self.send_json({"ok": False, "status": "limit",
                                           "error": LIMIT_MSG, "msg": LIMIT_MSG,
                                           "metadata": meta})
                c.execute("BEGIN IMMEDIATE")
                if match_sms(c, trx, row_send_amount(pay), u["tg_id"]):
                    cur = c.execute("UPDATE payments SET status='paid', trx_id=?, paid_at=? "
                                    "WHERE id=? AND status='pending'", (trx, now(), pid))
                    if cur.rowcount == 1:
                        credit(c, u["tg_id"], pay["amount"], "collection",
                               "পেমেন্ট কালেকশন", trx)
                        count_txn(c, u["tg_id"])
                    c.commit()
                    queue_payment_callback(pid)
                    live_notify(c, live_card("✅", "পেমেন্ট যাচাই হয়েছে", [
                        ("🙂", "মেম্বার", user_label(u)),
                        ("💵", "পরিমাণ", f"৳{money(pay['amount']):.2f}"),
                        ("⚡", "অবস্থা", "PAID · অটো যাচাই সম্পন্ন"),
                    ]), "payment")
                    return self.send_json({"ok": True, "status": "paid",
                                           "amount": money(pay["amount"]), "trx_id": trx,
                                           "metadata": meta})
                c.rollback()
            blocked = sms_blocked_reason(c, trx, u["tg_id"]) if trx else ""
            if blocked:
                msg = SMS_REMOVED_MSG if blocked == "removed" else SMS_EXPIRED_MSG
                return self.send_json({"ok": True, "status": blocked,
                                       "amount": money(pay["amount"]),
                                       "metadata": meta, "msg": msg, "error": msg})
            self.send_json({"ok": True, "status": "pending",
                            "amount": money(pay["amount"]),
                            "metadata": meta,
                            "msg": sms_diagnose(c, trx, row_send_amount(pay), u["tg_id"]) if trx else
                                   "TrxID দিন, তারপর যাচাই করুন"})
        finally:
            c.close()

    # ------------------------------------------------------------ payment page
    def pay_info(self, pid):
        """Payment page (/pay/<id>)-এর তথ্য। 'demo' হলে নমুনা তথ্য, আসল টাকা না।
        মালিকের Brand Key/tg_id এখানে কখনো যাবে না।"""
        if pid == "demo":
            c = db()
            try:
                fee, send_amount = deposit_fee(c, 100)
            finally:
                c.close()
            demo_methods = {m: {"number": "01700-000000", "on": True} for m in METHODS}
            demo_methods["binance"] = {
                "number": "123456789", "on": True,
                "destinations": [
                    {"key": "uid", "label": "Binance UID", "value": "123456789"},
                    {"key": "pay_id", "label": "Binance Pay ID", "value": "123456789"},
                    {"key": "bep20", "label": "BEP20 (BSC)",
                     "value": "0xDEMO000000000000000000000000000000000000"},
                    {"key": "trc20", "label": "TRC20 (Tron)",
                     "value": "TDEMO00000000000000000000000000000"}],
                "usdt": binance_usdt(send_amount, BINANCE_DEFAULT_RATE),
                "rate": BINANCE_DEFAULT_RATE}
            return self.send_json({
                "ok": True, "demo": True, "status": "pending", "amount": 100,
                "fee": fee, "send_amount": send_amount,
                "method": "bkash", "brand_name": "QuickPay (ডেমো)",
                "methods": demo_methods})
        c = db()
        try:
            pay = c.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
            if not pay:
                return self.send_json({"ok": False, "error": "পেমেন্ট পাওয়া যায়নি"}, 404)
            u = c.execute("SELECT * FROM users WHERE tg_id=?", (pay["tg_id"],)).fetchone()
            methods = {}
            for m in METHODS:
                number = member_method_number(c, u, m) if u else ""
                methods[m] = {"number": number,
                              "on": method_visible(c, m, number, u)}
            rate = binance_rate_of(c, u)
            _dests = binance_destinations(c, u) if u else []
            methods["binance"] = {
                "number": (_dests[0]["value"] if _dests else ""),
                "destinations": _dests,
                # শুধু ON + UID/address বসানো + মেম্বার OFF করেননি হলেই
                # কাস্টমার list-এ Binance দেখাবে
                "on": method_visible(c, "binance", _dests, u),
                "usdt": binance_usdt(row_send_amount(pay), rate), "rate": rate}
            self.send_json({
                "ok": True, "demo": False, "status": pay["status"],
                "amount": money(pay["amount"]),
                "fee": money(pay["fee"]) if "fee" in pay.keys() else 0,
                "send_amount": row_send_amount(pay), "method": pay["method"],
                # autopay-return: সফল হলে payment page এই লিংকে ফেরত পাঠাবে
                "success_url": (pay["success_url"] if "success_url" in pay.keys() else "") or "",
                "cancel_url": (pay["cancel_url"] if "cancel_url" in pay.keys() else "") or "",
                "trx_id": pay["trx_id"] if pay["status"] == "paid" else "",
                "brand_name": (u["brand_name"] if u and u["brand_name"]
                               else setting(c, "site_name", "QuickPay")),
                "methods": methods})
        finally:
            c.close()

    def pay_verify_public(self, pid, body):
        """Payment page থেকে TrxID যাচাই। Payment ID-টাই গোপন লিংক, তাই
        Brand Key লাগে না; SMS মিললেই মালিকের ব্যালেন্সে একবারই যোগ হবে।"""
        trx = clean_trx(body.get("trx_id", ""))
        method = str(body.get("method", "")).lower()
        if len(trx) < 6:
            return self.send_json({"ok": False, "error": "সঠিক TrxID দিন"})
        if pid == "demo":
            return self.send_json({"ok": True, "demo": True, "status": "paid",
                                   "amount": 100, "trx_id": trx})
        c = db()
        try:
            pay = c.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
            if not pay:
                return self.send_json({"ok": False, "error": "পেমেন্ট পাওয়া যায়নি"}, 404)
            if pay["status"] == "paid":
                queue_payment_callback(pid)
                return self.send_json({"ok": True, "status": "paid",
                                       "amount": money(pay["amount"]),
                                       "trx_id": pay["trx_id"]})
            if pay["status"] == "rejected":
                return self.send_json({"ok": True, "status": "rejected",
                                       "amount": money(pay["amount"]),
                                       "msg": "পেমেন্ট বাতিল হয়েছে, মালিকের সঙ্গে যোগাযোগ করুন"})
            owner = c.execute("SELECT * FROM users WHERE tg_id=?",
                              (pay["tg_id"],)).fetchone()
            if owner and plan_usage(c, owner)["exhausted"]:
                return self.send_json({"ok": False, "status": "limit",
                                       "error": LIMIT_MSG, "msg": LIMIT_MSG})
            if method == "binance" or pay["method"] == "binance":
                if setting(c, "binance_on", "1") != "1" or not owner \
                        or "binance" in methods_off_of(owner) \
                        or not binance_destinations(c, owner):
                    return self.send_json({"ok": False,
                                           "error": "Binance Pay এখন বন্ধ আছে"})
                status, msg = self.binance_submit(c, pay, owner, trx)
                return self.send_json({"ok": status == "paid",
                                       "status": status,
                                       "amount": money(pay["amount"]),
                                       "trx_id": trx, "msg": msg, "error": msg})
            c.execute("BEGIN IMMEDIATE")
            if match_sms(c, trx, row_send_amount(pay), pay["tg_id"]):
                cur = c.execute(
                    "UPDATE payments SET status='paid', trx_id=?, paid_at=?, method=? "
                    "WHERE id=? AND status='pending'",
                    (trx, now(), method if method in METHODS else pay["method"], pid))
                if cur.rowcount == 1:
                    credit(c, pay["tg_id"], pay["amount"], "collection",
                           "পেমেন্ট কালেকশন", trx)
                    count_txn(c, pay["tg_id"])
                c.commit()
                queue_payment_callback(pid)
                live_notify(c, live_card("✅", "পেমেন্ট যাচাই হয়েছে", [
                    ("🙂", "মেম্বার", user_label(owner)),
                    ("💵", "পরিমাণ", f"৳{money(pay['amount']):.2f}"),
                    ("⚡", "অবস্থা", "PAID · অটো যাচাই সম্পন্ন"),
                ]), "payment")
                return self.send_json({"ok": True, "status": "paid",
                                       "amount": money(pay["amount"]), "trx_id": trx})
            c.rollback()
            blocked = sms_blocked_reason(c, trx, pay["tg_id"])
            if blocked:
                msg = SMS_REMOVED_MSG if blocked == "removed" else SMS_EXPIRED_MSG
                return self.send_json({"ok": True, "status": blocked,
                                       "amount": money(pay["amount"]),
                                       "msg": msg, "error": msg})
            self.send_json({"ok": True, "status": "pending", "amount": money(pay["amount"]),
                            "msg": sms_diagnose(c, trx, row_send_amount(pay), pay["tg_id"])})
        finally:
            c.close()

    def sms_owner(self, c, secret):
        """Secret যাচাই: মালিকের global হলে '' (সবার জন্য), মেম্বারের নিজের
        হলে তার tg_id, ভুল হলে None।"""
        secret = str(secret or "")
        if not secret:
            return None
        if SMS_SECRET and hmac.compare_digest(secret, SMS_SECRET):
            return ""
        row = c.execute("SELECT tg_id FROM users WHERE sms_secret=? AND banned=0",
                        (secret,)).fetchone()
        return row["tg_id"] if row else None


    def api_sms_numbers(self, body):
        """SMS App থেকে নম্বর add/edit/delete-এর পর পুরো list sync হয়।
        Header: X-SMS-Secret (মেম্বারের নিজের)। প্রতি method-এর প্রথম
        নম্বরটাই কাস্টমার payment page-এ দেখবে।"""
        c = db()
        try:
            secret = self.headers.get("X-SMS-Secret") or body.get("secret", "")
            owner = self.sms_owner(c, secret)
            if owner is None:
                return self.send_json({"ok": False, "error": "Secret Key ঠিক নেই"}, 401)
            numbers = parse_numbers(json.dumps(
                {m: body.get(m, []) for m in METHODS}, ensure_ascii=False))
            if owner == "":
                # মালিকের global secret: site-এর deposit নম্বর (সব মাধ্যম)
                for m in METHODS:
                    c.execute("INSERT INTO settings(k,v) VALUES(?,?) "
                              "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                              (m + "_number", numbers[m][0] if numbers[m] else ""))
            else:
                c.execute(
                    "UPDATE users SET bkash=?, nagad=?, rocket=?, numbers_json=? "
                    "WHERE tg_id=?",
                    (numbers["bkash"][0] if numbers["bkash"] else "",
                     numbers["nagad"][0] if numbers["nagad"] else "",
                     numbers["rocket"][0] if numbers["rocket"] else "",
                     json.dumps(numbers, ensure_ascii=False), owner))
            # Binance UID/Pay ID/BEP20 ইত্যাদি App থেকে sync
            _bin = body.get("binance") if isinstance(body.get("binance"), dict) else None
            if _bin is not None:
                _vals = {}
                for _k, _label in BINANCE_FIELDS:
                    _vals[_k] = str(_bin.get(_k, "") or "").strip()[:120]
                _rate = str(_bin.get("rate", "") or "").strip()[:20]
                if owner == "":
                    for _k, _v in _vals.items():
                        _sk = "binance_number" if _k == "pay_id" else "binance_" + _k
                        c.execute("INSERT INTO settings(k,v) VALUES(?,?) "
                                  "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                                  (_sk, _v))
                    if _rate:
                        c.execute("INSERT INTO settings(k,v) VALUES('binance_rate',?) "
                                  "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                                  (_rate,))
                else:
                    c.execute(
                        "UPDATE users SET binance_uid=?, binance_pay_id=?, "
                        "binance_bep20=?, binance_trc20=?, binance_erc20=?, "
                        "binance_polygon=?, binance_arbitrum=?, "
                        "binance_solana=? WHERE tg_id=?",
                        (_vals["uid"], _vals["pay_id"], _vals["bep20"],
                         _vals["trc20"], _vals["erc20"], _vals["polygon"],
                         _vals["arbitrum"], _vals["solana"], owner))
                    if _rate:
                        try:
                            c.execute("UPDATE users SET binance_rate=? WHERE tg_id=?",
                                      (float(_rate), owner))
                        except ValueError:
                            pass
            # App প্রোফাইল থেকে মেম্বারের নিজের ডিপোজিট ফি ON/OFF + %
            if isinstance(body.get("fee"), dict):
                _fee = body["fee"]
                _pct = min(max(money(_fee.get("percent", 1)), 0), 100)
                _on = 1 if str(_fee.get("on", "")).lower() in (
                    "1", "true", "on") else 0
                if owner == "":
                    set_setting(c, "deposit_fee_on", str(_on))
                    set_setting(c, "deposit_fee_percent", str(_pct))
                else:
                    c.execute("UPDATE users SET deposit_fee_on=?, "
                              "deposit_fee_percent=?, deposit_fee_set=1 "
                              "WHERE tg_id=?", (_on, _pct, owner))
            # App থেকে প্রতি মাধ্যম ON/OFF: OFF গুলো কাস্টমার পেজে লুকাবে
            if "off" in body:
                _off = clean_methods_off(body.get("off"))
                if owner == "":
                    for m in PAY_METHODS:
                        c.execute("INSERT INTO settings(k,v) VALUES(?,?) "
                                  "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                                  (m + "_on", "0" if m in _off else "1"))
                else:
                    c.execute("UPDATE users SET methods_off=? WHERE tg_id=?",
                              (json.dumps(_off), owner))
            c.commit()
            total = sum(len(v) for v in numbers.values())
            self.send_json({"ok": True, "numbers": numbers,
                            "msg": f"{total}টা নম্বর সেভ হয়েছে"})
        finally:
            c.close()

    def api_sms_ping(self, body):
        """SMS app-এর 'সংযোগ পরীক্ষা' — secret ঠিক কিনা শুধু তাই বলে।"""
        c = db()
        try:
            secret = self.headers.get("X-SMS-Secret") or body.get("secret", "")
            if self.sms_owner(c, secret) is None:
                return self.send_json({"ok": False, "error": "Secret Key ঠিক নেই"}, 401)
            info = self.app_version_info(c)
            self.send_json({"ok": True, "msg": "সংযোগ ঠিক আছে",
                            "app_version_code": info["version_code"],
                            "app_version_name": info["version_name"],
                            "app_download_url": info["download_url"]})
        finally:
            c.close()

    def api_sms(self, body):
        """SMS app থেকে TrxID আসবে। Header: X-SMS-Secret (মেম্বারের নিজের)।"""
        trx = clean_trx(body.get("trx_id", ""))
        amount = money(body.get("amount"))
        if len(trx) < 6 or amount <= 0:
            return self.send_json({"ok": False, "error": "trx_id/amount ঠিক নেই"})
        c = db()
        try:
            secret = self.headers.get("X-SMS-Secret") or body.get("secret", "")
            owner = self.sms_owner(c, secret)
            if owner is None:
                return self.send_json({"ok": False, "error": "Invalid secret"}, 401)
            # মেসেজ ধরার সময় থেকে ৫ মিনিট: App sms_time (ms) পাঠায়।
            # ফোনের ঘড়ি এগিয়ে থাকলে server সময়ই ধরবে, পিছিয়ে থাকলে
            # ধরার সময় থেকেই হিসাব — দেরিতে পৌঁছালে expiry বাড়বে না।
            captured = now()
            try:
                sms_ms = int(body.get("sms_time") or 0)
            except (TypeError, ValueError):
                sms_ms = 0
            if sms_ms > 0:
                sms_sec = sms_ms // 1000 if sms_ms > 10_000_000_000 else sms_ms
                if sms_sec <= captured + 120:
                    captured = min(captured, sms_sec)
            expires_at = captured + SMS_EXPIRY_SECONDS
            c.execute("BEGIN IMMEDIATE")
            # একই TrxID আবার পাঠালেও expiry নতুন হবে না, remove-ও উঠবে না
            c.execute("INSERT OR IGNORE INTO sms_trx(trx_id,method,amount,sender,raw,created,tg_id,expires_at,removed) "
                      "VALUES(?,?,?,?,?,?,?,?,0)",
                      (trx, str(body.get("method", "")).lower(), amount,
                       str(body.get("sender") or body.get("phone", ""))[:30],
                       str(body.get("raw", ""))[:500], captured, owner, expires_at))
            row = c.execute("SELECT * FROM sms_trx WHERE trx_id=? AND tg_id=?",
                            (trx, owner)).fetchone()
            if row:
                expires_at = sms_expires_at(row)
            blocked = sms_blocked_reason(c, trx, owner)
            matched = []
            matched_pid = ""
            dep = c.execute("SELECT * FROM deposits WHERE trx_id=? AND status='pending'",
                            (trx,)).fetchone()
            if dep and (not owner or str(dep["tg_id"]) == str(owner)) \
                    and try_auto_approve(c, dep):
                matched.append("deposit")
            owner_row = c.execute("SELECT * FROM users WHERE tg_id=?",
                                  (owner,)).fetchone() if owner else None
            limit_done = bool(owner_row and plan_usage(c, owner_row)["exhausted"])
            if not matched and owner and not limit_done and setting(c, "autopay_on", "1") == "1":
                #  SMS এলেই সঙ্গে সঙ্গে payment-ও verify: মালিকের ঠিক একটা
                # pending payment-এর amount মিললে ওটাই paid + balance যোগ।
                # একাধিক মিললে ভুল এড়াতে কাস্টমারের TrxID দেওয়ার অপেক্ষা।
                pays = c.execute(
                    "SELECT * FROM payments WHERE tg_id=? AND status='pending' "
                    "AND ROUND(COALESCE(NULLIF(send_amount,0),amount),2)=? "
                    "ORDER BY created DESC LIMIT 2",
                    (owner, amount)).fetchall()
                if len(pays) == 1 and match_sms(c, trx, amount, owner):
                    pay = pays[0]
                    cur = c.execute(
                        "UPDATE payments SET status='paid', trx_id=?, paid_at=? "
                        "WHERE id=? AND status='pending'", (trx, now(), pay["id"]))
                    if cur.rowcount == 1:
                        credit(c, owner, pay["amount"], "collection",
                               "পেমেন্ট কালেকশন", trx)
                        count_txn(c, owner)
                        matched.append("payment")
                        matched_pid = pay["id"]
            c.commit()
            if matched_pid:
                queue_payment_callback(matched_pid)
            if "payment" in matched:
                live_notify(c, live_card("✅", "পেমেন্ট যাচাই হয়েছে", [
                    ("🙂", "মেম্বার", user_label(owner_row)),
                    ("💵", "পরিমাণ", f"৳{amount:.2f}"),
                    ("⚡", "অবস্থা", "PAID · SMS অটো যাচাই সম্পন্ন"),
                ]), "payment")
            if "deposit" in matched and dep:
                live_notify(c, live_card("💰", "ডিপোজিট যোগ হয়েছে", [
                    ("💵", "পরিমাণ", f"৳{amount:.2f}"),
                    ("✅", "অবস্থা", "SMS অটো যাচাই হয়ে ব্যালেন্সে যোগ হয়েছে"),
                ]), "deposit")
            verified = bool(matched)
            self.send_json({"ok": True, "verified": verified, "matched": matched,
                            "limit": limit_done,
                            "expired": blocked == "expired",
                            "removed": blocked == "removed",
                            "expires_at": expires_at,
                            "expires_in_seconds": max(0, expires_at - now()),
                            "msg": "Verify হয়েছে" if verified else
                                   (SMS_REMOVED_MSG if blocked == "removed" else
                                    SMS_EXPIRED_MSG if blocked == "expired" else
                                    LIMIT_MSG if limit_done else
                                    "Server-এ জমা হয়েছে, এখনো কোনো deposit-এর সঙ্গে মেলেনি")})
        finally:
            c.close()

    def api_sms_status(self, body):
        """SMS App পরে আবার যাচাই করে: SMS আগে গেছে, customer পরে
        TrxID দিয়ে verify করেছে — তখন app-এও "Verify হয়েছে" হবে।
        Body: {"trx_ids": [...]} Header: X-SMS-Secret।"""
        c = db()
        try:
            secret = self.headers.get("X-SMS-Secret", "")
            owner = self.sms_owner(c, secret)
            if owner is None:
                return self.send_json({"ok": False, "error": "Invalid secret"}, 401)
            out = {}
            for raw in (body.get("trx_ids") or [])[:50]:
                trx = clean_trx(raw)
                if len(trx) < 6:
                    continue
                row = c.execute(
                    "SELECT used, removed FROM sms_trx WHERE trx_id=? AND tg_id=?",
                    (trx, owner)).fetchone()
                verified = bool(row and int(row["used"] or 0)
                                and not int(row["removed"] or 0))
                if not verified:
                    pay = c.execute(
                        "SELECT 1 FROM payments WHERE trx_id=? AND status='paid'"
                        + (" AND tg_id=?" if owner else ""),
                        (trx, owner) if owner else (trx,)).fetchone()
                    dep = c.execute(
                        "SELECT 1 FROM deposits WHERE trx_id=? AND status='approved'"
                        + (" AND tg_id=?" if owner else ""),
                        (trx, owner) if owner else (trx,)).fetchone()
                    verified = bool(pay or dep)
                out[trx] = {"verified": verified,
                            "removed": bool(row and int(row["removed"] or 0))}
            self.send_json({"ok": True, "status": out})
        finally:
            c.close()

    def api_sms_remove(self, body):
        """App-এর Remove বাটন: এই মেসেজ/TrxID আর কখনো verify হবে না।
        Header: X-SMS-Secret (মেম্বারের নিজের)। Server-এ এখনো না পৌঁছানো
        (queue-তে থাকা) মেসেজের জন্যও tombstone বসে যায়, পরে পাঠালেও
        verify হবে না। আগেই verify হয়ে গেলে টাকা ফেরত যাবে না।"""
        trx = clean_trx(body.get("trx_id", ""))
        if len(trx) < 6:
            return self.send_json({"ok": False, "error": "trx_id ঠিক নেই"})
        c = db()
        try:
            secret = self.headers.get("X-SMS-Secret") or body.get("secret", "")
            owner = self.sms_owner(c, secret)
            if owner is None:
                return self.send_json({"ok": False, "error": "Invalid secret"}, 401)
            amount = money(body.get("amount"))
            captured = now()
            try:
                sms_ms = int(body.get("sms_time") or 0)
            except (TypeError, ValueError):
                sms_ms = 0
            if sms_ms > 0:
                sms_sec = sms_ms // 1000 if sms_ms > 10_000_000_000 else sms_ms
                if sms_sec <= captured + 120:
                    captured = min(captured, sms_sec)
            c.execute("BEGIN IMMEDIATE")
            existing = c.execute(
                "SELECT * FROM sms_trx WHERE trx_id=? AND tg_id=?",
                (trx, owner)).fetchone()
            already = bool(existing and int(existing["used"] or 0)
                           and not int(existing["removed"] or 0))
            c.execute("INSERT OR IGNORE INTO sms_trx(trx_id,method,amount,sender,raw,created,tg_id,expires_at,removed) "
                      "VALUES(?,?,?,?,?,?,?,?,1)",
                      (trx, str(body.get("method", "")).lower(), amount,
                       "removed", "", captured, owner,
                       captured + SMS_EXPIRY_SECONDS))
            c.execute("UPDATE sms_trx SET removed=1 WHERE trx_id=? AND tg_id=?",
                      (trx, owner))
            c.commit()
            self.send_json({"ok": True, "removed": True,
                            "already_verified": already,
                            "msg": "মেসেজ remove হয়েছে — এই TrxID আর verify হবে না"
                                   + (" (আগেই verify হয়ে গেছে, টাকা ফেরত যাবে না)"
                                      if already else "")})
        finally:
            c.close()

    # ------------------------------------------------------------ admin
    def require_admin(self, c, body):
        u = self.auth_user(c, body)
        if not u or not is_admin(u["tg_id"]):
            self.send_json({"ok": False, "error": "শুধু এডমিনের জন্য"}, 403)
            return None
        return u

    def admin_dashboard(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            day = now() - now() % 86400
            stats = {
                "users": c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"],
                "total_balance": money(c.execute("SELECT COALESCE(SUM(balance),0) s FROM users").fetchone()["s"]),
                "today_deposit": money(c.execute(
                    "SELECT COALESCE(SUM(amount),0) s FROM deposits WHERE status='approved' AND created>=?",
                    (day,)).fetchone()["s"]),
                "pending_deposits": c.execute(
                    "SELECT COUNT(*) n FROM deposits WHERE status='pending'").fetchone()["n"],
                "today_collection": money(c.execute(
                    "SELECT COALESCE(SUM(amount),0) s FROM payments WHERE status='paid' AND paid_at>=?",
                    (day,)).fetchone()["s"]),
                "total_deposit": money(c.execute(
                    "SELECT COALESCE(SUM(amount),0) s FROM deposits WHERE status='approved'").fetchone()["s"]),
                "total_collection": money(c.execute(
                    "SELECT COALESCE(SUM(amount),0) s FROM payments WHERE status='paid'").fetchone()["s"]),
                "paid_plans": c.execute(
                    "SELECT COUNT(*) n FROM users WHERE plan!='free' AND plan_expires>?",
                    (now(),)).fetchone()["n"],
                "week": [money(c.execute(
                    "SELECT COALESCE(SUM(amount),0) s FROM deposits WHERE status='approved' "
                    "AND created>=? AND created<?", (day - i * 86400, day - (i - 1) * 86400)).fetchone()["s"])
                    for i in range(6, -1, -1)],
            }
            s = self.public_settings(c)
            s.update({k: setting(c, k) for k in
                      ("registration_on", "welcome_text", "live_channel",
                       "live_channel_on", "force_channel", "force_channel_link",
                       "force_join_on", "referral_on", "referral_percent",
                       "referral_fixed_amount", "referral_lifetime_on",
                       "referral_days",
                       "bot_username", "manual_deposit_on",
                       "welcome_photo_on", "welcome_photo_url",
                       "live_on_deposit", "live_on_plan", "live_on_member",
                       "live_on_payment", "effect_on", "panel_effect")})
            s["force_channels"] = force_channel_rows(c)
            _abk = decrypt_secret(setting(c, "admin_brand_key"))
            s["admin_brand_key_set"] = bool(_abk)
            s["admin_brand_key_last4"] = _abk[-4:] if _abk else ""
            s["welcome_photo_set"] = bool(setting(c, "welcome_photo_b64"))
            s["welcome_photo_ts"] = setting(c, "welcome_photo_ts", "0")
            # এডমিন ফর্মে আসল মানটাই দেখাবে (খালি = mini bot থেকে download)
            s["sms_app_url"] = setting(c, "sms_app_url")
            self.send_json({"ok": True, "stats": stats, "settings": s,
                            "db": {"path": DB_PATH, "on_volume": db_on_volume(),
                                   "volume_mount": VOLUME_MOUNT}})
        finally:
            c.close()

    def admin_users(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            q = f"%{body.get('q', '')}%"
            rows = [dict(r) for r in c.execute(
                "SELECT tg_id,name,username,balance,plan,plan_expires,banned,created FROM users "
                "WHERE tg_id LIKE ? OR name LIKE ? OR username LIKE ? ORDER BY created DESC LIMIT 100",
                (q, q, q))]
            self.send_json({"ok": True, "users": rows})
        finally:
            c.close()

    def admin_user_balance(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id, amount = str(body.get("tg_id", "")), money(body.get("amount"))
            if not c.execute("SELECT 1 FROM users WHERE tg_id=?", (tg_id,)).fetchone() or amount == 0:
                return self.send_json({"ok": False, "error": "ইউজার/পরিমাণ ঠিক নেই"})
            c.execute("BEGIN IMMEDIATE")
            credit(c, tg_id, amount, "admin", "এডমিন ব্যালেন্স বদল")
            c.commit()
            tg_pretty(tg_id,
                      f"{pe('🔔')} <b>ব্যালেন্স আপডেট</b>\n{DIVIDER}\n"
                      f"{pe('💵')} <b>পরিমাণ:</b> <code>৳{amount:.2f}</code>\n"
                      f"{pe('📌')} এডমিন আপনার ব্যালেন্স বদল করেছেন।")
            self.send_json({"ok": True, "msg": "ব্যালেন্স বদল হয়েছে"})
        finally:
            c.close()

    def admin_user_ban(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id = str(body.get("tg_id", ""))
            if is_admin(tg_id):
                return self.send_json({"ok": False, "error": "এডমিনকে ব্যান করা যাবে না"})
            c.execute("UPDATE users SET banned=CASE banned WHEN 1 THEN 0 ELSE 1 END WHERE tg_id=?",
                      (tg_id,))
            c.commit()
            self.send_json({"ok": True, "msg": "হয়ে গেছে"})
        finally:
            c.close()

    def admin_user_delete(self, body):
        """ইউজার + তার সব ডিপোজিট/পেমেন্ট/লেনদেন মুছে যাবে। এডমিন মোছা যাবে না।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id = str(body.get("tg_id", ""))
            if is_admin(tg_id):
                return self.send_json({"ok": False, "error": "এডমিনকে ডিলিট করা যাবে না"})
            if not c.execute("SELECT 1 FROM users WHERE tg_id=?", (tg_id,)).fetchone():
                return self.send_json({"ok": False, "error": "ইউজার পাওয়া যায়নি"})
            c.execute("BEGIN IMMEDIATE")
            for tbl in ("transactions", "deposits", "payments", "sms_trx"):
                c.execute(f"DELETE FROM {tbl} WHERE tg_id=?", (tg_id,))
            c.execute("DELETE FROM users WHERE tg_id=?", (tg_id,))
            c.commit()
            self.send_json({"ok": True, "msg": "ইউজার ডিলিট হয়েছে"})
        finally:
            c.close()

    def admin_user_detail(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            u = c.execute("SELECT * FROM users WHERE tg_id=?",
                          (str(body.get("tg_id", "")),)).fetchone()
            if not u:
                return self.send_json({"ok": False, "error": "ইউজার পাওয়া যায়নি"})
            d = dict(u)
            d.pop("sms_secret", None)
            # Binance API key/secret এডমিনকেও দেখানো হবে না
            d["binance_api_set"] = bool((d.pop("binance_api_key", "") or "").strip()
                                        and (d.pop("binance_api_secret", "") or "").strip())
            d["numbers"] = parse_numbers(u["numbers_json"], u)
            d["plan_active"] = plan_active(u)
            d["is_admin"] = is_admin(u["tg_id"])
            d["deposits"] = [dict(r) for r in c.execute(
                "SELECT * FROM deposits WHERE tg_id=? ORDER BY id DESC LIMIT 10", (u["tg_id"],))]
            d["transactions"] = [dict(r) for r in c.execute(
                "SELECT * FROM transactions WHERE tg_id=? ORDER BY id DESC LIMIT 10", (u["tg_id"],))]
            self.send_json({"ok": True, "user": d, "plans": get_plans(c)})
        finally:
            c.close()

    def admin_user_update(self, body):
        """নাম/ব্র্যান্ড/ব্যালেন্স (সরাসরি বসানো) — full control।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id = str(body.get("tg_id", ""))
            u = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
            if not u:
                return self.send_json({"ok": False, "error": "ইউজার পাওয়া যায়নি"})
            c.execute("BEGIN IMMEDIATE")
            if "name" in body:
                c.execute("UPDATE users SET name=? WHERE tg_id=?",
                          (str(body["name"])[:80], tg_id))
            if "brand_name" in body:
                c.execute("UPDATE users SET brand_name=? WHERE tg_id=?",
                          (str(body["brand_name"])[:60], tg_id))
            if body.get("balance") not in (None, ""):
                new_bal = money(body["balance"])
                diff = money(new_bal - money(u["balance"]))
                c.execute("UPDATE users SET balance=? WHERE tg_id=?", (new_bal, tg_id))
                if diff:
                    c.execute("INSERT INTO transactions(tg_id,type,amount,note,created) "
                              "VALUES(?,?,?,?,?)",
                              (tg_id, "admin", diff, "এডমিন ব্যালেন্স বসিয়েছেন", now()))
            c.commit()
            self.send_json({"ok": True, "msg": "ইউজার আপডেট হয়েছে"})
        finally:
            c.close()

    def admin_user_plan(self, body):
        """এডমিন ফ্রিতে যেকোনো প্ল্যান দিতে/সরাতে পারবে (দিনসহ)।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id = str(body.get("tg_id", ""))
            slug = str(body.get("plan", "free")).lower()
            days = int(body.get("days") or 0)
            u = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
            plan = plan_row(c, slug)
            if not u or not plan:
                return self.send_json({"ok": False, "error": "ইউজার/প্ল্যান পাওয়া যায়নি"})
            use_days = days if days > 0 else int(plan["days"] or 0)
            if use_days > 0:
                base = u["plan_expires"] if u["plan"] == slug else now()
                expires = max(now(), base) + use_days * 86400
            else:
                expires = 0
            c.execute("UPDATE users SET plan=?, plan_expires=?, plan_used=0, "
                      "plan_used_key=? WHERE tg_id=?",
                      (slug, expires, f"{slug}:{expires}", tg_id))
            c.commit()
            tg_pretty(tg_id,
                      f"{pe('👑')} <b>প্ল্যান চালু হয়েছে!</b>\n{DIVIDER}\n"
                      f"{pe('💎')} <b>প্ল্যান:</b> {hesc(plan['name'])}\n"
                      f"{pe('✅')} এডমিন আপনাকে এই প্ল্যান দিয়েছেন।")
            self.send_json({"ok": True, "msg": f"{plan['name']} প্ল্যান দেওয়া হয়েছে"})
        finally:
            c.close()

    def admin_user_brand_regen(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            tg_id = str(body.get("tg_id", ""))
            if not c.execute("SELECT 1 FROM users WHERE tg_id=?", (tg_id,)).fetchone():
                return self.send_json({"ok": False, "error": "ইউজার পাওয়া যায়নি"})
            c.execute("UPDATE users SET brand_key=? WHERE tg_id=?",
                      (secrets.token_hex(20), tg_id))
            c.commit()
            self.send_json({"ok": True, "msg": "নতুন Brand Key তৈরি, পুরনোটা বন্ধ"})
        finally:
            c.close()

    def admin_plans(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            rows = get_plans(c)
            for r in rows:
                r["users"] = c.execute(
                    "SELECT COUNT(*) n FROM users WHERE plan=? AND (plan='free' OR plan_expires>?)",
                    (r["slug"], now())).fetchone()["n"]
            self.send_json({"ok": True, "plans": rows})
        finally:
            c.close()

    def admin_plan_save(self, body):
        """নিজে প্ল্যান তৈরি/এডিট: নাম, মাসিক/বার্ষিক দাম, সুবিধা, চালু/বন্ধ।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            name = str(body.get("name", "")).strip()[:60]
            if not name:
                return self.send_json({"ok": False, "error": "প্ল্যানের নাম লিখুন"})
            pm, py = money(body.get("price_month")), money(body.get("price_year"))
            if pm < 0 or py < 0:
                return self.send_json({"ok": False, "error": "দাম ঠিক নেই"})
            # FREE নাকি PAID button; পুরনো form-এ না এলে দাম দেখে ঠিক হবে
            if "is_paid" in body:
                is_paid = 1 if str(body.get("is_paid")) in ("1", "true", "True", "paid") else 0
            else:
                is_paid = 1 if pm > 0 or py > 0 else 0
            if not is_paid:
                pm = py = 0
            elif pm <= 0:
                return self.send_json({"ok": False, "error": "PAID প্ল্যানের দাম লিখুন"})
            if not py:
                py = pm
            try:
                txn_limit = max(0, int(body.get("txn_limit") or 0))
                days = max(0, int(body.get("days") if body.get("days") not in (None, "") else 30))
            except (TypeError, ValueError):
                return self.send_json({"ok": False, "error": "লিমিট/দিন সংখ্যায় লিখুন"})
            note = str(body.get("note", ""))[:200]
            features = str(body.get("features", ""))[:1000]
            active = 1 if str(body.get("active", "1")) in ("1", "true", "True") else 0
            sort = int(body.get("sort") or 0)
            pid = body.get("id")
            c.execute("BEGIN IMMEDIATE")
            if pid:
                cur = c.execute(
                    "UPDATE plans SET name=?, price_month=?, price_year=?, features=?, "
                    "active=?, sort=?, is_paid=?, txn_limit=?, days=?, note=? WHERE id=?",
                    (name, pm, py, features, active, sort, is_paid, txn_limit,
                     days, note, pid))
                if cur.rowcount != 1:
                    c.rollback()
                    return self.send_json({"ok": False, "error": "প্ল্যান পাওয়া যায়নি"})
                msg = "প্ল্যান আপডেট হয়েছে"
            else:
                slug = re.sub(r"[^a-z0-9_-]", "", str(body.get("slug", "")).lower())[:30]
                if not slug:
                    slug = "plan_" + secrets.token_hex(3)
                if plan_row(c, slug):
                    c.rollback()
                    return self.send_json({"ok": False, "error": "এই slug-এর প্ল্যান আগেই আছে"})
                if not sort:
                    sort = (c.execute("SELECT COALESCE(MAX(sort),0) m FROM plans")
                            .fetchone()["m"] or 0) + 1
                c.execute("INSERT INTO plans(slug,name,price_month,price_year,features,"
                          "sort,active,created,is_paid,txn_limit,days,note) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          (slug, name, pm, py, features, sort, active, now(),
                           is_paid, txn_limit, days, note))
                msg = "নতুন প্ল্যান তৈরি হয়েছে"
            c.commit()
            self.send_json({"ok": True, "msg": msg})
        finally:
            c.close()

    def admin_plan_delete(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            plan = c.execute("SELECT * FROM plans WHERE id=?",
                             (body.get("id"),)).fetchone()
            if not plan:
                return self.send_json({"ok": False, "error": "প্ল্যান পাওয়া যায়নি"})
            if plan["slug"] == "free":
                return self.send_json({"ok": False, "error": "ফ্রি প্ল্যান ডিলিট করা যাবে না"})
            c.execute("BEGIN IMMEDIATE")
            # ওই প্ল্যানের ইউজাররা ফ্রিতে চলে যাবে, ব্যালেন্স বদলাবে না
            c.execute("UPDATE users SET plan='free', plan_expires=0, plan_used=0, "
                      "plan_used_key='' WHERE plan=?", (plan["slug"],))
            c.execute("DELETE FROM plans WHERE id=?", (plan["id"],))
            c.commit()
            self.send_json({"ok": True,
                            "msg": "প্ল্যান ডিলিট হয়েছে, ওই প্ল্যানের ইউজাররা ফ্রিতে গেছে"})
        finally:
            c.close()

    def admin_deposits(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            rows = [dict(r) for r in c.execute(
                "SELECT d.*, u.name, u.username FROM deposits d LEFT JOIN users u ON u.tg_id=d.tg_id "
                "ORDER BY (d.status='pending') DESC, d.id DESC LIMIT 100")]
            self.send_json({"ok": True, "deposits": rows})
        finally:
            c.close()

    def admin_deposit_decide(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            dep = c.execute("SELECT * FROM deposits WHERE id=?", (body.get("id"),)).fetchone()
            if not dep or dep["status"] != "pending":
                return self.send_json({"ok": False, "error": "এই ডিপোজিট আগেই সিদ্ধান্ত হয়েছে"})
            # Binance UID/BEP20 প্রমাণ: এডমিন approve করলে একবারই credit
            if body.get("action") == "approve" \
                    and setting(c, "manual_deposit_on", "1") != "1":
                return self.send_json({"ok": False, "error":
                    "ম্যানুয়াল ডিপোজিট বন্ধ আছে — শুধু অটো যাচাই হবে। "
                    "চালু করতে সেটিংসে ম্যানুয়াল ডিপোজিট ON করুন।"})
            if body.get("action") == "approve":
                # SMS ৫ মিনিট পার/remove হলে এডমিনও আর verify করতে পারবে না
                # (SMS-ই আসেনি এমন manual ডিপোজিটে এই বাধা নেই)
                blocked = "" if dep["method"] == "binance" else \
                    sms_blocked_reason(c, dep["trx_id"], dep["tg_id"])
                if blocked:
                    return self.send_json({"ok": False, "status": blocked,
                                           "error": SMS_REMOVED_MSG if blocked == "removed"
                                                    else SMS_EXPIRED_MSG})
            c.execute("BEGIN IMMEDIATE")
            if body.get("action") == "approve":
                ok = approve_deposit(c, dep)
                msg = "অনুমোদন হয়েছে, ব্যালেন্স যোগ হয়েছে" if ok else "আগেই যোগ হয়েছে"
                note = (f"{pe('✅')} <b>ডিপোজিট অনুমোদন হয়েছে!</b>\n{DIVIDER}\n"
                        f"{pe('💵')} <b>পরিমাণ:</b> <code>৳{money(dep['amount']):.2f}</code>\n"
                        f"{pe('💰')} টাকাটা আপনার ব্যালেন্সে যোগ হয়েছে।")
            else:
                c.execute("UPDATE deposits SET status='rejected' WHERE id=? AND status='pending'",
                          (dep["id"],))
                msg = "বাতিল হয়েছে"
                note = (f"{pe('❌')} <b>ডিপোজিট বাতিল হয়েছে</b>\n{DIVIDER}\n"
                        f"{pe('💵')} <b>পরিমাণ:</b> <code>৳{money(dep['amount']):.2f}</code>\n"
                        f"{pe('📌')} সমস্যা হলে এডমিনের সঙ্গে যোগাযোগ করুন।")
            c.commit()
            if body.get("action") == "approve":
                live_notify(c, live_card("✅", "ডিপোজিট অনুমোদন হয়েছে", [
                    ("💵", "পরিমাণ", f"৳{money(dep['amount']):.2f}"),
                    ("💰", "অবস্থা", "ব্যালেন্সে যোগ হয়েছে"),
                ]), "deposit")
            tg_pretty(dep["tg_id"], note)
            self.send_json({"ok": True, "msg": msg})
        finally:
            c.close()

    # ডিলিট মানে শুধু history থেকে সরানো — কারো ব্যালেন্স বদলাবে না।
    def admin_deposit_delete(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            cur = c.execute("DELETE FROM deposits WHERE id=?", (body.get("id"),))
            c.commit()
            if cur.rowcount != 1:
                return self.send_json({"ok": False, "error": "ডিপোজিট পাওয়া যায়নি"})
            self.send_json({"ok": True, "msg": "ডিপোজিট ডিলিট হয়েছে (ব্যালেন্স বদলায়নি)"})
        finally:
            c.close()

    def admin_payments(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            rows = [dict(r) for r in c.execute(
                "SELECT p.*, u.name, u.username FROM payments p "
                "LEFT JOIN users u ON u.tg_id=p.tg_id ORDER BY p.created DESC LIMIT 100")]
            self.send_json({"ok": True, "payments": rows})
        finally:
            c.close()

    def admin_payment_delete(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            cur = c.execute("DELETE FROM payments WHERE id=?", (str(body.get("id", "")),))
            c.commit()
            if cur.rowcount != 1:
                return self.send_json({"ok": False, "error": "পেমেন্ট পাওয়া যায়নি"})
            self.send_json({"ok": True, "msg": "পেমেন্ট ডিলিট হয়েছে (ব্যালেন্স বদলায়নি)"})
        finally:
            c.close()

    def admin_transactions(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            rows = [dict(r) for r in c.execute(
                "SELECT t.*, u.name, u.username FROM transactions t "
                "LEFT JOIN users u ON u.tg_id=t.tg_id ORDER BY t.id DESC LIMIT 100")]
            self.send_json({"ok": True, "transactions": rows})
        finally:
            c.close()

    def admin_transaction_delete(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            cur = c.execute("DELETE FROM transactions WHERE id=?", (body.get("id"),))
            c.commit()
            if cur.rowcount != 1:
                return self.send_json({"ok": False, "error": "লেনদেন পাওয়া যায়নি"})
            self.send_json({"ok": True, "msg": "লেনদেন ডিলিট হয়েছে (ব্যালেন্স বদলায়নি)"})
        finally:
            c.close()

    def admin_settings_save(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            allowed = {"site_name", "min_deposit", "autopay_on", "registration_on",
                       "deposit_fee_on", "deposit_fee_percent"} | \
                      {m + "_number" for m in METHODS} | {m + "_on" for m in METHODS} | {
                       "binance_on", "binance_number", "binance_rate",
                       "binance_uid", "binance_bep20", "binance_trc20",
                       "binance_erc20", "binance_polygon",
                       "binance_arbitrum", "binance_solana",
                       "maintenance", "plan_pro_month", "plan_pro_year",
                       "plan_premium_month", "plan_premium_year", "welcome_text",
                       "sms_app_url", "live_channel", "live_channel_on",
                       "force_channel", "force_channel_link", "force_join_on",
                       "referral_on", "referral_percent", "bot_username",
                       "referral_fixed_amount", "referral_lifetime_on",
                       "referral_days",
                       "manual_deposit_on", "welcome_photo_on",
                       "welcome_photo_url", "live_on_deposit", "live_on_plan",
                       "live_on_member", "live_on_payment", "effect_on",
                       "panel_effect"}
            for k, v in (body.get("settings") or {}).items():
                if k in allowed:
                    v = str(v).strip()
                    if k in ("live_channel", "force_channel"):
                        v = channel_norm(v)
                    if k == "bot_username":
                        v = v.lstrip("@")[:60]
                    if k in ("referral_percent", "referral_fixed_amount",
                             "referral_days"):
                        v = str(money(v))
                        if k == "referral_percent" and money(v) > 100:
                            return self.send_json({"ok": False, "error":
                                "রেফার commission 100%-এর বেশি হবে না"})
                    if k == "referral_lifetime_on" or k == "deposit_fee_on" \
                            or k.endswith("_on"):
                        v = "1" if v == "1" else "0"
                    if k == "deposit_fee_percent":
                        if money(v) < 0 or money(v) > 100:
                            return self.send_json({"ok": False, "error":
                                "ডিপোজিট ফি 0–100%-এর মধ্যে হতে হবে"})
                        v = str(money(v))
                    if k == "panel_effect" and v not in PANEL_EFFECTS:
                        v = "glow"
                    if k == "welcome_photo_url" and v \
                            and not v.startswith("https://"):
                        return self.send_json({"ok": False, "error":
                            "Welcome pic লিংক https:// দিয়ে শুরু হতে হবে, "
                            "অথবা ছবি upload করুন।"})
                    if k == "sms_app_url":
                        # লিংক বাধ্যতামূলক না: খালি বা নিজের download পথ হলে
                        # খালি হিসেবেই সেভ হবে (App mini bot/chat থেকেই যাবে)
                        if v.startswith(("/download/", "download/")) or \
                                v.endswith("/download/app.apk"):
                            v = ""
                        elif v and not v.startswith(("https://", "http://")):
                            return self.send_json({"ok": False,
                                                   "error": "SMS App লিংক খালি রাখুন, অথবা https:// দিয়ে শুরু লিংক দিন"})
                    set_setting(c, k, v[:500] if k == "sms_app_url" else v[:300])
            # পুরনো এক-চ্যানেল ঘর থেকে সেভ এলে তালিকাতেও যোগ হবে
            _legacy = channel_norm((body.get("settings") or {}).get("force_channel", ""))
            if _legacy:
                c.execute("INSERT OR IGNORE INTO force_channels"
                          "(channel,link,title,active,sort,created) VALUES(?,?,?,?,1,?)",
                          (_legacy,
                           str((body.get("settings") or {}).get(
                               "force_channel_link", "")).strip(),
                           _legacy, 1, now()))
                sync_legacy_force_channel(c)
            c.commit()
            self.send_json({"ok": True, "msg": "সেটিংস সেভ হয়েছে"})
        finally:
            c.close()

    def admin_welcome_photo(self, body):
        """Welcome pic upload/remove (শুধু এডমিন)। ছবি database-এ থাকে,
        /img/welcome থেকে Telegram নেয় — redeploy-এও থেকে যাবে।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            if body.get("clear"):
                set_setting(c, "welcome_photo_b64", "")
                set_setting(c, "welcome_photo_ts", str(now()))
                c.commit()
                return self.send_json({"ok": True, "msg": "Welcome pic সরানো হয়েছে"})
            raw = str(body.get("data_b64", ""))
            if "," in raw[:64]:
                raw = raw.split(",", 1)[1]
            try:
                data = base64.b64decode(raw, validate=True)
            except Exception:
                return self.send_json({"ok": False, "error": "ছবিটা পড়া যায়নি, আবার চেষ্টা করুন"})
            if not data or len(data) > 2500000:
                return self.send_json({"ok": False, "error":
                    "ছবি ২.৫ MB-এর মধ্যে হতে হবে"})
            if data[:3] == b"\xff\xd8\xff":
                ctype = "image/jpeg"
            elif data[:8] == b"\x89PNG\r\n\x1a\n":
                ctype = "image/png"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ctype = "image/webp"
            else:
                return self.send_json({"ok": False, "error":
                    "শুধু JPG/PNG/WEBP ছবি দেওয়া যাবে"})
            set_setting(c, "welcome_photo_b64", base64.b64encode(data).decode())
            set_setting(c, "welcome_photo_type", ctype)
            set_setting(c, "welcome_photo_ts", str(now()))
            set_setting(c, "welcome_photo_on", "1")
            c.commit()
            self.send_json({"ok": True, "msg": "Welcome pic সেভ হয়েছে — বটে /start দিলেই দেখা যাবে"})
        finally:
            c.close()

    def admin_live_test(self, body):
        """লাইভ/অর্ডার চ্যানেলে টেস্ট মেসেজ — বট admin কিনা যাচাই।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            ch = channel_norm(setting(c, "live_channel"))
            if not ch:
                return self.send_json({"ok": False, "error":
                    "আগে লাইভ চ্যানেল বসিয়ে সেভ করুন"})
            r = tg_pretty(ch, live_card("📢", "QuickPay লাইভ চ্যানেল টেস্ট", [
                ("✅", "অবস্থা", "চ্যানেল ঠিকমতো যুক্ত আছে"),
                ("🔔", "", "ডিপোজিট, প্ল্যান কেনা, পেমেন্ট যাচাই আর "
                            "নতুন মেম্বারের খবর এখানে আসবে"),
            ]))
            if r and r.get("ok"):
                self.send_json({"ok": True, "msg": "টেস্ট মেসেজ চ্যানেলে গেছে"})
            else:
                self.send_json({"ok": False, "error":
                    "টেস্ট মেসেজ যায়নি — বটকে ওই চ্যানেলের admin বানান, "
                    "চ্যানেলের নাম/ID ঠিক আছে কিনা দেখুন।"})
        finally:
            c.close()

    def admin_force_channel_save(self, body):
        """একটা করে চ্যানেল যোগ/বদল — যত খুশি চ্যানেল রাখা যাবে।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            ch = channel_norm(body.get("channel", ""))
            link = str(body.get("link", "")).strip()
            title = str(body.get("title", "")).strip()[:80] or ch
            if not ch or not (ch.startswith("@") or ch.startswith("-100")):
                return self.send_json({"ok": False, "error":
                    "চ্যানেল ঠিক নেই — @username বা -100 দিয়ে শুরু ID বসান"})
            if link and not link.startswith("https://"):
                return self.send_json({"ok": False, "error":
                    "জয়েন লিংক https:// দিয়ে শুরু হতে হবে"})
            cid = body.get("id")
            active = 1 if body.get("active", True) else 0
            try:
                if cid:
                    cur = c.execute(
                        "UPDATE force_channels SET channel=?,link=?,title=?,active=? "
                        "WHERE id=?", (ch, link, title, active, cid))
                    if cur.rowcount != 1:
                        return self.send_json({"ok": False, "error": "চ্যানেল পাওয়া যায়নি"})
                else:
                    sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 s "
                                     "FROM force_channels").fetchone()["s"]
                    c.execute("INSERT INTO force_channels"
                              "(channel,link,title,active,sort,created) "
                              "VALUES(?,?,?,?,?,?)",
                              (ch, link, title, active, sort, now()))
            except Exception:
                return self.send_json({"ok": False, "error":
                    "এই চ্যানেল আগেই যোগ করা আছে"})
            sync_legacy_force_channel(c)
            c.commit()
            self.send_json({"ok": True, "msg": "চ্যানেল সেভ হয়েছে",
                            "force_channels": force_channel_rows(c)})
        finally:
            c.close()

    def admin_force_channel_delete(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            cur = c.execute("DELETE FROM force_channels WHERE id=?",
                            (body.get("id"),))
            sync_legacy_force_channel(c)
            c.commit()
            if cur.rowcount != 1:
                return self.send_json({"ok": False, "error": "চ্যানেল পাওয়া যায়নি"})
            self.send_json({"ok": True, "msg": "চ্যানেল ডিলিট হয়েছে",
                            "force_channels": force_channel_rows(c)})
        finally:
            c.close()

    def admin_force_channel_toggle(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            cur = c.execute(
                "UPDATE force_channels SET active=CASE active WHEN 1 THEN 0 ELSE 1 END "
                "WHERE id=?", (body.get("id"),))
            sync_legacy_force_channel(c)
            c.commit()
            if cur.rowcount != 1:
                return self.send_json({"ok": False, "error": "চ্যানেল পাওয়া যায়নি"})
            self.send_json({"ok": True, "msg": "চ্যানেল ON/OFF হয়েছে",
                            "force_channels": force_channel_rows(c)})
        finally:
            c.close()

    def admin_brand_key(self, body):
        """এডমিনের Auto Deposit Brand Key: বসানোর আগে server-এ যাচাই,
        ভুল Key (SMS Secret/পুরনো) সেভ হবে না। Key encrypted থাকে,
        panel-এ পুরোটা আর দেখানো হয় না।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            raw = str(body.get("brand_key", "")).strip()
            if body.get("clear"):
                set_setting(c, "admin_brand_key", "")
                c.commit()
                return self.send_json({"ok": True, "msg": "Brand Key সরানো হয়েছে"})
            if not raw:
                saved = decrypt_secret(setting(c, "admin_brand_key"))
                if not saved:
                    return self.send_json({"ok": False, "error":
                        "আগে Brand Key বসিয়ে সেভ করুন"})
                raw = saved
            key = self.clean_brand_key(raw)
            row = c.execute("SELECT * FROM users WHERE brand_key=? AND banned=0",
                            (key,)).fetchone()
            if not row:
                sms = c.execute("SELECT 1 FROM users WHERE sms_secret=?",
                                (key,)).fetchone()
                return self.send_json({"ok": False, "error":
                    "এটা SMS Secret Key, Brand Key না — প্রোফাইল/API পেজ "
                    "থেকে Brand Key কপি করে বসান" if sms else
                    "Brand Key মিলছে না — প্রোফাইল/API পেজ থেকে Brand Key "
                    "আবার কপি করে বসান"})
            set_setting(c, "admin_brand_key", encrypt_secret(key))
            c.commit()
            self.send_json({"ok": True,
                            "msg": "যাচাই হয়েছে — Brand Key ঠিক আছে, সেভ হয়েছে",
                            "last4": key[-4:]})
        finally:
            c.close()

    def admin_force_join_test(self, body):
        """সব চালু ফোর্স জয়েন চ্যানেল টেস্ট: বট প্রতিটার জয়েন যাচাই
        করতে পারছে কিনা। না পারলে ওই চ্যানেল কাউকে আটকাবে না।"""
        c = db()
        try:
            u = self.require_admin(c, body)
            if not u:
                return
            rows = force_channel_rows(c, active_only=True)
            if not rows:
                return self.send_json({"ok": False, "error":
                    "আগে অন্তত একটা জয়েন চ্যানেল যোগ করুন"})
            if setting(c, "force_join_on") != "1":
                return self.send_json({"ok": False, "error":
                    "ফোর্স জয়েন বন্ধ আছে — চালু করে সেভ করুন, তারপর টেস্ট করুন"})
            bad = []
            for row in rows:
                r = tg_api("getChatMember", {"chat_id": row["channel"],
                                             "user_id": int(u["tg_id"])})
                if not r or not r.get("ok"):
                    bad.append(row["channel"])
            if not bad:
                self.send_json({"ok": True, "msg":
                    f"ঠিক আছে — {len(rows)}টা চ্যানেলেরই জয়েন যাচাই হচ্ছে। "
                    "কেউ কোনো চ্যানেল ছাড়লে আবার জয়েন করতে বলবে।"})
            else:
                self.send_json({"ok": False, "error":
                    "যাচাই করা যাচ্ছে না: " + ", ".join(bad) +
                    " — বটকে ওই চ্যানেলের admin বানান, নাম/ID ঠিক আছে "
                    "কিনা দেখুন। বট admin না হলে ওই চ্যানেল কাজ করবে না।"})
        finally:
            c.close()

    def admin_db_backup(self, body):
        """Database backup (শুধু এডমিন): volume যোগ করার আগে নামিয়ে রাখলে
        পরে restore করে Secret Keyসহ সব data ফেরত পাওয়া যাবে।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
        with open(DB_PATH, "rb") as f:
            data = f.read()
        self.send_json({"ok": True, "filename": "autopay-backup.db",
                        "size": len(data),
                        "data_b64": base64.b64encode(data).decode()})

    def admin_db_restore(self, body):
        """Backup restore (শুধু এডমিন): যাচাই করে database বদলে দেবে।"""
        c = db()
        try:
            if not self.require_admin(c, body):
                return
        finally:
            c.close()
        try:
            data = base64.b64decode(str(body.get("data_b64", "")), validate=True)
        except Exception:
            return self.send_json({"ok": False, "error": "Backup ফাইল ঠিক নেই"})
        if len(data) < 100 or not data.startswith(b"SQLite format 3\x00"):
            return self.send_json({"ok": False, "error": "এটা database backup ফাইল না"})
        tmp = DB_PATH + ".restore-tmp"
        os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(data)
        try:
            chk = sqlite3.connect(tmp)
            tables = {r[0] for r in chk.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            chk.close()
            if not {"users", "settings", "plans"} <= tables:
                os.remove(tmp)
                return self.send_json({"ok": False, "error": "Backup-এ দরকারি table নেই"})
        except Exception:
            if os.path.isfile(tmp):
                os.remove(tmp)
            return self.send_json({"ok": False, "error": "Backup ফাইল নষ্ট"})
        os.replace(tmp, DB_PATH)
        for suffix in ("-wal", "-shm"):
            if os.path.isfile(DB_PATH + suffix):
                os.remove(DB_PATH + suffix)
        init_db()
        self.send_json({"ok": True,
                        "msg": "Backup restore হয়েছে — আগের সব data ফিরে এসেছে"})

    def admin_broadcast(self, body):
        c = db()
        try:
            if not self.require_admin(c, body):
                return
            text = str(body.get("text", "")).strip()
            if not text:
                return self.send_json({"ok": False, "error": "মেসেজ লিখুন"})
            ids = [r["tg_id"] for r in c.execute(
                "SELECT tg_id FROM users WHERE banned=0 LIMIT 500")]
        finally:
            c.close()

        def send_all():
            for tid in ids:
                tg_pretty(tid, f"{pe('📢')} <b>QuickPay ঘোষণা</b>\n"
                               f"{DIVIDER}\n{pe_wrap_plain(text)}")
                time.sleep(0.05)
        threading.Thread(target=send_all, daemon=True).start()
        self.send_json({"ok": True, "msg": f"{len(ids)} জনকে পাঠানো হচ্ছে"})


def main():
    init_db()
    threading.Thread(target=setup_bot, daemon=True).start()
    print(f"QuickPay চলছে port {PORT}, db {DB_PATH}, demo={ALLOW_DEMO}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
