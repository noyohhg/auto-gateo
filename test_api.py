#!/usr/bin/env python3
"""Local test: server চালু করে API create/verify, double credit, admin gate যাচাই।"""
import json
import pathlib
import os
import subprocess
import sys
import time
import urllib.request

PORT = "18099"
BASE = f"http://127.0.0.1:{PORT}"
env = dict(os.environ, ALLOW_DEMO="1", ADMIN_IDS="111",
           SECRET_KEY="testsecret12345678901234567890",
           DB_PATH="/tmp/autopay-test.db", PORT=PORT)
for f in ("/tmp/autopay-test.db", "/tmp/autopay-test.db-wal", "/tmp/autopay-test.db-shm"):
    if os.path.exists(f):
        os.remove(f)
proc = subprocess.Popen([sys.executable, "server.py"], env=env,
                        cwd=os.path.dirname(os.path.abspath(__file__)))


def call(path, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def demo(uid):
    return {"X-Demo-User": str(uid)}


try:
    for _ in range(50):
        try:
            urllib.request.urlopen(BASE + "/health", timeout=2)
            break
        except Exception:
            time.sleep(0.1)

    # মেম্বার + এডমিন তৈরি
    _, me = call("/api/me", headers=demo(222))
    assert me["ok"] and me["user"]["balance"] == 0, me
    brand = me["user"]["brand_key"]
    _, admin = call("/api/me", headers=demo(111))
    assert admin["user"]["is_admin"], admin

    # admin gate: সাধারণ ইউজার এডমিন API পাবে না
    code, r = call("/api/admin/dashboard", headers=demo(222))
    assert code == 403, (code, r)
    code, r = call("/api/admin/dashboard", headers=demo(111))
    assert code == 200 and r["ok"], (code, r)
    print("✅ admin gate ঠিক আছে")

    # এডমিন নিজের বিকাশ নম্বর বসালেন (না বসালে ডিপোজিট list-এ দেখাবে না)
    code, r = call("/api/admin/settings/save",
                   {"settings": {"bkash_number": "01711111111",
                                 "nagad_number": "01722222222",
                                 "rocket_number": "01733333333"}}, demo(111))
    assert r["ok"], r
    # ডিপোজিট: SMS আগে এলে auto approve, একবারই credit
    import hashlib
    sms_secret = hashlib.sha256(b"sms:testsecret12345678901234567890").hexdigest()[:40]
    code, r = call("/api/sms", {"trx_id": "TRXTEST001", "amount": 500, "method": "bkash"},
                   {"X-SMS-Secret": sms_secret})
    assert r["ok"], r
    code, r = call("/api/deposit/create",
                   {"method": "bkash", "amount": 500, "trx_id": "TRXTEST001"}, demo(222))
    assert r["ok"] and r["auto_approved"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 500, me["user"]
    # একই TrxID আবার — বন্ধ
    code, r = call("/api/deposit/create",
                   {"method": "bkash", "amount": 500, "trx_id": "TRXTEST001"}, demo(222))
    assert not r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 500, me["user"]
    print("✅ ডিপোজিট auto approve + double credit বন্ধ")

    # প্ল্যান কেনা: balance কাটবে
    code, r = call("/api/plan/buy", {"plan": "pro", "cycle": "month"}, demo(222))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 201 and me["user"]["plan"] == "pro", me["user"]
    # ব্যালেন্স কম হলে কিনতে পারবে না
    code, r = call("/api/plan/buy", {"plan": "premium", "cycle": "year"}, demo(222))
    assert not r["ok"], r
    print("✅ প্ল্যান কেনা + ব্যালেন্স যাচাই")

    # Payment API: create → SMS → verify paid, আবার verify-তে double credit না
    code, r = call("/api/payment/create", {"amount": 100, "method": "bkash"},
                   {"BRAND-KEY": brand})
    assert r["ok"] and r["payment_id"], r
    pid = r["payment_id"]
    code, r = call("/api/payment/verify", {"payment_id": pid, "trx_id": "TRXPAY0001"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "pending", r
    call("/api/sms", {"trx_id": "TRXPAY0001", "amount": 100, "method": "bkash"},
         {"X-SMS-Secret": sms_secret})
    code, r = call("/api/payment/verify", {"payment_id": pid, "trx_id": "TRXPAY0001"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "paid", r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 301, me["user"]
    code, r = call("/api/payment/verify", {"payment_id": pid, "trx_id": "TRXPAY0001"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "paid", r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 301, me["user"]
    # ভুল Brand Key
    code, r = call("/api/payment/create", {"amount": 10}, {"BRAND-KEY": "wrong"})
    assert code == 401 and "Brand Key" in r["error"], (code, r)
    # Key যাচাই endpoint: ঠিক Key চলবে, ভুল চলবে না
    code, r = call("/api/payment/key-check", {}, {"BRAND-KEY": brand})
    assert code == 200 and r["ok"], (code, r)
    code, r = call("/api/payment/key-check", {}, {"BRAND-KEY": "wrong"})
    assert code == 401 and not r["ok"], (code, r)
    # SMS Secret Key বসালে আলাদা করে বলবে, create-ও হবে না
    code, r = call("/api/payment/create", {"amount": 10, "method": "bkash"},
                   {"BRAND-KEY": sms_secret})
    assert code == 401 and "SMS Secret" in r["error"], (code, r)
    # label/space মিশিয়ে পেস্ট করা Key-ও চলবে; body/Authorization-ও চলবে
    code, r = call("/api/payment/create", {"amount": 10, "method": "bkash"},
                   {"BRAND-KEY": "Brand Key: " + brand + " "})
    assert r["ok"] and r["payment_id"], (code, r)
    code, r = call("/api/payment/key-check", {"brand_key": brand})
    assert code == 200 and r["ok"], (code, r)
    code, r = call("/api/payment/key-check", {},
                   {"Authorization": "Bearer " + brand})
    assert code == 200 and r["ok"], (code, r)
    print("✅ Brand Key যাচাই + SMS Secret ভুল ধরা + পেস্ট করা Key পরিষ্কার")
    # Member panel লিংক: Brand Key ছাড়া, শুধু login দিয়েই তৈরি হবে;
    # বাংলা সংখ্যার amount-ও চলবে (আগে 500 error দিয়ে লিংক আটকাত)
    code, r = call("/api/payment/create-link",
                   {"amount": "১০০", "method": "bkash"}, demo(222))
    assert r["ok"] and r["pay_url"] and r["amount"] == 100, r
    code, r = call("/api/payment/create-link",
                   {"amount": "abc", "method": "bkash"}, demo(222))
    assert not r["ok"] and "পরিমাণ" in r["error"], r
    code, r = call("/api/payment/create-link",
                   {"amount": 100, "method": "bkash"})
    assert code == 401, (code, r)
    print("✅ Payment API create/verify + double credit বন্ধ")
    print("✅ Member panel অটো ডিপোজিট লিংক login দিয়েই তৈরি + বাংলা সংখ্যা")
    # যেকোনো amount transaction (ছোট-বড়) + panel থেকে মিলিয়ে দেখা
    for amt in (1, "5.50", 100000):
        code, r = call("/api/payment/create-link",
                       {"amount": amt, "method": "bkash"}, demo(222))
        assert r["ok"] and r["amount"] == float(amt), r
    code, r = call("/api/payment/create-link",
                   {"amount": 33, "method": "bkash"}, demo(222))
    pid_chk = r["payment_id"]
    code, r = call("/api/payment/check-link",
                   {"payment_id": "https://x/pay/" + pid_chk,
                    "trx_id": "TRXCHK0001"}, demo(222))
    assert r["ok"] and r["status"] == "pending" and r["amount"] == 33, r
    print("✅ যেকোনো amount transaction + মিলিয়ে দেখা (check-link)")

    # Callback/Webhook: API পেজে লিংক সেভ + টেস্ট + paid হলে খবর একবারই
    import threading as _th
    from http.server import BaseHTTPRequestHandler as _BH, HTTPServer as _HS
    _, _me_cb = call("/api/me", headers=demo(224))
    brand_cb = _me_cb["user"]["brand_key"]
    cb_hits = []
    class _Cb(_BH):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            cb_hits.append((self.path, dict(self.headers),
                            json.loads(self.rfile.read(n).decode() or "{}")))
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def log_message(self, *a):
            pass
    _cb_srv = _HS(("127.0.0.1", 18101), _Cb)
    _th.Thread(target=_cb_srv.serve_forever, daemon=True).start()
    # ভুল লিংক সেভ হবে না (http / ভিতরের ঠিকানা)
    for bad in ("http://example.com/cb", "https://127.0.0.1/cb",
                "https://localhost/cb", "example.com/cb"):
        code, r = call("/api/settings/save", {"callback_url": bad}, demo(224))
        assert not r["ok"], (bad, r)
    code, r = call("/api/settings/save",
                   {"callback_url": "http://127.0.0.1:18101/cb"}, demo(224))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(224))
    assert me["user"]["callback_url"] == "http://127.0.0.1:18101/cb", me["user"]
    # টেস্ট বাটন: নমুনা খবর + signature header যাবে
    code, r = call("/api/callback/test", {}, demo(224))
    assert r["ok"], r
    assert cb_hits and cb_hits[-1][2]["event"] == "callback.test", cb_hits
    assert cb_hits[-1][1].get("X-Quickpay-Signature", "").startswith("sha256="), cb_hits[-1][1]
    # paid হলেই callback, আবার verify-তে দ্বিতীয়বার না
    code, r = call("/api/payment/create",
                   {"amount": 33, "method": "bkash",
                    "metadata": {"dep": "cb1"}}, {"BRAND-KEY": brand_cb})
    assert r["ok"] and r["callback_url"] == "http://127.0.0.1:18101/cb", r
    pid_cb = r["payment_id"]
    call("/api/sms", {"trx_id": "TRXCB00001", "amount": 33, "method": "bkash"},
         {"X-SMS-Secret": sms_secret})
    code, r = call("/api/payment/verify",
                   {"payment_id": pid_cb, "trx_id": "TRXCB00001"},
                   {"BRAND-KEY": brand_cb})
    assert r["status"] == "paid", r
    for _ in range(50):
        if any(h[2].get("payment_id") == pid_cb for h in cb_hits):
            break
        time.sleep(0.1)
    paid_hits = [h for h in cb_hits if h[2].get("payment_id") == pid_cb]
    assert len(paid_hits) == 1, cb_hits
    assert paid_hits[0][2]["event"] == "payment.paid", paid_hits
    assert paid_hits[0][2]["amount"] == 33, paid_hits
    assert paid_hits[0][2]["trx_id"] == "TRXCB00001", paid_hits
    assert paid_hits[0][2]["metadata"] == {"dep": "cb1"}, paid_hits
    call("/api/payment/verify", {"payment_id": pid_cb, "trx_id": "TRXCB00001"},
         {"BRAND-KEY": brand_cb})
    time.sleep(0.6)
    assert len([h for h in cb_hits if h[2].get("payment_id") == pid_cb]) == 1, cb_hits
    # create-এ আলাদা callback_url দিলে ওই লিংকেই যাবে
    code, r = call("/api/payment/create",
                   {"amount": 34, "method": "bkash",
                    "callback_url": "http://127.0.0.1:18101/cb2"},
                   {"BRAND-KEY": brand_cb})
    assert r["ok"], r
    pid_cb2 = r["payment_id"]
    call("/api/sms", {"trx_id": "TRXCB00002", "amount": 34, "method": "bkash"},
         {"X-SMS-Secret": sms_secret})
    code, r = call("/api/payment/verify",
                   {"payment_id": pid_cb2, "trx_id": "TRXCB00002"},
                   {"BRAND-KEY": brand_cb})
    assert r["status"] == "paid", r
    for _ in range(50):
        if any(h[0] == "/cb2" for h in cb_hits):
            break
        time.sleep(0.1)
    assert any(h[0] == "/cb2" and h[2].get("payment_id") == pid_cb2
               for h in cb_hits), cb_hits
    # ভুল callback দিয়ে create বন্ধ, খালি সেভে callback বন্ধ
    code, r = call("/api/payment/create",
                   {"amount": 35, "callback_url": "https://10.0.0.1/cb"},
                   {"BRAND-KEY": brand_cb})
    assert not r["ok"], r
    call("/api/settings/save", {"callback_url": ""}, demo(224))
    _, me = call("/api/me", headers=demo(224))
    assert me["user"]["callback_url"] == "", me["user"]
    _cb_srv.shutdown()
    # API পেজে callback ঘর + প্রতিটা লিংকের পাশে copy বাটন
    _html = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "static", "index.html"), encoding="utf-8").read()
    for _needle in ('id="callbackUrl"', "saveCallback()", "testCallback()",
                    "copyText(document.getElementById('epCreate').textContent)",
                    "copyText(document.getElementById('epVerify').textContent)",
                    "copyText(document.getElementById('callbackUrl').value)"):
        assert _needle in _html, _needle
    print("✅ Callback লিংক সেভ/টেস্ট/paid খবর একবারই + copy বাটন")

    # App থেকে নম্বর sync: একাধিক নম্বর, প্রথমটা payment page-এর, ভুল secret বন্ধ
    _, me = call("/api/me", headers=demo(222))
    member_secret = me["user"]["sms_secret"]
    code, r = call("/api/sms/numbers",
                   {"bkash": ["+8801711111111", "01822222222", "bad"],
                    "nagad": ["01933333333"], "rocket": []},
                   {"X-SMS-Secret": member_secret})
    assert r["ok"] and r["numbers"]["bkash"] == ["01711111111", "01822222222"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["bkash"] == "01711111111", me["user"]
    assert me["user"]["numbers"]["nagad"] == ["01933333333"], me["user"]
    code, r = call("/api/sms/numbers", {"bkash": ["01799999999"]},
                   {"X-SMS-Secret": "wrong"})
    assert code == 401, (code, r)
    # member panel settings save নম্বর মুছবে না
    call("/api/settings/save", {"brand_name": "Test Shop"}, demo(222))
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["bkash"] == "01711111111", me["user"]

    # ⚡ Instant: SMS এলেই একটা pending payment সঙ্গে সঙ্গে paid + balance,
    # কাস্টমারের TrxID দেওয়ার অপেক্ষা না; আবার পাঠালে double credit না
    _, me = call("/api/me", headers=demo(222))
    bal0 = me["user"]["balance"]
    code, r = call("/api/payment/create", {"amount": 77, "method": "bkash"},
                   {"BRAND-KEY": brand})
    pid_instant = r["payment_id"]
    code, r = call("/api/sms", {"trx_id": "TRXINSTANT1", "amount": 77, "method": "bkash"},
                   {"X-SMS-Secret": member_secret})
    assert r["ok"] and r["verified"] and "payment" in r["matched"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal0 + 77, me["user"]
    code, r = call("/api/sms", {"trx_id": "TRXINSTANT1", "amount": 77, "method": "bkash"},
                   {"X-SMS-Secret": member_secret})
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal0 + 77, me["user"]
    code, r = call("/api/payment/verify",
                   {"payment_id": pid_instant, "trx_id": "TRXINSTANT1"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "paid", r
    print("✅ Instant SMS payment verify + double credit বন্ধ")
    print("✅ App থেকে নম্বর sync + panel-এ নম্বর অপরিবর্তিত")

    # এডমিন ডিপোজিট অনুমোদন একবারই
    code, r = call("/api/deposit/create",
                   {"method": "nagad", "amount": 50, "trx_id": "TRXMANUAL1"}, demo(222))
    assert r["ok"] and not r["auto_approved"], r
    _, deps = call("/api/admin/deposits", headers=demo(111))
    dep_id = [d for d in deps["deposits"] if d["trx_id"] == "TRXMANUAL1"][0]["id"]
    code, r = call("/api/admin/deposit/decide", {"id": dep_id, "action": "approve"}, demo(111))
    assert r["ok"], r
    code, r = call("/api/admin/deposit/decide", {"id": dep_id, "action": "approve"}, demo(111))
    assert not r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 428  # 351 + instant 77, me["user"]
    print("✅ এডমিন অনুমোদন একবারই credit")


    # প্রতি মেম্বারের নিজের SMS secret: ping + অন্যের secret দিয়ে credit হবে না
    _, me = call("/api/me", headers=demo(222))
    my_sms = me["user"]["sms_secret"]
    assert my_sms, me["user"]
    code, r = call("/api/sms/ping", {}, {"X-SMS-Secret": my_sms})
    assert code == 200 and r["ok"], (code, r)
    code, r = call("/api/sms/ping", {}, {"X-SMS-Secret": "wrong"})
    assert code == 401, (code, r)
    _, other = call("/api/me", headers=demo(333))
    code, r = call("/api/payment/create", {"amount": 10, "method": "bkash"},
                   {"BRAND-KEY": brand})
    pid2 = r["payment_id"]
    call("/api/sms", {"trx_id": "TRXOWN0001", "amount": 10, "method": "bkash"},
         {"X-SMS-Secret": other["user"]["sms_secret"]})
    code, r = call("/api/payment/verify", {"payment_id": pid2, "trx_id": "TRXOWN0001"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "pending", r  # অন্যের SMS দিয়ে paid হবে না
    call("/api/sms", {"trx_id": "TRXOWN0001", "amount": 10, "method": "bkash"},
         {"X-SMS-Secret": my_sms})
    code, r = call("/api/payment/verify", {"payment_id": pid2, "trx_id": "TRXOWN0001"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "paid", r
    print("✅ নিজের SMS secret + ping + অন্যের secret বন্ধ")

    # এডমিন SMS App APK লিংক বসাতে পারবে, মেম্বার API পেজে পাবে
    code, r = call("/api/admin/settings/save",
                   {"settings": {"sms_app_url": "https://example.com/app.apk"}}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["settings"]["sms_app_url"] == "https://example.com/app.apk", me["settings"]
    code, r = call("/api/admin/settings/save",
                   {"settings": {"sms_app_url": "javascript:alert(1)"}}, demo(111))
    assert not r["ok"], r
    print("✅ SMS App ডাউনলোড লিংক setting")

    # Payment page: demo পেজ + আসল পেজ থেকে TrxID যাচাই, double credit বন্ধ
    def get(path):
        try:
            with urllib.request.urlopen(BASE + path, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    code, html = get("/pay/demo")
    assert code == 200 and "পেমেন্ট" in html, (code, html[:100])
    code, r = get("/api/pay/demo")
    r = json.loads(r)
    assert r["ok"] and r["demo"] and r["amount"] == 100, r
    _, before = call("/api/me", headers=demo(222))
    code, r = call("/api/pay/demo/verify", {"trx_id": "DEMO123", "method": "bkash"})
    assert r["status"] == "paid" and r["demo"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == before["user"]["balance"], me["user"]  # ডেমোতে টাকা না
    code, r = call("/api/payment/create", {"amount": 25, "method": "nagad"},
                   {"BRAND-KEY": brand})
    assert r["ok"] and r["pay_url"].endswith("/pay/" + r["payment_id"]), r
    pid3 = r["payment_id"]
    code, r = get("/api/pay/" + pid3)
    r = json.loads(r)
    assert r["ok"] and not r["demo"] and r["amount"] == 25 and r["status"] == "pending", r
    assert "brand_key" not in json.dumps(r), r
    code, r = call(f"/api/pay/{pid3}/verify", {"trx_id": "TRXPAGE001", "method": "nagad"})
    assert r["status"] == "pending", r  # SMS আসেনি
    call("/api/sms", {"trx_id": "TRXPAGE001", "amount": 25, "method": "nagad"},
         {"X-SMS-Secret": my_sms})
    code, r = call(f"/api/pay/{pid3}/verify", {"trx_id": "TRXPAGE001", "method": "nagad"})
    assert r["status"] == "paid", r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == before["user"]["balance"] + 25, me["user"]
    code, r = call(f"/api/pay/{pid3}/verify", {"trx_id": "TRXPAGE001", "method": "nagad"})
    assert r["status"] == "paid", r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == before["user"]["balance"] + 25, me["user"]
    code, r = get("/api/pay/pay_nonexistent")
    assert code == 404, (code, r)
    print("✅ Payment page demo + পেজ থেকে যাচাই + double credit বন্ধ")

    # autopay-return: success/cancel URL payment page-এ ফিরবে, verify-তে metadata
    code, r = call("/api/payment/create",
                   {"amount": 40, "method": "bkash",
                    "success_url": "https://panel.example/index.php?payment=success&dep=abc",
                    "cancel_url": "https://panel.example/index.php?payment=cancel&dep=abc",
                    "metadata": {"dep_id": "abc", "user_id": "222"}},
                   {"BRAND-KEY": brand})
    assert r["ok"], r
    pid4 = r["payment_id"]
    code, r = get("/api/pay/" + pid4)
    r = json.loads(r)
    assert r["success_url"].endswith("payment=success&dep=abc"), r
    assert r["cancel_url"].endswith("payment=cancel&dep=abc"), r
    code, r = call("/api/payment/verify", {"payment_id": pid4}, {"BRAND-KEY": brand})
    assert r["status"] == "pending" and r["metadata"]["dep_id"] == "abc", r
    # https ছাড়া return URL রাখা হবে না (javascript: জাতীয় লিংক বন্ধ)
    code, r = call("/api/payment/create",
                   {"amount": 41, "method": "bkash",
                    "success_url": "javascript:alert(1)"},
                   {"BRAND-KEY": brand})
    code, r2 = get("/api/pay/" + r["payment_id"])
    assert json.loads(r2)["success_url"] == "", r2
    print("✅ Return URL (success/cancel) + verify metadata + https ছাড়া বাতিল")

    # এডমিন ডিলিট: শুধু এডমিন, history সরবে কিন্তু ব্যালেন্স বদলাবে না
    for path, payload in (("/api/admin/user/delete", {"tg_id": "333"}),
                          ("/api/admin/deposit/delete", {"id": dep_id}),
                          ("/api/admin/payment/delete", {"id": pid3}),
                          ("/api/admin/transaction/delete", {"id": 1}),
                          ("/api/admin/payments", {}),
                          ("/api/admin/transactions", {})):
        code, r = call(path, payload, demo(222))
        assert code == 403, (path, code, r)
    _, me = call("/api/me", headers=demo(222))
    bal = me["user"]["balance"]
    _, txns = call("/api/admin/transactions", headers=demo(111))
    txn_id = [t for t in txns["transactions"] if t["tg_id"] == "222"][0]["id"]
    code, r = call("/api/admin/transaction/delete", {"id": txn_id}, demo(111))
    assert r["ok"], r
    _, txns = call("/api/admin/transactions", headers=demo(111))
    assert all(t["id"] != txn_id for t in txns["transactions"]), txns
    code, r = call("/api/admin/deposit/delete", {"id": dep_id}, demo(111))
    assert r["ok"], r
    _, deps = call("/api/admin/deposits", headers=demo(111))
    assert all(d["id"] != dep_id for d in deps["deposits"]), deps
    code, r = call("/api/admin/payment/delete", {"id": pid3}, demo(111))
    assert r["ok"], r
    code, r = get("/api/pay/" + pid3)
    assert code == 404, (code, r)
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal, me["user"]  # ডিলিটে ব্যালেন্স বদলায়নি
    # এডমিন নিজেকে/এডমিনকে ডিলিট করতে পারবে না, সাধারণ ইউজার পারবে
    code, r = call("/api/admin/user/delete", {"tg_id": "111"}, demo(111))
    assert not r["ok"], r
    code, r = call("/api/admin/user/delete", {"tg_id": "333"}, demo(111))
    assert r["ok"], r
    _, users = call("/api/admin/users", {"q": "333"}, demo(111))
    assert all(u["tg_id"] != "333" for u in users["users"]), users
    print("✅ এডমিন ডিলিট (ইউজার/ডিপোজিট/পেমেন্ট/লেনদেন) + ব্যালেন্স অপরিবর্তিত")

    # App update popup: version endpoint (App খুললেই check করে)
    code, r = get("/api/app/version")
    r = json.loads(r)
    assert code == 200 and r["ok"], (code, r)
    assert r["version_code"] >= 8 and r["version_name"], r
    assert r["download_url"].endswith("app.apk"), r  # admin লিংক বসালে সেটাই আসবে
    assert "min_version_code" in r and r["message"], r
    print("✅ App update version endpoint ঠিক আছে")

    # Site/mini app: হোম + API page-এ বড় download button, versionসহ
    _, me = call("/api/me", headers=demo(222))
    assert me["app"]["version_name"] == r["version_name"], me.get("app")
    assert me["app"]["download_url"].endswith("app.apk"), me["app"]
    code, html = get("/")
    assert code == 200, code
    assert html.count("app-dl-btn") >= 3, "হোম/API/site download button নেই"
    assert "SMS App ডাউনলোড (v" in html, "versionসহ button লেখা নেই"
    assert "/download/app.apk" in html, "download link নেই"
    print("✅ Site-এ SMS App download button (হোম + API) ঠিক আছে")

    # Settings সেভ: APK লিংক খালি/default থাকলেও সেভ হবে (লিংক বাধ্যতামূলক না)
    for val in ("", "/download/app.apk"):
        code, r = call("/api/admin/settings/save",
                       {"settings": {"sms_app_url": val, "site_name": "AutoPay BD"}}, demo(111))
        assert r["ok"], (val, r)
    _, dash = call("/api/admin/dashboard", headers=demo(111))
    assert dash["settings"]["sms_app_url"] == "", dash["settings"]
    print("✅ Settings সেভ: লিংক খালি থাকলেও সেভ হয়")

    # আলাদা admin panel page + member panel-এ admin view নেই
    code, html = get("/admin")
    assert code == 200 and "এডমিন প্যানেল" in html and "প্ল্যান" in html, (code, html[:100])
    code, html = get("/")
    assert 'id="v-admin"' not in html and "/admin" in html, "member panel আলাদা হয়নি"
    print("✅ Admin panel আলাদা page (/admin)")

    # Layout: banner -> feature -> কাজ কিভাবে করবেন; ব্যালেন্স প্রোফাইলে; emoji নয়, SVG icon
    import re as _re
    _emoji = _re.compile(r"[\U0001F000-\U0001FAFF\u2190-\u2BFF\uFE0F]")
    code, home = get("/")
    assert home.index('class="banner"') < home.index("বটের ফিচার") < home.index("কাজ কিভাবে করবেন"), "home layout order ঠিক নেই"
    _home_sec = home[home.index('id="v-home"'):home.index('id="v-plan"')]
    assert 'id="balance"' not in _home_sec, "ব্যালেন্স হোমে রয়ে গেছে"
    _prof_sec = home[home.index('id="v-settings"'):]
    assert 'id="balance"' in _prof_sec and "প্রোফাইল" in home, "ব্যালেন্স প্রোফাইলে নেই"
    assert not _emoji.search(home.replace("→", "").replace("⋮", "")), "member panel-এ emoji আছে"
    assert 'id="i-bolt"' in home and "<use href=\"#i-" in home, "SVG icon নেই"
    code, adm = get("/admin")
    assert not _emoji.search(adm.replace("→", "")), "admin panel-এ emoji আছে"
    code, pay = get("/pay/demo")
    assert not _emoji.search(pay), "payment page-এ emoji আছে"
    print("✅ Layout banner>feature>ধাপ, ব্যালেন্স প্রোফাইলে, emoji ছাড়া SVG icon")

    # v4.2: হোমে বিকাশ/নগদ/রকেট বাটন নেই, প্রোফাইলে সব setup + pic, user ছবি
    assert "/img/bkash" not in _home_sec and "/img/nagad" not in _home_sec \
        and "/img/rocket" not in _home_sec, "হোমে method বাটন রয়ে গেছে"
    assert "অটো পে সেটআপ" in _prof_sec and 'id="myNumbers"' in _prof_sec \
        and 'id="profSecret"' in _prof_sec and 'id="profServer"' in _prof_sec \
        and 'id="profBrand"' in _prof_sec, "প্রোফাইলে setup সব নেই"
    assert 'id="profileAvatar"' in home and 'id="topAvatar"' in home, "user pic-এর জায়গা নেই"
    _, me = call("/api/me", headers=demo(222))
    assert "photo_url" in me["user"], me["user"]
    code, r = call("/api/my-photo", headers=demo(222))
    assert code == 200 and r["ok"] and "photo" in r, (code, r)
    code, r = call("/api/my-photo")
    assert code == 401, (code, r)
    print("✅ হোমে method বাটন নেই, প্রোফাইলে setup+pic, user ছবি endpoint ঠিক")

    # সাইড মেনু: burger দিয়ে side menu খুলবে (নিচের বাটন v4.8-এ আলাদা)
    assert '<nav class="nav"' not in home, "পুরনো bottom nav রয়ে গেছে"
    assert 'class="sidebar" id="nav"' in home and 'id="overlay"' in home, "side menu নেই"
    assert 'id="burgerBtn"' in home and "toggleSide(true)" in home \
        and "toggleSide(false)" in home, "burger দিয়ে side menu খোলা/বন্ধ নেই"
    for _v in ("home", "plan", "deposit", "api", "settings"):
        assert f'data-v="{_v}"' in home, f"side menu-তে {_v} বাটন নেই"
    assert "side-btn" in home and "c-plan" in home and "c-deposit" in home \
        and "c-profile" in home, "side menu-র ছোট colorful বাটন নেই"
    print("✅ burger দিয়ে side menu")

    # v4.4: App-এও সাইড মেনু + admin design v3
    _main_java = (pathlib.Path(__file__).parent / "android/app/src/main/java"
                  / "com/autopay/sms/MainActivity.java").read_text(encoding="utf-8")
    assert "buildSideMenu" in _main_java, "App-এ সাইড মেনু নেই"
    assert "buildSideMenu" in _main_java and "setDrawer(true)" in _main_java \
        and "ic_menu" in _main_java, "App-এ সাইড মেনু নেই"
    code, adm = get("/admin")
    assert "Admin design v3" in adm and 'data-v="plans"' in adm, "admin design v3 নেই"
    assert adm.index('id="stats"') < adm.index("Database backup"), "dashboard সাজানো ঠিক নেই"
    _, r = get("/api/app/version")
    assert json.loads(r)["version_code"] >= 15, r
    print("✅ App সাইড মেনু + admin design v3")

    # v4.5: SMM panel admin drawer style — member/admin/app তিন জায়গায়
    for _pg, _nm in ((home, "member"), (adm, "admin")):
        assert "SMM panel admin drawer style v4.5" in _pg, _nm
        assert "কন্ট্রোল মেনু" in _pg and "menu-group" in _pg \
            and 'class="stx"' in _pg, f"{_nm} drawer group/card বাটন নেই"
        assert "<span>মেনু</span>" in _pg, f"{_nm} অপশন মেনু বাটন নেই"
    assert ".sidebar{transform:translateX(-106%)}" in adm \
        and "main.main{margin-left:0}" in adm, "admin drawer সবসময় খোলা রয়ে গেছে"
    assert "SMM panel admin drawer" in _main_java \
        and "কন্ট্রোল মেনু" in _main_java and "groupLabel" in _main_java \
        and "sideCardBg" in _main_java, "App drawer style বদলায়নি"
    _, r = get("/api/app/version")
    assert json.loads(r)["version_code"] >= 16, r
    print("✅ SMM admin drawer style member/admin/app + v4.5")

    # v4.6: নিচের ফাঁকা জায়গায় সাজানো footer card member/admin/app তিন জায়গায়
    for _pg, _nm in ((home, "member"), (adm, "admin")):
        assert "qp-footer" in _pg and "qp-foot-grid" in _pg \
            and "v4.6 footer" in _pg, f"{_nm} footer card নেই"
        _foot = _pg.split('class="qp-footer"', 1)[1].split("</footer>", 1)[0]
        assert "/logo.jpg" in _foot and "QuickPay" in _foot, f"{_nm} footer-এ logo/নাম নেই"
        assert "<button" not in _foot, f"{_nm} footer-এ বাটন রয়ে গেছে"
        assert "সাইড মেনু" in _foot, f"{_nm} footer-এ সাহায্যের লেখা নেই"
    assert "footerCard()" in _main_java and "footItem" in _main_java \
        and "v4.6 footer" in _main_java, "App footer card নেই"
    _, r = get("/api/app/version")
    assert json.loads(r)["version_code"] >= 17, r
    print("✅ নিচে সাজানো footer card member/admin/app")

    # admin সাদা ফাঁকা fix: layout-এর min-height:100vh শুধু <main>-এ,
    # row-এর .main-এ লাগলে প্রতিটা row পুরো স্ক্রিন সাদা হয়ে যায়
    import re as _re
    assert not _re.search(r"(?<!main)(?<!\w)\.main\{margin", adm), \
        "admin row-তে layout .main লেগে সাদা ফাঁকা হবে"
    assert "main.main{margin-left:0;min-height:100vh}" in adm
    assert ".row .main{flex:1;min-width:0;min-height:0" in adm
    print("✅ admin panel সাদা ফাঁকা জায়গা fix (row .main)")

    # v4.8: নিচে শুধু হোম + মেনু বাটন member/admin/app তিন জায়গায়,
    # বাকি সব বাটন সাইড মেনুতে, মেনু চাপলেই সাইড মেনু খুলবে
    assert 'class="bottom-nav" id="bottomNav"' in home, "member নিচের বাটন নেই"
    _bnav = home.split('id="bottomNav"', 1)[1].split("</nav>", 1)[0]
    assert _bnav.count("<button") == 2, "member নিচে হোম+মেনু ছাড়া বাটন রয়ে গেছে"
    assert 'data-v="home"' in _bnav and "হোম" in _bnav and "মেনু" in _bnav \
        and "toggleSide(true)" in _bnav and "#i-menu" in _bnav, \
        "member নিচে হোম/মেনু বাটন নেই"
    for _v in ("plan", "deposit", "api", "settings"):
        assert f'data-v="{_v}"' not in _bnav, f"member নিচে {_v} বাটন রয়ে গেছে"
        assert f'data-v="{_v}"' in home, f"member সাইড মেনুতে {_v} বাটন নেই"
    assert "c-home" in _bnav and "c-menu" in _bnav, "member নিচের colorful বাটন নেই"
    assert "#bottomNav button" in home and 'class="sidebar" id="nav"' in home, \
        "member active sync/সাইড মেনু নেই"
    assert 'class="bottom-nav" id="bottomNav"' in adm, "admin নিচের বাটন নেই"
    _anav = adm.split('id="bottomNav"', 1)[1].split("</nav>", 1)[0]
    assert _anav.count("<button") == 2, "admin নিচে হোম+মেনু ছাড়া বাটন রয়ে গেছে"
    assert 'data-v="dash"' in _anav and "হোম" in _anav and "মেনু" in _anav \
        and "toggleSide(true)" in _anav and "#i-menu" in _anav, \
        "admin নিচে হোম/মেনু বাটন নেই"
    for _v in ("users", "plans", "deposits", "payments", "txns", "settings"):
        assert f'data-v="{_v}"' not in _anav, f"admin নিচে {_v} বাটন রয়ে গেছে"
        assert f'data-v="{_v}"' in adm, f"admin সাইড মেনুতে {_v} বাটন নেই"
    assert "#bottomNav button" in adm and 'class="sidebar" id="nav"' in adm, \
        "admin active sync/সাইড মেনু নেই"
    assert "buildBottomNav()" in _main_java and "bottomItem" in _main_java \
        and "bottomItems" in _main_java, "App নিচের বাটন নেই"
    _abar = _main_java.split("private LinearLayout buildBottomNav()", 1)[1] \
        .split("private LinearLayout bottomItem(", 1)[0]
    assert _abar.count("bar.addView(bottomItem(") == 2, \
        "App নিচে হোম+মেনু ছাড়া বাটন রয়ে গেছে"
    assert '"হোম"' in _abar and '"মেনু"' in _abar and "ic_home" in _abar \
        and "ic_menu" in _abar and "setDrawer(true)" in _abar, \
        "App নিচে হোম/মেনু বাটন নেই"
    for _lb in ('"যোগ"', '"হিস্ট্রি"', '"সংযোগ"', '"প্রোফাইল"', '"বাকি"', '"আপডেট"'):
        assert _lb not in _abar, f"App নিচে {_lb} বাটন রয়ে গেছে"
    assert "buildSideMenu" in _main_java, "App সাইড মেনু নেই"
    _, r = get("/api/app/version")
    _ver = json.loads(r)
    assert _ver["version_code"] >= 28 and _ver["version_name"] == "5.7" and _ver["min_version_code"] == 28, r
    assert "ফি" in _ver["message"], r
    print("✅ নিচে শুধু হোম + মেনু member/admin/app, বাকি সাইড মেনুতে + v4.9")
    # App chat-এ পাঠানো: login ছাড়া হবে না, demo-তে bot নেই বলে সুন্দর error
    code, r = call("/api/app/send")
    assert code == 401, (code, r)
    code, r = call("/api/app/send", headers=demo(222))
    assert not r["ok"] and "error" in r, r
    print("✅ App chat-এ পাঠানোর endpoint (auth gate)")

    # প্ল্যান: এডমিন নিজে তৈরি/এডিট/ডিলিট, মেম্বার কিনতে পারবে
    code, r = call("/api/admin/plan/save",
                   {"name": "⭐ গোল্ড", "price_month": 150, "price_year": 1500,
                    "features": "সব সুবিধা\nVIP", "active": "1"}, demo(222))
    assert code == 403, (code, r)  # সাধারণ ইউজার পারবে না
    code, r = call("/api/admin/plan/save",
                   {"name": "⭐ গোল্ড", "slug": "gold", "price_month": 150,
                    "price_year": 1500, "features": "সব সুবিধা\nVIP", "active": "1"}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert any(p["slug"] == "gold" for p in me["plans"]), me["plans"]
    bal_before = me["user"]["balance"]
    code, r = call("/api/plan/buy", {"plan": "gold", "cycle": "month"}, demo(222))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["plan"] == "gold" and me["user"]["balance"] == bal_before - 150, me["user"]
    print("✅ নিজে প্ল্যান তৈরি + মেম্বার কেনা")

    # ইউজার full control: detail, ব্যালেন্স বসানো, ফ্রিতে প্ল্যান দেওয়া
    code, r = call("/api/admin/user/detail", {"tg_id": "222"}, demo(111))
    assert r["ok"] and "sms_secret" not in r["user"], r
    code, r = call("/api/admin/user/update", {"tg_id": "222", "balance": 999}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == 999, me["user"]
    code, r = call("/api/admin/user/plan", {"tg_id": "222", "plan": "premium", "days": 30}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["plan"] == "premium" and me["user"]["balance"] == 999, me["user"]
    print("✅ ইউজার full control (detail/ব্যালেন্স/প্ল্যান)")

    # প্ল্যান ডিলিট: ওই প্ল্যানের ইউজার ফ্রিতে যাবে, ফ্রি প্ল্যান ডিলিট হবে না
    _, r = call("/api/admin/plans", headers=demo(111))
    gold = [p for p in r["plans"] if p["slug"] == "gold"][0]
    free = [p for p in r["plans"] if p["slug"] == "free"][0]
    code, r = call("/api/admin/plan/delete", {"id": free["id"]}, demo(111))
    assert not r["ok"], r
    call("/api/admin/user/plan", {"tg_id": "222", "plan": "gold", "days": 30}, demo(111))
    code, r = call("/api/admin/plan/delete", {"id": gold["id"]}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["plan"] == "free", me["user"]
    print("✅ প্ল্যান ডিলিট + ইউজার ফ্রিতে")

    # প্ল্যান limit: FREE/PAID, লেনদেন limit, দিন, note; limit শেষে verify বন্ধ
    code, r = call("/api/admin/plan/save",
                   {"name": "🧪 লিমিট", "slug": "limit2", "is_paid": 1,
                    "price_month": 10, "txn_limit": 2, "days": 30,
                    "note": "টেস্ট নোট", "features": "২টা লেনদেন", "active": "1"}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    lp = [x for x in me["plans"] if x["slug"] == "limit2"][0]
    assert lp["is_paid"] == 1 and lp["txn_limit"] == 2 and lp["days"] == 30 and lp["note"], lp
    assert me["usage"]["limit"] == 100 and not me["usage"]["exhausted"], me["usage"]
    code, r = call("/api/plan/buy", {"plan": "limit2"}, demo(222))
    assert r["ok"], r
    pids = []
    for amt in (11, 12, 13):
        code, r = call("/api/payment/create", {"amount": amt, "method": "bkash"},
                       {"BRAND-KEY": brand})
        assert r["ok"], r
        pids.append(r["payment_id"])
    for i, amt in enumerate((11, 12)):
        call("/api/sms", {"trx_id": f"TRXLIMIT00{i}", "amount": amt, "method": "bkash"},
             {"X-SMS-Secret": my_sms})
    _, me = call("/api/me", headers=demo(222))
    assert me["usage"]["used"] == 2 and me["usage"]["exhausted"], me["usage"]
    # limit শেষ: নতুন payment তৈরি + verify দুটোই বন্ধ, বলবে আগে প্ল্যান কিনুন
    code, r = call("/api/payment/create", {"amount": 14, "method": "bkash"},
                   {"BRAND-KEY": brand})
    assert not r["ok"] and "আগে প্ল্যান কিনুন" in r["error"], r
    call("/api/sms", {"trx_id": "TRXLIMIT002", "amount": 13, "method": "bkash"},
         {"X-SMS-Secret": my_sms})
    code, r = call("/api/payment/verify",
                   {"payment_id": pids[2], "trx_id": "TRXLIMIT002"},
                   {"BRAND-KEY": brand})
    assert not r["ok"] and r["status"] == "limit", r
    # আবার প্যাকেজ কিনলে limit নতুন করে শুরু, আগের SMS দিয়েই verify হবে
    code, r = call("/api/plan/buy", {"plan": "limit2"}, demo(222))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["usage"]["used"] == 0 and not me["usage"]["exhausted"], me["usage"]
    code, r = call("/api/payment/verify",
                   {"payment_id": pids[2], "trx_id": "TRXLIMIT002"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "paid", r
    print("✅ প্ল্যান limit শেষে verify বন্ধ + আবার কিনলে চালু")

    # রেফার: লিংক, বট /start ref_ দিয়ে এলে প্ল্যান কেনায় বোনাস
    code, r = call("/api/admin/settings/save",
                   {"settings": {"bot_username": "TestPayBot", "referral_percent": "10",
                                 "referral_on": "1"}}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["refer"]["link"].startswith("https://t.me/TestPayBot?start=ref_"), me["refer"]
    ref_code = me["refer"]["code"]
    bal_ref = me["user"]["balance"]
    wh = hashlib.sha256(b"webhook:testsecret12345678901234567890").hexdigest()[:32]
    code, r = call(f"/webhook/{wh}", {"message": {"chat": {"id": 444},
                   "from": {"id": 444, "first_name": "Ref", "username": "refuser"},
                   "text": f"/start ref_{ref_code}"}})
    assert r["ok"], r
    time.sleep(0.5)
    _, me444 = call("/api/me", headers=demo(444))
    assert me444["ok"], me444
    call("/api/admin/user/update", {"tg_id": "444", "balance": 100}, demo(111))
    code, r = call("/api/plan/buy", {"plan": "limit2"}, demo(444))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_ref + 1, (bal_ref, me["user"])  # ৳10-এর 10%
    assert me["refer"]["count"] >= 1 and me["refer"]["earned"] >= 1, me["refer"]
    print("✅ রেফার লিংক + প্ল্যান কেনায় বোনাস")

    # চ্যানেল setting: live + force join সেভ, bot না থাকলে কেউ আটকাবে না
    code, r = call("/api/admin/settings/save",
                   {"settings": {"live_channel": "https://t.me/mylive",
                                 "live_channel_on": "1",
                                 "force_channel": "@myforce",
                                 "force_join_on": "1"}}, demo(111))
    assert r["ok"], r
    _, dash = call("/api/admin/dashboard", headers=demo(111))
    assert dash["settings"]["live_channel"] == "@mylive", dash["settings"]
    assert dash["settings"]["force_channel"] == "@myforce", dash["settings"]
    _, me = call("/api/me", headers=demo(222))
    assert me["force_join"]["required"] is False, me["force_join"]  # bot token নেই = fail-open
    # ফোর্স জয়েন: প্রতিবার fresh check, cache নেই — leave নিলে আবার বলবে
    code, r = call("/api/join-check", headers=demo(222))
    assert code == 200 and r["ok"] and r["force_join"]["channel"] == "@myforce", r
    code, r = call("/api/join-check", headers=demo(999999))
    assert code == 200 and r["ok"], r
    # admin টেস্ট বাটন: bot token নেই বলে যাচাই ব্যর্থের খবর আসবে,
    # সাধারণ ইউজার টেস্ট চালাতে পারবে না
    code, r = call("/api/admin/force-join-test", headers=demo(222))
    assert code == 403, (code, r)
    code, r = call("/api/admin/force-join-test", headers=demo(111))
    assert not r["ok"] and "admin" in r["error"], r
    _srv = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "server.py"), encoding="utf-8").read()
    assert "_join_cache" not in _srv  # cache থাকলে leave-এর পরও ঢুকতে পারত
    assert "send_join_gate" in _srv and '"/api/join-check"' in _srv
    _idx = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "static", "index.html"), encoding="utf-8").read()
    assert "visibilitychange" in _idx and "/api/join-check" in _idx
    _adm = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "static", "admin.html"), encoding="utf-8").read()
    assert "forceJoinTest" in _adm and "সব চ্যানেল টেস্ট" in _adm
    call("/api/admin/settings/save",
         {"settings": {"live_channel_on": "0", "force_join_on": "0"}}, demo(111))
    # বন্ধ থাকলে টেস্টে চালু করতে বলবে
    code, r = call("/api/admin/force-join-test", headers=demo(111))
    assert not r["ok"] and "বন্ধ" in r["error"], r
    print("✅ লাইভ/ফোর্স চ্যানেল setting সেভ + প্রতিবার fresh জয়েন check")

    # Premium update: unlimited force channel, refer control, dashboard,
    # admin Brand Key যাচাই করে সেভ
    _, me = call("/api/me", headers=demo(222))
    assert me["dashboard"]["balance"] == me["user"]["balance"], me["dashboard"]
    assert me["dashboard"]["refer_count"] >= 1, me["dashboard"]
    for ch in ("@chan2", "@chan3", "@chan4"):
        code, r = call("/api/admin/force-channel/save",
                       {"channel": ch, "title": ch}, demo(111))
        assert r["ok"], r
    _, dash = call("/api/admin/dashboard", headers=demo(111))
    chans = dash["settings"]["force_channels"]
    assert len(chans) >= 4, chans  # @myforce + নতুন ৩টা
    code, r = call("/api/admin/force-channel/save",
                   {"channel": "@nope"}, demo(222))
    assert code == 403, (code, r)
    cid = [c for c in chans if c["channel"] == "@chan4"][0]["id"]
    code, r = call("/api/admin/force-channel/toggle", {"id": cid}, demo(111))
    assert r["ok"] and not [c for c in r["force_channels"]
                            if c["id"] == cid][0]["active"], r
    code, r = call("/api/admin/force-channel/delete", {"id": cid}, demo(111))
    assert r["ok"] and all(c["id"] != cid for c in r["force_channels"]), r
    # refer fixed + lifetime OFF (শুধু প্রথমবার) + lifetime ON (প্রতিবার)
    code, r = call("/api/admin/settings/save",
                   {"settings": {"referral_fixed_amount": "5",
                                 "referral_percent": "10",
                                 "referral_lifetime_on": "0",
                                 "referral_days": "0"}}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    bal_ref = me["user"]["balance"]
    code, r = call(f"/webhook/{wh}", {"message": {"chat": {"id": 555},
                   "from": {"id": 555, "first_name": "Ref2"},
                   "text": f"/start ref_{ref_code}"}})
    assert r["ok"], r
    time.sleep(0.5)
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_ref + 5, (bal_ref, me["user"])
    call("/api/admin/user/update", {"tg_id": "555", "balance": 100}, demo(111))
    call("/api/plan/buy", {"plan": "limit2"}, demo(555))
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_ref + 6, me["user"]  # প্রথমবার 10%
    call("/api/plan/buy", {"plan": "limit2"}, demo(555))
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_ref + 6, me["user"]  # lifetime OFF
    call("/api/admin/settings/save",
         {"settings": {"referral_lifetime_on": "1"}}, demo(111))
    call("/api/plan/buy", {"plan": "limit2"}, demo(555))
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_ref + 7, me["user"]  # lifetime ON
    assert me["refer"]["fixed_amount"] == 5 and me["refer"]["lifetime_on"], me["refer"]
    # admin Brand Key: ভুল/SMS Secret সেভ হবে না, ঠিকটা যাচাই হয়ে সেভ
    _, adm = call("/api/me", headers=demo(111))
    code, r = call("/api/admin/brand-key",
                   {"brand_key": adm["user"]["sms_secret"]}, demo(111))
    assert not r["ok"] and "SMS Secret" in r["error"], r
    code, r = call("/api/admin/brand-key",
                   {"brand_key": adm["user"]["brand_key"]}, demo(111))
    assert r["ok"] and "যাচাই" in r["msg"], r
    _, dash = call("/api/admin/dashboard", headers=demo(111))
    assert dash["settings"]["admin_brand_key_set"], dash["settings"]
    assert adm["user"]["brand_key"] not in json.dumps(dash["settings"])
    _idx = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "static", "index.html"), encoding="utf-8").read()
    _adm = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "static", "admin.html"), encoding="utf-8").read()
    assert "dashCard" in _idx and "joinLinks" in _idx
    assert "forceChannelList" in _adm and "referral_fixed_amount" in _adm
    assert "adminBrandKey" in _adm and "রেফার Control" in _adm
    # প্রতিটা setting-এর আলাদা side button + আলাদা page, একখানে সব নয়
    for _v in ("set-auto", "set-binance", "set-sms", "set-force", "set-live",
               "set-site", "set-welcome", "set-effect", "set-refer",
               "set-system", "broadcast"):
        assert f'data-v="{_v}"' in _adm and f'id="v-{_v}"' in _adm, _v
    assert 'id="v-settings"' not in _adm and "settingsCard" not in _adm
    # চ্যানেল যোগে বড় popup + তালিকা সাথে সাথে update, dashboard-এ যাবে না
    assert "showPopup" in _adm and "চ্যানেল যোগ হয়েছে" in _adm
    assert "renderForceChannels" in _adm and "load(keep" in _adm
    print("✅ unlimited force channel + refer fixed/lifetime + dashboard + admin Brand Key")

    # SMS expiry (৩০ মিনিট) + Remove: পার হলে/remove করলে আর verify হবে না
    _, me = call("/api/me", headers=demo(222))
    bal_exp = me["user"]["balance"]
    now_ms = int(time.time() * 1000)
    # ৩০ মিনিট আগের মেসেজ: server-এ এলেও expired, payment verify হবে না
    code, r = call("/api/payment/create", {"amount": 21, "method": "bkash"},
                   {"BRAND-KEY": brand})
    pid_exp = r["payment_id"]
    code, r = call("/api/sms", {"trx_id": "TRXEXPIRE1", "amount": 21,
                                "method": "bkash", "sms_time": now_ms - 1801_000},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"] and r["expired"] and not r["verified"], r
    code, r = call("/api/payment/verify",
                   {"payment_id": pid_exp, "trx_id": "TRXEXPIRE1"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "expired", r
    # একই TrxID আবার fresh সময়ে পাঠালেও expiry নতুন হবে না
    code, r = call("/api/sms", {"trx_id": "TRXEXPIRE1", "amount": 21,
                                "method": "bkash", "sms_time": now_ms},
                   {"X-SMS-Secret": my_sms})
    assert r["expired"] and not r["verified"], r
    code, r = call("/api/deposit/create",
                   {"method": "bkash", "amount": 21, "trx_id": "TRXEXPIRE1"},
                   demo(222))
    assert not r["ok"] and r["status"] == "expired", r
    # Remove: দুটো একই amount-এর payment থাকায় instant হবে না, তারপর remove
    pids_rm = []
    for _ in range(2):
        code, r = call("/api/payment/create", {"amount": 22, "method": "bkash"},
                       {"BRAND-KEY": brand})
        pids_rm.append(r["payment_id"])
    code, r = call("/api/sms", {"trx_id": "TRXREMOVE1", "amount": 22,
                                "method": "bkash", "sms_time": now_ms},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"] and not r["verified"] and r["expires_in_seconds"] > 1700, r
    code, r = call("/api/sms/remove", {"trx_id": "TRXREMOVE1"},
                   {"X-SMS-Secret": "wrong"})
    assert code == 401, (code, r)
    code, r = call("/api/sms/remove", {"trx_id": "TRXREMOVE1", "amount": 22,
                                       "method": "bkash", "sms_time": now_ms},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"] and r["removed"], r
    code, r = call("/api/payment/verify",
                   {"payment_id": pids_rm[0], "trx_id": "TRXREMOVE1"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "removed", r
    # Remove আগে, SMS পরে এলেও (queue থেকে) verify হবে না
    code, r = call("/api/sms/remove", {"trx_id": "TRXREMOVE2", "amount": 23,
                                       "method": "bkash", "sms_time": now_ms},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"] and r["removed"], r
    code, r = call("/api/payment/create", {"amount": 23, "method": "bkash"},
                   {"BRAND-KEY": brand})
    pid_rm2 = r["payment_id"]
    code, r = call("/api/sms", {"trx_id": "TRXREMOVE2", "amount": 23,
                                "method": "bkash", "sms_time": now_ms},
                   {"X-SMS-Secret": my_sms})
    assert r["removed"] and not r["verified"], r
    code, r = call("/api/payment/verify",
                   {"payment_id": pid_rm2, "trx_id": "TRXREMOVE2"},
                   {"BRAND-KEY": brand})
    assert r["status"] == "removed", r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_exp, me["user"]
    # ৩০ মিনিটের ভিতরে (৪ মিনিট) হলে আগের মতোই verify হবে
    code, r = call("/api/payment/create", {"amount": 24, "method": "bkash"},
                   {"BRAND-KEY": brand})
    pid_ok = r["payment_id"]
    code, r = call("/api/sms", {"trx_id": "TRXWITHIN1", "amount": 24,
                                "method": "bkash", "sms_time": now_ms - 1740_000},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"] and r["verified"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_exp + 24, me["user"]
    print("✅ SMS ৩০ মিনিট expiry + Remove-এ verify বন্ধ, ভিতরে হলে চালু")

    # Database backup/restore: শুধু এডমিন, restore-এ Secret Key একই থাকবে
    code, r = call("/api/admin/db/backup", headers=demo(222))
    assert code == 403, (code, r)
    _, me = call("/api/me", headers=demo(222))
    secret_before = me["user"]["sms_secret"]
    code, r = call("/api/admin/db/backup", headers=demo(111))
    assert r["ok"] and r["size"] > 100 and r["data_b64"], r.keys()
    backup_b64 = r["data_b64"]
    code, r = call("/api/admin/db/restore", {"data_b64": "aGVsbG8="}, demo(111))
    assert not r["ok"], r  # ভুয়া ফাইল restore হবে না
    code, r = call("/api/admin/db/restore", {"data_b64": backup_b64}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["sms_secret"] == secret_before, "restore-এ Secret Key বদলে গেছে"
    print("✅ Database backup/restore + Secret Key অপরিবর্তিত")

    # Binance Pay: শুধু অটো যাচাই, manual approve নেই। Pay ID + API
    # Key/Secret না থাকলে লিংকই হবে না; guide panel-এ থাকবে
    guide_html = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "static", "index.html"),
                      encoding="utf-8").read()
    for needle in ("API Management", "Create API", "System Generated",
                   "Enable Reading", "Enable Withdrawals", "Unrestricted",
                   "BEP20", "Secret শুধু"):
        assert needle in guide_html, needle
    assert "binanceReviewCard" not in guide_html
    # Binance card প্রোফাইলের উপরেই (অটো পে সেটআপের আগে), নিয়ম দেখুন বাটনে সব নিয়ম
    assert 'id="binanceCard"' in guide_html
    assert guide_html.index('id="binanceCard"') < guide_html.index("অটো পে সেটআপ")
    assert "নিয়ম দেখুন" in guide_html and 'id="binanceRules"' in guide_html
    assert "Binance-এর সব নিয়ম" in guide_html
    assert "list থেকে পুরো মুছে যাবে" in guide_html
    _, me3 = call("/api/me", headers=demo(333))
    brand3 = me3["user"]["brand_key"]
    code, r = call("/api/payment/create", {"amount": 500, "method": "binance"},
                   {"BRAND-KEY": brand3})
    assert not r["ok"] and "UID" in r["error"], r  # ঠিকানা নেই, কিন্তু Binance list-এ থাকে
    code, r = call("/api/settings/save",
                   {"binance_pay_id": "123456789", "binance_rate": 100,
                    "binance_api_key": "x" * 30}, demo(333))
    assert not r["ok"], r  # Key একা বসবে না, Secret-ও লাগবে
    # শুধু UID/Pay ID/BEP20, API Key নেই — লিংক হবে, প্রমাণ approve পথে যাবে
    code, r = call("/api/settings/save",
                   {"binance_pay_id": "123456789", "binance_uid": "987654321",
                    "binance_bep20": "0xABCDEF0123456789ABCDEF0123456789ABCDEF01",
                    "binance_trc20": "TABCDEF0123456789ABCDEF0123456789",
                    "binance_rate": 100},
                   demo(333))
    assert r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    _labels = [d["label"] for d in me3["user"]["binance_destinations"]]
    assert "Binance UID" in _labels and "BEP20 (BSC)" in _labels, _labels
    code, r = call("/api/payment/create", {"amount": 500, "method": "binance"},
                   {"BRAND-KEY": brand3})
    assert r["ok"] and r["binance_destinations"], r
    code, r = call("/api/settings/save",
                   {"binance_pay_id": "123456789", "binance_rate": 100,
                    "binance_api_key": "k" * 40,
                    "binance_api_secret": "s" * 40}, demo(333))
    assert r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["binance_api_set"] and me3["user"]["binance_pay_id"] == "123456789", me3["user"]
    assert "s" * 40 not in json.dumps(me3) and "k" * 40 not in json.dumps(me3)
    assert "binance_review" not in me3, me3.keys()
    code, r = call("/api/payment/create", {"amount": 500, "method": "binance"},
                   {"BRAND-KEY": brand3})
    assert r["ok"] and r["pay_to"] == "987654321" and r["usdt_amount"] == 5.0, r
    bpid = r["payment_id"]
    with urllib.request.urlopen(BASE + "/api/pay/" + bpid, timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert info["methods"]["binance"]["on"] and info["methods"]["binance"]["usdt"] == 5.0, info
    assert "brand_key" not in json.dumps(info) and "review" not in info, info
    # ভুয়া key দিয়ে API মিলবে না — pending থাকবে, credit হবে না,
    # একই Order ID দিয়ে আবার চেষ্টা করা যাবে
    code, r = call(f"/api/pay/{bpid}/verify",
                   {"trx_id": "BNORDER001", "method": "binance"})
    assert not r["ok"] and r["status"] == "pending", r
    code, r = call(f"/api/pay/{bpid}/verify",
                   {"trx_id": "BNORDER001", "method": "binance"})
    assert r["status"] == "pending", r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["balance"] == 0, me3["user"]
    # UID/BEP20 প্রমাণ: এডমিন approve করলে একবারই credit
    code, r = call("/api/admin/payment/decide",
                   {"payment_id": bpid, "action": "approve"}, demo(111))
    assert r["ok"], r
    code, r = call("/api/admin/payment/decide",
                   {"payment_id": bpid, "action": "approve"}, demo(111))
    assert not r["ok"], r  # দ্বিতীয়বার হবে না
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["balance"] == 500, me3["user"]
    # পরের test-এর জন্য balance আবার 0 ধরে নেওয়া হবে না — admin কেটে দাও
    call("/api/admin/user/balance", {"tg_id": "333", "amount": -500}, demo(111))
    # Key মুছলেও Binance list-এ থাকে (UID/BEP20 আছে), লিংকও হয়
    code, r = call("/api/settings/save", {"binance_api_clear": True}, demo(333))
    assert r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert not me3["user"]["binance_api_set"], me3["user"]
    assert me3["settings"]["binance_auto_on"] == "1", me3["settings"]
    code, r = call("/api/payment/create", {"amount": 500, "method": "binance"},
                   {"BRAND-KEY": brand3})
    assert r["ok"], r
    with urllib.request.urlopen(BASE + "/api/pay/" + r["payment_id"], timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert info["methods"]["binance"]["on"], info
    assert info["methods"]["binance"]["destinations"], info
    # এডমিন Binance বন্ধ করলে নতুন লিংক হবে না
    call("/api/settings/save",
         {"binance_api_key": "k" * 40, "binance_api_secret": "s" * 40},
         demo(333))
    code, r = call("/api/admin/settings/save",
                   {"settings": {"binance_on": "0", "binance_number": "987654321",
                                 "binance_rate": "100"}}, demo(111))
    assert r["ok"], r
    code, r = call("/api/payment/create", {"amount": 100, "method": "binance"},
                   {"BRAND-KEY": brand3})
    assert not r["ok"], r
    code, r = call("/api/admin/settings/save",
                   {"settings": {"binance_on": "1"}}, demo(111))
    assert r["ok"], r
    # Binance ডিপোজিট: এডমিন UID/BEP20 বসালে list+ঠিকানা দেখাবে
    code, r = call("/api/admin/settings/save",
                   {"settings": {"binance_uid": "111222333",
                                 "binance_bep20": "0x1111111111111111111111111111111111111111",
                                 "binance_trc20": "T111111111111111111111111111111111"}},
                   demo(111))
    assert r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["settings"]["binance_auto_on"] == "1", me3["settings"]
    assert me3["settings"]["binance_uid"] == "111222333", me3["settings"]
    assert any(d["key"] == "bep20" for d in me3["settings"]["binance_destinations"])
    # এডমিন নিজের প্রোফাইলে Pay ID + API বসালে ডিপোজিট অপশন চালু,
    # কিন্তু ভুয়া Order ID অটো মিলবে না — জমা/credit কিছুই হবে না,
    # একই Order ID দিয়ে আবার চেষ্টা চলবে
    call("/api/settings/save",
         {"binance_pay_id": "987654321", "binance_rate": 100,
          "binance_api_key": "a" * 40, "binance_api_secret": "b" * 40},
         demo(111))
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["settings"]["binance_auto_on"] == "1", me3["settings"]
    # ভুয়া Order ID অটো মিলবে না — pending প্রমাণ জমবে, credit হবে না;
    # একই Order ID দ্বিতীয়বার জমবে না
    code, r = call("/api/deposit/create",
                   {"method": "binance", "amount": 200,
                    "trx_id": "BNDEP00001"}, demo(333))
    assert r["ok"] and not r["auto_approved"], r
    code, r = call("/api/deposit/create",
                   {"method": "binance", "amount": 200,
                    "trx_id": "BNDEP00001"}, demo(333))
    assert not r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["balance"] == 0, me3["user"]
    _dep = [d for d in me3["deposits"] if d["trx_id"] == "BNDEP00001"]
    assert _dep and _dep[0]["status"] == "pending", me3["deposits"]
    # এডমিন approve করলে একবারই credit, আবার approve হবে না
    code, r = call("/api/admin/deposit/decide",
                   {"id": _dep[0]["id"], "action": "approve"}, demo(111))
    assert r["ok"], r
    code, r = call("/api/admin/deposit/decide",
                   {"id": _dep[0]["id"], "action": "approve"}, demo(111))
    assert not r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["balance"] == 200, me3["user"]
    call("/api/admin/user/balance", {"tg_id": "333", "amount": -200}, demo(111))
    # পুরনো pending Binance ডিপোজিট এডমিন approve পারবে (একবারই)
    import sqlite3 as _sq
    _db = _sq.connect("/tmp/autopay-test.db")
    _cur = _db.execute(
        "INSERT INTO deposits(tg_id,method,amount,trx_id,created) "
        "VALUES('333','binance',200,'BNDEPOLD01',strftime('%s','now'))")
    _db.commit(); _old_dep = _cur.lastrowid; _db.close()
    code, r = call("/api/admin/deposit/decide",
                   {"id": _old_dep, "action": "approve"}, demo(111))
    assert r["ok"], r
    _, me3 = call("/api/me", headers=demo(333))
    assert me3["user"]["balance"] == 200, me3["user"]
    call("/api/admin/user/balance", {"tg_id": "333", "amount": -200}, demo(111))
    print("✅ Binance: সবসময় list-এ/UID-PayID-BEP20-TRC20/প্রমাণ approve একবারই")

    # Page gate security: demo ছাড়া আলাদা server-এ link খুললে শুধু
    # ছোট loader যাবে, panel code না; initData যাচাই হলেই আসল page।
    import hashlib as _hl, hmac as _hm, time as _t, urllib.parse as _up
    env2 = dict(os.environ, ADMIN_IDS="111", BOT_TOKEN="123:testtoken",
                SECRET_KEY="testsecret12345678901234567890",
                DB_PATH="/tmp/autopay-test2.db", PORT="18100")
    env2.pop("ALLOW_DEMO", None)
    for f in ("/tmp/autopay-test2.db", "/tmp/autopay-test2.db-wal",
              "/tmp/autopay-test2.db-shm"):
        if os.path.exists(f):
            os.remove(f)
    proc2 = subprocess.Popen([sys.executable, "server.py"], env=env2,
                             cwd=os.path.dirname(os.path.abspath(__file__)))
    B2 = "http://127.0.0.1:18100"

    def get2(path, cookie=""):
        req = urllib.request.Request(B2 + path, headers={"Cookie": cookie})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), e.headers

    def init_data(uid):
        pairs = {"auth_date": str(int(_t.time())),
                 "user": json.dumps({"id": uid, "first_name": "T"})}
        check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = _hm.new(b"WebAppData", b"123:testtoken", _hl.sha256).digest()
        pairs["hash"] = _hm.new(secret, check.encode(), _hl.sha256).hexdigest()
        return _up.urlencode(pairs)

    def verify2(page, uid, inject=False):
        req = urllib.request.Request(
            B2 + "/api/page/verify", method="POST",
            data=json.dumps({"page": page, "initData": init_data(uid),
                             "inject": inject}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read().decode()), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode()), e.headers

    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(B2 + "/health", timeout=2)
                break
            except Exception:
                time.sleep(0.1)
        code, html, hdrs = get2("/")
        assert code == 200 and 'id="siteName"' not in html and len(html) < 6000, html[:200]
        assert "Content-Security-Policy" in hdrs, hdrs
        code, html, _ = get2("/admin")
        assert 'id="v-dash"' not in html and len(html) < 6000, html[:200]
        for p in ("/static/index.html", "/server.py", "/data.db", "/.env"):
            code, _, _ = get2(p)
            assert code == 403, (p, code)
        code, r, _ = verify2("admin", 222)
        assert code == 403, (code, r)  # সাধারণ ইউজার admin page পাবে না
        code, r, hdrs = verify2("member", 222)
        assert code == 200 and r["ok"], (code, r)
        cookie = hdrs.get("Set-Cookie", "").split(";")[0]
        assert cookie.startswith("ap_page_member="), cookie
        code, html, _ = get2("/", cookie)
        assert 'id="siteName"' in html and "contextmenu" in html, html[:200]
        assert "testsecret" not in html and "testtoken" not in html
        code, html, _ = get2("/admin", cookie)
        assert 'id="v-dash"' not in html  # member cookie-তে admin page না
        code, r, hdrs = verify2("admin", 111)
        cookie = hdrs.get("Set-Cookie", "").split(";")[0]
        code, html, _ = get2("/admin", cookie)
        assert 'id="v-dash"' in html and "contextmenu" in html, html[:200]
        code, r, _ = verify2("admin", 111, inject=True)
        assert r["ok"] and 'id="v-dash"' in r["html"], r.keys()
        code, html, _ = get2("/pay/demo")
        assert code == 200 and "contextmenu" in html
        # User-এর দেওয়া real বিকাশ/নগদ/রকেট pic: route-এ ছবি যাবে,
        # panel/payment page-এ আঁকা SVG logo থাকবে না
        for pth, magic in (("/img/bkash.png", b"\x89PNG"),
                           ("/img/nagad.jpg", b"\xff\xd8"),
                           ("/img/rocket.jpg", b"\xff\xd8")):
            with urllib.request.urlopen(B2 + pth, timeout=5) as r:
                body = r.read()
                assert r.status == 200 and body.startswith(magic) and len(body) > 1000, pth
                assert r.headers.get_content_type().startswith("image/"), pth
        for page in ("index.html", "pay.html"):
            h = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "static", page), encoding="utf-8").read()
            for url in ("/img/bkash.png", "/img/nagad.jpg", "/img/rocket.jpg"):
                assert url in h, (page, url)
            assert 'aria-label="bKash"><rect' not in h, page
            assert 'aria-label="Nagad"><rect' not in h, page
            assert 'aria-label="Rocket"><rect' not in h, page
        print("✅ Real বিকাশ/নগদ/রকেট pic সব জায়গায়, আঁকা logo বাদ")
        print("✅ Page gate: link-এ শুধু loader, যাচাই হলেই আসল page, code ফাইল বন্ধ")
    finally:
        proc2.terminate()


    # Welcome pic + effect + live channel + manual/auto control
    import base64 as _b64
    code, r = call("/api/admin/welcome-photo",
                   {"data_b64": _b64.b64encode(b"\xff\xd8\xff\xe0" + b"x"*200).decode()},
                   demo(222))
    assert code == 403, (code, r)
    code, r = call("/api/admin/welcome-photo",
                   {"data_b64": _b64.b64encode(b"notanimage").decode()}, demo(111))
    assert not r["ok"], r
    code, r = call("/api/admin/welcome-photo",
                   {"data_b64": _b64.b64encode(b"\xff\xd8\xff\xe0" + b"x"*200).decode()},
                   demo(111))
    assert r["ok"], r
    with urllib.request.urlopen(BASE + "/img/welcome", timeout=5) as resp:
        assert resp.status == 200 and resp.read()[:3] == b"\xff\xd8\xff"
        assert resp.headers.get_content_type() == "image/jpeg"
    code, r = call("/api/admin/dashboard", headers=demo(111))
    assert r["settings"]["welcome_photo_set"] is True, r["settings"]
    code, r = call("/api/admin/settings/save", {"settings": {
        "panel_effect": "snow", "effect_on": "1", "welcome_photo_on": "1",
        "live_on_deposit": "1", "live_on_plan": "0"}}, demo(111))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["settings"]["panel_effect"] == "snow", me["settings"]
    assert me["settings"]["manual_deposit_on"] == "1", me["settings"]
    code, r = call("/api/admin/settings/save",
                   {"settings": {"panel_effect": "bogus"}}, demo(111))
    code, r = call("/api/admin/dashboard", headers=demo(111))
    assert r["settings"]["panel_effect"] == "glow", r["settings"]
    assert r["settings"]["live_on_plan"] == "0", r["settings"]
    code, r = call("/api/admin/live-test", {}, demo(111))
    assert not r["ok"], r  # channel বসানো নেই
    # manual বন্ধ থাকলে admin approve বন্ধ, চালু করলে হবে
    code, r = call("/api/deposit/create",
                   {"method": "bkash", "amount": 60, "trx_id": "MANUALTEST1"}, demo(222))
    assert r["ok"] and not r["auto_approved"], r
    code, r = call("/api/admin/deposits", headers=demo(111))
    dep_id = [d for d in r["deposits"] if d["trx_id"] == "MANUALTEST1"][0]["id"]
    call("/api/admin/settings/save",
         {"settings": {"manual_deposit_on": "0"}}, demo(111))
    code, r = call("/api/admin/deposit/decide",
                   {"id": dep_id, "action": "approve"}, demo(111))
    assert not r["ok"] and "ম্যানুয়াল" in r["error"], r
    call("/api/admin/settings/save",
         {"settings": {"manual_deposit_on": "1", "live_on_plan": "1"}}, demo(111))
    code, r = call("/api/admin/deposit/decide",
                   {"id": dep_id, "action": "approve"}, demo(111))
    assert r["ok"], r
    code, r = call("/api/admin/welcome-photo", {"clear": True}, demo(111))
    assert r["ok"], r
    print("✅ Welcome pic, effect, live channel toggle, manual/auto control ঠিক আছে")

    # Telegram message: premium emoji + বড় সাজানো card (panel-এ emoji নয়)
    _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "server.py"), encoding="utf-8").read()
    assert "tg-emoji emoji-id" in _src and "def live_card" in _src
    assert _src.count("live_card(") >= 8, _src.count("live_card(")
    assert "icon_custom_emoji_id" in _src
    print("✅ Telegram message premium emoji + সাজানো card, panel emoji ছাড়া")

    # ডিপোজিট ফি + সব মাধ্যম: ফি ১% ON হলে ১০০ নিতে ১০১ পাঠাতে হবে,
    # ব্যালেন্সে ১০০; OFF/ফ্রি হলে ১০০ পাঠালে ১০০
    code, r = call("/api/admin/settings/save", {"settings": {
        "deposit_fee_on": "1", "deposit_fee_percent": "1",
        "upay_number": "01700000001", "cellfin_number": "01700000002",
        "tap_number": "01700000003", "surecash_number": "01700000004",
        "mcash_number": "01700000005", "okwallet_number": "01700000006"}},
        demo(111))
    assert r["ok"], r
    code, r = call("/api/admin/dashboard", headers=demo(111))
    assert r["settings"]["deposit_fee_on"] == "1", r["settings"]
    assert r["settings"]["upay_number"] == "01700000001", r["settings"]
    # মেম্বার নিজের App থেকে নিজের নম্বর বসালেন (এডমিনের global নয়)
    code, r = call("/api/sms/numbers",
                   {"bkash": ["01711111111"], "nagad": ["01933333333"],
                    "upay": ["01800000001"], "cellfin": ["01800000002"]},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"], r
    # প্রতি মেম্বারের নিজের ফি: 222 নিজে App sync দিয়ে ১% ON করলেন;
    # এডমিন global ফি ON থাকলেও অন্য মেম্বার 333 ফ্রি থাকবেন
    code, r = call("/api/sms/numbers",
                   {"bkash": ["01711111111"], "nagad": ["01933333333"],
                    "upay": ["01800000001"], "cellfin": ["01800000002"],
                    "fee": {"on": "1", "percent": "1"}},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["deposit_fee_on"] and me["user"]["deposit_fee_percent"] == 1, me["user"]
    _, me_b = call("/api/me", headers=demo(333))
    assert not me_b["user"]["deposit_fee_on"], me_b["user"]
    code, r = call("/api/payment/create", {"amount": 100, "method": "bkash"},
                   {"BRAND-KEY": me_b["user"]["brand_key"]})
    assert r["ok"] and r["fee"] == 0 and r["send_amount"] == 100, r
    call("/api/admin/user/plan", {"tg_id": "222", "plan": "pro", "days": 30}, demo(111))
    _, me = call("/api/me", headers=demo(222))
    bal_fee = me["user"]["balance"]
    code, r = call("/api/payment/create", {"amount": 137, "method": "upay"},
                   {"BRAND-KEY": brand})
    assert r["ok"] and r["fee"] == 1.37 and r["send_amount"] == 138.37, r
    pid_fee = r["payment_id"]
    with urllib.request.urlopen(BASE + "/api/pay/" + pid_fee, timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert info["amount"] == 137 and info["send_amount"] == 138.37, info
    # শুধু মেম্বারের নিজের ON+বসানো মাধ্যম: upay নিজের নম্বরে ON,
    # Binance UID বসাননি বলে লুকানো (এডমিনের UID থাকলেও), rocket নম্বর
    # নেই বলে লুকানো
    assert info["methods"]["upay"]["on"], info
    assert info["methods"]["upay"]["number"] == "01800000001", info
    assert not info["methods"]["binance"]["on"], info
    assert not info["methods"]["rocket"]["on"], info
    # ১০০ পাঠালে মিলবে না, ১০১ পাঠালে মিলবে, credit ১০০ একবারই
    code, r = call("/api/sms", {"trx_id": "TRXFEE100A", "amount": 137,
                                "method": "upay"}, {"X-SMS-Secret": my_sms})
    assert r["ok"] and not r["verified"], r
    code, r = call("/api/sms", {"trx_id": "TRXFEE101A", "amount": 138.37,
                                "method": "upay"}, {"X-SMS-Secret": my_sms})
    assert r["ok"] and r["verified"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["balance"] == bal_fee + 137, me["user"]
    # ফি OFF = ফ্রি (মেম্বার নিজে প্রোফাইল থেকে বন্ধ করলেন)
    code, r = call("/api/settings/save",
                   {"deposit_fee_on": "0", "deposit_fee_percent": "1"}, demo(222))
    assert r["ok"], r
    call("/api/admin/settings/save",
         {"settings": {"deposit_fee_on": "0"}}, demo(111))
    code, r = call("/api/payment/create", {"amount": 100, "method": "cellfin"},
                   {"BRAND-KEY": brand})
    assert r["ok"] and r["fee"] == 0 and r["send_amount"] == 100, r
    print("✅ ডিপোজিট ফি ১০০+১%=১০১, ফ্রি ১০০=১০০, সব মাধ্যম")

    # মেম্বার নিজে Binance UID বসালে তার পেজে দেখাবে; OFF করলে লুকাবে
    code, r = call("/api/settings/save",
                   {"binance_uid": "555666777", "binance_rate": 100}, demo(222))
    assert r["ok"], r
    code, r = call("/api/payment/create", {"amount": 100, "method": "binance"},
                   {"BRAND-KEY": brand})
    assert r["ok"], r
    with urllib.request.urlopen(BASE + "/api/pay/" + r["payment_id"], timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert info["methods"]["binance"]["on"], info
    assert info["methods"]["binance"]["number"] == "555666777", info
    # প্রোফাইল থেকে OFF
    code, r = call("/api/settings/save", {"methods_off": ["binance"]}, demo(222))
    assert r["ok"], r
    _, me = call("/api/me", headers=demo(222))
    assert me["user"]["methods_off"] == ["binance"], me["user"]
    code, r = call("/api/payment/create", {"amount": 100, "method": "binance"},
                   {"BRAND-KEY": brand})
    assert not r["ok"], r
    code, r = call("/api/payment/create", {"amount": 100, "method": "bkash"},
                   {"BRAND-KEY": brand})
    with urllib.request.urlopen(BASE + "/api/pay/" + r["payment_id"], timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert not info["methods"]["binance"]["on"] and info["methods"]["bkash"]["on"], info
    # App থেকে OFF sync (bkash OFF, binance আবার ON)
    code, r = call("/api/sms/numbers",
                   {"bkash": ["01711111111"], "nagad": ["01933333333"],
                    "upay": ["01800000001"], "cellfin": ["01800000002"],
                    "off": ["bkash"]},
                   {"X-SMS-Secret": my_sms})
    assert r["ok"], r
    code, r = call("/api/payment/create", {"amount": 100, "method": "binance"},
                   {"BRAND-KEY": brand})
    assert r["ok"], r
    with urllib.request.urlopen(BASE + "/api/pay/" + r["payment_id"], timeout=5) as resp:
        info = json.loads(resp.read().decode())
    assert info["methods"]["binance"]["on"], info
    assert not info["methods"]["bkash"]["on"], info
    # আবার সব ON
    call("/api/settings/save", {"methods_off": []}, demo(222))
    print("✅ মেম্বারের নিজের ON+বসানো মাধ্যমই তার পেজে, OFF/না-বসানো লুকানো")

    print("\n🎉 সব test পাস")
finally:
    proc.terminate()
