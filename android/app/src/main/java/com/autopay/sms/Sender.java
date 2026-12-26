package com.autopay.sms;

import android.content.Context;
import android.content.Intent;
import android.Manifest;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Calendar;

/**
 * Setup (server URL, নিজের SMS secret, নিজের নম্বর), পাঠানোর queue আর
 * সব message-এর হিসাব — সব ফোনেই থাকে, secret ফোন ছাড়ে না
 * (শুধু নিজের server-এ header হয়ে যায়)।
 *
 * প্রতিটা message-এর state:
 *   verified   — server বলেছে deposit/payment মিলেছে (verify হয়েছে)
 *   unverified — server-এ গেছে, কিন্তু এখনো কোনো deposit-এর সঙ্গে মেলেনি
 *   pending    — পাঠানো বাকি (ইন্টারনেট/setup সমস্যা), queue-তে আছে
 *   expired    — মেসেজ ধরার ৩০ মিনিট পার, আর verify হবে না
 *   removed    — Remove বাটনে সরানো, আর verify হবে না
 */
public final class Sender {

    private static final String PREF = "autopay_sms";
    public static final String[] METHODS = {"bkash", "nagad", "rocket",
            "upay", "cellfin", "tap", "surecash", "mcash", "okwallet"};
    /** সব মাধ্যম — Binanceসহ। হোম card, মেসেজ যোগ, সব list-এ এটাই।
     *  Binance-এর SMS নেই, তাই নম্বরের বদলে UID/Pay ID/BEP20 ইত্যাদি। */
    public static final String[] ALL_METHODS = {"bkash", "nagad", "rocket",
            "upay", "cellfin", "tap", "surecash", "mcash", "okwallet",
            "binance"};
    public static final String[] BINANCE_KEYS = {"uid", "pay_id", "bep20",
            "trc20", "erc20", "polygon", "arbitrum", "solana", "rate"};
    /** History বদলালেই এই broadcast যায় — খোলা হোম সঙ্গে সঙ্গে update হয়। */
    public static final String ACTION_UPDATED = "com.autopay.sms.UPDATED";
    private static final Object LOCK = new Object();
    private static final int HISTORY_MAX = 100;
    /** মেসেজ ধরার পর verify করার সময়সীমা: ৩০ মিনিট। */
    public static final long EXPIRY_MS = 30 * 60 * 1000L;

    private Sender() {
    }

    public static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    /** SMS পাঠানোর সময় ফোন ঘুমিয়ে পড়বে না (সর্বোচ্চ ৩০ সেকেন্ড)। */
    public static PowerManager.WakeLock wakeLock(Context ctx) {
        try {
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            if (pm == null) return null;
            PowerManager.WakeLock wl = pm.newWakeLock(
                    PowerManager.PARTIAL_WAKE_LOCK, "autopay:sms-instant");
            wl.setReferenceCounted(false);
            wl.acquire(30000);
            return wl;
        } catch (Exception e) {
            return null;
        }
    }

    public static boolean isEnabled(Context ctx) {
        return prefs(ctx).getBoolean("enabled", false);
    }

    public static boolean isConfigured(Context ctx) {
        SharedPreferences p = prefs(ctx);
        return !p.getString("server", "").isEmpty()
                && !p.getString("secret", "").isEmpty();
    }

    // ------------------------------------------------------------ নম্বর
    // নম্বর শুধু App-এর ভিতরেই add/edit/delete হয়, প্রতি method-এ একাধিক।
    // prefs-এ "numbers_json" = {"bkash":[...],"nagad":[...],"rocket":[...]}
    public static JSONObject numbers(Context ctx) {
        JSONObject out = new JSONObject();
        try {
            JSONObject saved = new JSONObject(
                    prefs(ctx).getString("numbers_json", "{}"));
            for (String m : METHODS) {
                JSONArray arr = saved.optJSONArray(m);
                if (arr == null) {
                    arr = new JSONArray();
                    // পুরনো version-এর একক নম্বর থাকলে সেটাই প্রথম নম্বর
                    String old = prefs(ctx).getString(m, "");
                    if (!old.isEmpty()) arr.put(old);
                }
                out.put(m, arr);
            }
        } catch (JSONException e) {
            try {
                for (String m : METHODS) out.put(m, new JSONArray());
            } catch (JSONException ignored) {
            }
        }
        return out;
    }

    public static void saveNumbers(Context ctx, JSONObject numbers) {
        SharedPreferences.Editor e = prefs(ctx).edit()
                .putString("numbers_json", numbers.toString());
        // পুরনো একক নম্বরের জায়গাতেও প্রথম নম্বরটা রাখি (phoneFor-এর জন্য)
        for (String m : METHODS) {
            JSONArray arr = numbers.optJSONArray(m);
            e.putString(m, arr != null && arr.length() > 0 ? arr.optString(0) : "");
        }
        e.apply();
    }

    /** Binance UID/Pay ID/BEP20 ইত্যাদি — App-এ সেভ, server-এ sync হয়। */
    public static JSONObject binanceFields(Context ctx) {
        JSONObject out = new JSONObject();
        try {
            JSONObject saved = new JSONObject(
                    prefs(ctx).getString("binance_json", "{}"));
            for (String k : BINANCE_KEYS) out.put(k, saved.optString(k, ""));
        } catch (JSONException ignored) { }
        return out;
    }

    /** মেম্বার নিজে যেসব মাধ্যম OFF করেছেন — কাস্টমার পেজে লুকাবে। */
    public static java.util.Set<String> methodsOff(Context ctx) {
        java.util.Set<String> out = new java.util.HashSet<>();
        String raw = prefs(ctx).getString("methods_off", "");
        for (String m : raw.split(",")) {
            if (!m.trim().isEmpty()) out.add(m.trim());
        }
        return out;
    }

    public static void setMethodOff(Context ctx, String method, boolean off) {
        java.util.Set<String> set = methodsOff(ctx);
        if (off) set.add(method); else set.remove(method);
        StringBuilder sb = new StringBuilder();
        for (String m : ALL_METHODS) {
            if (set.contains(m)) {
                if (sb.length() > 0) sb.append(",");
                sb.append(m);
            }
        }
        prefs(ctx).edit().putString("methods_off", sb.toString()).apply();
    }

    /** মেম্বারের নিজের ডিপোজিট ফি ON/OFF + % — App প্রোফাইল থেকে। */
    public static boolean feeOn(Context ctx) {
        return prefs(ctx).getBoolean("deposit_fee_on", false);
    }

    public static String feePercent(Context ctx) {
        return prefs(ctx).getString("deposit_fee_percent", "1");
    }

    public static void saveFee(Context ctx, boolean on, String percent) {
        prefs(ctx).edit().putBoolean("deposit_fee_on", on)
                .putBoolean("deposit_fee_set", true)
                .putString("deposit_fee_percent", percent).apply();
    }

    public static void saveBinanceFields(Context ctx, JSONObject fields) {
        prefs(ctx).edit().putString("binance_json", fields.toString()).apply();
    }

    public static String phoneFor(Context ctx, String method) {
        JSONArray arr = numbers(ctx).optJSONArray(method);
        return arr != null && arr.length() > 0 ? arr.optString(0) : "";
    }

    /** নম্বরের list server-এ sync করে (background thread-এ ডাকুন)।
     *  প্রথম নম্বরটাই কাস্টমার payment page-এ দেখবে। */
    public static String syncNumbers(Context ctx) {
        if (!isConfigured(ctx)) {
            return "নম্বর ফোনে সেভ হয়েছে — Server URL + Secret Key বসালে server-এও যাবে";
        }
        JSONObject payload = numbers(ctx);
        try {
            payload.put("binance", binanceFields(ctx));
            JSONArray off = new JSONArray();
            for (String m : methodsOff(ctx)) off.put(m);
            payload.put("off", off);
            // শুধু App থেকে ফি সেভ করলেই পাঠাবে — নাহলে মিনি অ্যাপে
            // সেট করা ফি নম্বর sync-এ মুছে যেত
            if (prefs(ctx).getBoolean("deposit_fee_set", false)) {
                JSONObject fee = new JSONObject();
                fee.put("on", feeOn(ctx) ? "1" : "0");
                fee.put("percent", feePercent(ctx));
                payload.put("fee", fee);
            }
        }
        catch (JSONException ignored) { }
        JSONObject resp = post(ctx, "/api/sms/numbers", payload);
        if (resp == null) {
            return "নম্বর ফোনে সেভ হয়েছে, server-এ পাঠানো যায়নি — ইন্টারনেট দেখে আবার সেভ করুন";
        }
        if (resp.optBoolean("ok")) {
            return resp.optString("msg", "নম্বর সেভ হয়েছে");
        }
        return resp.optString("error", "নম্বর সেভ হয়নি");
    }

    // ------------------------------------------------------------ queue/history
    private static JSONArray readList(Context ctx, String key) {
        try {
            return new JSONArray(prefs(ctx).getString(key, "[]"));
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    private static void writeList(Context ctx, String key, JSONArray arr) {
        // commit (apply না): SMS পাঠানোর আগেই history ফোনে সেভ হয়ে থাকবে,
        // ফোন মাঝপথে বন্ধ হলেও message হারাবে না
        prefs(ctx).edit().putString(key, arr.toString()).commit();
        if ("history".equals(key)) {
            notifyUpdated(ctx);
        }
    }

    /** খোলা App-এর হোম/list সঙ্গে সঙ্গে refresh করার খবর। */
    public static void notifyUpdated(Context ctx) {
        try {
            Intent i = new Intent(ACTION_UPDATED);
            i.setPackage(ctx.getPackageName());
            ctx.sendBroadcast(i);
        } catch (Exception ignored) {
        }
    }

    /** History-তে নতুন entry সবার উপরে, সর্বোচ্চ ১০০টা। */
    private static void addHistory(Context ctx, JSONObject item) {
        JSONArray old = readList(ctx, "history");
        JSONArray out = new JSONArray();
        out.put(item);
        for (int i = 0; i < old.length() && out.length() < HISTORY_MAX; i++) {
            JSONObject o = old.optJSONObject(i);
            if (o != null) {
                out.put(o);
            }
        }
        writeList(ctx, "history", out);
    }

    private static void setState(Context ctx, String trx, long time, String state) {
        JSONArray h = readList(ctx, "history");
        JSONArray out = new JSONArray();
        for (int i = 0; i < h.length(); i++) {
            JSONObject o = h.optJSONObject(i);
            if (o == null) {
                continue;
            }
            if (trx.equals(o.optString("trx")) && o.optLong("time") == time) {
                if ("removed".equals(state)) {
                    continue;   // remove করা মেসেজ list-এ থাকবেই না
                }
                try {
                    o.put("state", state);
                    o.put("status", statusBn(state));
                } catch (JSONException ignored) {
                }
            }
            out.put(o);
        }
        writeList(ctx, "history", out);
    }

    public static String statusBn(String state) {
        if ("verified".equals(state)) return "Verify হয়েছে";
        if ("unverified".equals(state)) return "Server-এ গেছে, এখনো মেলেনি";
        if ("expired".equals(state)) return "সময় শেষ — ৩০ মিনিট পার, আর verify হবে না";
        if ("removed".equals(state)) return "Remove করা হয়েছে — আর verify হবে না";
        return "পাঠানো বাকি";
    }

    /** Verify করার বাকি সময় (ms); শেষ হলে 0। */
    public static long remainingMs(JSONObject o) {
        return Math.max(0, o.optLong("time") + EXPIRY_MS
                - System.currentTimeMillis());
    }

    /**
     * পুরনো version-এর entry-তে state নেই — status লেখা থেকে বুঝে নিই।
     * Verify না হওয়া মেসেজ ৩০ মিনিট পার হলেই expired (server-ও আটকায়)।
     */
    public static String stateOf(JSONObject o) {
        if (o.optBoolean("removed")) {
            return "removed";
        }
        String s = o.optString("state", "");
        if (s.isEmpty()) {
            String st = o.optString("status", "");
            s = st.contains("গেছে") ? "unverified" : "pending";
        }
        if (!"verified".equals(s) && !"removed".equals(s)
                && o.optLong("time") > 0 && remainingMs(o) <= 0) {
            return "expired";
        }
        return s;
    }

    public static JSONArray history(Context ctx) {
        synchronized (LOCK) {
            JSONArray h = readList(ctx, "history");
            JSONArray out = new JSONArray();
            for (int i = 0; i < h.length(); i++) {
                JSONObject o = h.optJSONObject(i);
                if (o != null && !"removed".equals(stateOf(o))) {
                    out.put(o);
                }
            }
            if (out.length() != h.length()) {
                writeList(ctx, "history", out);   // পুরনো removed-ও মুছে গেল
            }
            return out;
        }
    }

    public static int pendingCount(Context ctx) {
        synchronized (LOCK) {
            return readList(ctx, "pending").length();
        }
    }

    /** আজকের হিসাব: [মোট, verify, হয়নি, বাকি, মোট টাকা, verify টাকা, miss টাকা] */
    public static double[] todayStats(Context ctx) {
        Calendar cal = Calendar.getInstance();
        cal.set(Calendar.HOUR_OF_DAY, 0);
        cal.set(Calendar.MINUTE, 0);
        cal.set(Calendar.SECOND, 0);
        cal.set(Calendar.MILLISECOND, 0);
        return statsSince(ctx, cal.getTimeInMillis());
    }

    /** সব সময়ের হিসাব (হিস্ট্রি পেজের জন্য), একই আকার। */
    public static double[] allStats(Context ctx) {
        return statsSince(ctx, 0);
    }

    private static double[] statsSince(Context ctx, long start) {
        synchronized (LOCK) {
            double total = 0, verified = 0, unverified = 0, pending = 0;
            double taka = 0, verifiedTaka = 0, missTaka = 0;
            JSONArray h = readList(ctx, "history");
            for (int i = 0; i < h.length(); i++) {
                JSONObject o = h.optJSONObject(i);
                if (o == null || o.optLong("time") < start
                        || "removed".equals(stateOf(o))) {
                    continue;   // remove করা মেসেজ হিসাবেও থাকবে না
                }
                double amt = o.optDouble("amount");
                total++;
                taka += amt;
                String s = stateOf(o);
                if ("verified".equals(s)) {
                    verified++;
                    verifiedTaka += amt;
                } else if ("pending".equals(s)) {
                    pending++;
                    missTaka += amt;
                } else {
                    // unverified / expired — সবই miss হিসেবে
                    unverified++;
                    missTaka += amt;
                }
            }
            return new double[]{total, verified, unverified, pending,
                    taka, verifiedTaka, missTaka};
        }
    }

    // ------------------------------------------------------------ পাঠানো
    /** SMS এলে ডাকা হয় (background thread-এ)। পাঠাতে না পারলে queue-তে থাকে। */
    public static void handleSms(Context ctx, SmsParser.Result r, String sender, String raw) {
        handle(ctx, r, sender, raw, false, 0);
    }

    /** একই TrxID আগে ধরা/queue/remove হয়ে থাকলে true — duplicate যাবে না। */
    public static boolean knownTrx(Context ctx, String trx) {
        synchronized (LOCK) {
            for (String key : new String[]{"history", "pending", "removals"}) {
                JSONArray a = readList(ctx, key);
                for (int i = 0; i < a.length(); i++) {
                    JSONObject o = a.optJSONObject(i);
                    if (o != null && trx != null
                            && trx.equalsIgnoreCase(o.optString("trx"))) {
                        return true;
                    }
                }
            }
            return false;
        }
    }

    /**
     * Missed SMS ধরার inbox scan: receiver কোনো কারণে না জাগলেও
     * (ফোন বন্ধ ছিল, App kill, permission পরে দেওয়া) inbox থেকে
     * টাকা-আসা SMS খুঁজে পাঠায়। Watermark থাকে, তাই পুরনো SMS
     * বার বার আসে না; প্রথমবার শেষ ১০ মিনিট, এরপর শেষ scan থেকে
     * (সর্বোচ্চ ২৪ ঘণ্টা পিছনে)। SMS-এর আসল সময়ই server-এ যায়,
     * তাই ৩০ মিনিট expiry-র নিয়ম বদলায় না।
     * ফেরত: নতুন ধরা SMS-এর সংখ্যা। Background thread-এ ডাকুন।
     */
    public static int scanInbox(Context ctx) {
        if (!isEnabled(ctx)) return 0;
        if (Build.VERSION.SDK_INT >= 23
                && ctx.checkSelfPermission(Manifest.permission.READ_SMS)
                        != PackageManager.PERMISSION_GRANTED) {
            return 0;
        }
        long now = System.currentTimeMillis();
        long wm = prefs(ctx).getLong("inbox_scan_wm", 0);
        long from = wm == 0 ? now - 35 * 60 * 1000L
                : Math.max(wm - 5 * 60 * 1000L, now - 24 * 3600 * 1000L);
        int found = 0;
        Cursor c = null;
        try {
            c = ctx.getContentResolver().query(
                    Uri.parse("content://sms/inbox"),
                    new String[]{"address", "body", "date"},
                    "date > ?", new String[]{String.valueOf(from)},
                    "date ASC");
            if (c == null) return 0;
            while (c.moveToNext()) {
                String addr = c.getString(0);
                String body = c.getString(1);
                long date = c.getLong(2);
                if (body == null) continue;
                SmsParser.Result r = SmsParser.parse(addr, body);
                if (r == null || knownTrx(ctx, r.trxId)) continue;
                long t = date > 0 && date <= now ? date : now;
                handle(ctx, r, addr == null ? "" : addr, body, false, t);
                found++;
            }
            prefs(ctx).edit().putLong("inbox_scan_wm", now)
                    .putLong("inbox_scan_at", now).apply();
        } catch (Exception ignored) {
            // inbox পড়া না গেলে পরের scan-এ আবার চেষ্টা হবে
        } finally {
            if (c != null) c.close();
        }
        return found;
    }

    /** শেষ inbox scan-এর সময় (0 = এখনো হয়নি)। */
    public static long lastScanAt(Context ctx) {
        return prefs(ctx).getLong("inbox_scan_at", 0);
    }

    /** Manually যোগ করা message (background thread-এ ডাকুন)। ফলাফলের লেখা ফেরত দেয়। */
    public static String addManual(Context ctx, SmsParser.Result r, String raw) {
        return handle(ctx, r, "manual", raw, true, 0);
    }

    private static String handle(Context ctx, SmsParser.Result r, String sender,
                                 String raw, boolean manual, long timeOverride) {
        if (!manual && knownTrx(ctx, r.trxId)) {
            return statusBn("unverified");   // আগেই ধরা হয়েছে, duplicate নয়
        }
        JSONObject item = new JSONObject();
        long time = timeOverride > 0 ? timeOverride : System.currentTimeMillis();
        try {
            item.put("trx", r.trxId);
            item.put("amount", r.amount);
            item.put("method", r.method);
            item.put("sender", sender == null ? "" : sender);
            item.put("raw", raw == null ? "" : raw);
            item.put("time", time);
            item.put("manual", manual);
            item.put("state", "pending");
            item.put("status", statusBn("pending"));
        } catch (JSONException ignored) {
        }
        synchronized (LOCK) {
            addHistory(ctx, item);   // হোমে সঙ্গে সঙ্গে দেখাবে
        }
        //  সঙ্গে সঙ্গে server-এ পাঠাই — কোনো queue/delay না, LOCK-এর বাইরে
        // যাতে একটায় দেরি হলেও পরের SMS আটকে না থাকে
        String state = sendOne(ctx, item);
        synchronized (LOCK) {
            if (state == null) {
                JSONArray pending = readList(ctx, "pending");
                pending.put(item);
                writeList(ctx, "pending", pending);
                setState(ctx, r.trxId, time, "pending");
                return "পাঠানো যায়নি — queue-তে রাখা হয়েছে, ইন্টারনেট এলেই সঙ্গে সঙ্গে যাবে";
            }
            setState(ctx, r.trxId, time, state);
            return statusBn(state);
        }
    }

    /**
     * Remove বাটন: মেসেজটা list থেকে পুরো মুছে যাবে, আর verify হবে না
     * (background thread-এ ডাকুন)। queue থেকেও সরবে, server-এও খবর যাবে।
     * Server-এ পাঠানো না গেলে removals queue-তে থাকবে — ইন্টারনেট
     * ফিরলেই আবার যাবে, ততক্ষণে SMS queue থেকে পাঠানোও বন্ধ।
     */
    public static String removeMessage(Context ctx, JSONObject item) {
        String trx = item.optString("trx");
        long time = item.optLong("time");
        synchronized (LOCK) {
            // list থেকে পুরো মুছে ফেলি — remove করলে মেসেজ আর থাকবে না
            JSONArray h = readList(ctx, "history");
            JSONArray kept = new JSONArray();
            for (int i = 0; i < h.length(); i++) {
                JSONObject o = h.optJSONObject(i);
                if (o != null && !(trx.equals(o.optString("trx"))
                        && o.optLong("time") == time)) {
                    kept.put(o);
                }
            }
            writeList(ctx, "history", kept);
            JSONArray pending = readList(ctx, "pending");
            JSONArray left = new JSONArray();
            for (int i = 0; i < pending.length(); i++) {
                JSONObject o = pending.optJSONObject(i);
                if (o != null && !trx.equals(o.optString("trx"))) {
                    left.put(o);
                }
            }
            writeList(ctx, "pending", left);
        }
        if (sendRemoval(ctx, item)) {
            return "মেসেজ remove হয়েছে — list থেকে মুছে গেছে, আর verify হবে না";
        }
        synchronized (LOCK) {
            JSONArray removals = readList(ctx, "removals");
            boolean known = false;
            for (int i = 0; i < removals.length(); i++) {
                JSONObject o = removals.optJSONObject(i);
                if (o != null && trx.equals(o.optString("trx"))) {
                    known = true;
                    break;
                }
            }
            if (!known) {
                removals.put(item);
                writeList(ctx, "removals", removals);
            }
        }
        return "মেসেজ remove হয়েছে — list থেকে মুছে গেছে, "
                + "server-এ খবর ইন্টারনেট এলেই যাবে, আর verify হবে না";
    }

    /** Remove-এর খবর server-এ পাঠায়; গেলে true। */
    private static boolean sendRemoval(Context ctx, JSONObject item) {
        if (!isConfigured(ctx)) {
            return false;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("trx_id", item.optString("trx"));
            body.put("amount", item.optDouble("amount"));
            body.put("method", item.optString("method"));
            body.put("sms_time", item.optLong("time"));
            JSONObject resp = post(ctx, "/api/sms/remove", body);
            return resp != null && resp.optBoolean("ok")
                    && resp.optBoolean("removed");
        } catch (Exception e) {
            return false;
        }
    }

    /** বাকি থাকা remove-এর খবর আবার পাঠায় (background thread-এ ডাকুন)। */
    public static void retryRemovals(Context ctx) {
        JSONArray removals;
        synchronized (LOCK) {
            removals = readList(ctx, "removals");
        }
        if (removals.length() == 0) {
            return;
        }
        JSONArray left = new JSONArray();
        for (int i = 0; i < removals.length(); i++) {
            JSONObject item = removals.optJSONObject(i);
            if (item != null && !sendRemoval(ctx, item)) {
                left.put(item);
            }
        }
        synchronized (LOCK) {
            JSONArray now = readList(ctx, "removals");
            for (int i = 0; i < now.length(); i++) {
                JSONObject o = now.optJSONObject(i);
                if (o == null) continue;
                boolean known = false;
                for (int j = 0; j < removals.length(); j++) {
                    JSONObject q = removals.optJSONObject(j);
                    if (q != null && q.optString("trx").equals(o.optString("trx"))) {
                        known = true;
                        break;
                    }
                }
                if (!known) left.put(o);
            }
            writeList(ctx, "removals", left);
        }
    }

    /** Queue-তে থাকা SMS আবার পাঠানোর চেষ্টা (background thread-এ ডাকুন)। */
    public static int retryPending(Context ctx) {
        retryRemovals(ctx);
        JSONArray pending;
        synchronized (LOCK) {
            pending = readList(ctx, "pending");
        }
        JSONArray left = new JSONArray();
        int sent = 0;
        for (int i = 0; i < pending.length(); i++) {
            JSONObject item = pending.optJSONObject(i);
            if (item == null || item.optBoolean("removed")) {
                continue;   // remove করা মেসেজ আর পাঠানো হবে না
            }
            String state = sendOne(ctx, item);
            if (state != null) {
                sent++;
                synchronized (LOCK) {
                    setState(ctx, item.optString("trx"), item.optLong("time"), state);
                }
            } else {
                left.put(item);
            }
        }
        synchronized (LOCK) {
            // মাঝখানে নতুন SMS queue-তে এলে সেটা হারাবে না
            JSONArray now = readList(ctx, "pending");
            for (int i = 0; i < now.length(); i++) {
                JSONObject o = now.optJSONObject(i);
                if (o == null) continue;
                boolean known = false;
                for (int j = 0; j < pending.length(); j++) {
                    JSONObject q = pending.optJSONObject(j);
                    if (q != null && q.optLong("time") == o.optLong("time")
                            && q.optString("trx").equals(o.optString("trx"))) {
                        known = true;
                        break;
                    }
                }
                if (!known) left.put(o);
            }
            writeList(ctx, "pending", left);
        }
        if (sent > 0) notifyUpdated(ctx);
        return sent;
    }

    /**
     * "মেলানো হয়নি" থাকা SMS আবার server-এ যাচাই: customer পরে
     * TrxID দিয়ে verify করলে app-এও "Verify হয়েছে" হয়ে যাবে।
     * Background thread-এ ডাকুন। ফেরত: নতুন verify হওয়ার সংখ্যা।
     */
    public static int recheckUnverified(Context ctx) {
        if (!isConfigured(ctx)) return 0;
        JSONArray ids = new JSONArray();
        long cutoff = System.currentTimeMillis() - 24 * 3600 * 1000L;
        synchronized (LOCK) {
            JSONArray h = readList(ctx, "history");
            for (int i = 0; i < h.length() && ids.length() < 50; i++) {
                JSONObject o = h.optJSONObject(i);
                if (o == null || o.optLong("time") < cutoff) continue;
                String s = o.optString("state", "");
                if ("unverified".equals(s) || "expired".equals(s)
                        || s.isEmpty()) {
                    ids.put(o.optString("trx"));
                }
            }
        }
        if (ids.length() == 0) return 0;
        JSONObject body = new JSONObject();
        try {
            body.put("trx_ids", ids);
        } catch (JSONException ignored) {
        }
        JSONObject resp = post(ctx, "/api/sms/status", body);
        if (resp == null || !resp.optBoolean("ok")) return 0;
        JSONObject status = resp.optJSONObject("status");
        if (status == null) return 0;
        int changed = 0;
        synchronized (LOCK) {
            JSONArray h = readList(ctx, "history");
            for (int i = 0; i < h.length(); i++) {
                JSONObject o = h.optJSONObject(i);
                if (o == null) continue;
                JSONObject st = status.optJSONObject(
                        o.optString("trx").toUpperCase(java.util.Locale.ROOT));
                if (st != null && st.optBoolean("verified")
                        && !"verified".equals(o.optString("state"))) {
                    try {
                        o.put("state", "verified");
                        o.put("status", statusBn("verified"));
                    } catch (JSONException ignored) {
                    }
                    changed++;
                }
            }
            if (changed > 0) writeList(ctx, "history", h);
        }
        return changed;
    }

    /** সংযোগ গরম রাখা (InstantService প্রতি ৩ মিনিটে ডাকে) — আসল SMS
     *  পাঠাতে DNS/TLS handshake-এ যেন সময় না লাগে। */
    public static void warmPing(Context ctx) {
        if (!isConfigured(ctx)) return;
        post(ctx, "/api/sms/ping", new JSONObject());
    }

    /**
     * একটা message server-এ পাঠায়।
     * ফেরত: "verified" / "unverified", পাঠানো না গেলে null।
     */
    private static String sendOne(Context ctx, JSONObject item) {
        if (!isConfigured(ctx)) {
            return null;
        }
        //  সঙ্গে সঙ্গে পাঠাই; নেট এক মুহূর্তের জন্য কাঁপলে ০.৪/১ সেকেন্ড
        // পর আবার চেষ্টা — মোট ৩ বার, তারপর queue (ইন্টারনেট ফিরলেই যাবে)
        long[] waits = {0, 400, 1000};
        for (long wait : waits) {
            if (wait > 0) {
                try {
                    Thread.sleep(wait);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    return null;
                }
            }
            try {
                JSONObject body = new JSONObject();
                body.put("trx_id", item.optString("trx"));
                body.put("amount", item.optDouble("amount"));
                body.put("method", item.optString("method"));
                body.put("sender", item.optString("sender"));
                body.put("phone", phoneFor(ctx, item.optString("method")));
                body.put("raw", item.optString("raw"));
                body.put("manual", item.optBoolean("manual"));
                // মেসেজ ধরার সময় — server ৩০ মিনিট expiry এখান থেকেই ধরবে,
                // দেরিতে পৌঁছালেও সময় বাড়বে না
                body.put("sms_time", item.optLong("time"));
                JSONObject resp = post(ctx, "/api/sms", body);
                if (resp == null) {
                    continue;   // নেট সমস্যা — আবার চেষ্টা
                }
                if (!resp.optBoolean("ok")) {
                    return null;   // secret ভুল জাতীয় — retry-তে লাভ নেই
                }
                if (resp.optBoolean("removed")) {
                    return "removed";
                }
                if (resp.optBoolean("expired")) {
                    return "expired";
                }
                boolean verified = resp.optBoolean("verified")
                        || resp.optJSONArray("matched") != null
                        && resp.optJSONArray("matched").length() > 0;
                return verified ? "verified" : "unverified";
            } catch (Exception e) {
                // আবার চেষ্টা
            }
        }
        return null;
    }

    /** "সংযোগ পরীক্ষা"বাটন: server + secret ঠিক কিনা। */
    public static String ping(Context ctx) {
        if (!isConfigured(ctx)) {
            return "আগে Server URL আর Secret Key বসিয়ে সেভ করুন";
        }
        JSONObject resp = post(ctx, "/api/sms/ping", new JSONObject());
        if (resp == null) {
            return "সার্ভারে পৌঁছানো যায়নি — Server URL আর ইন্টারনেট দেখুন";
        }
        if (resp.optBoolean("ok")) {
            return "সংযোগ ঠিক আছে, setup শেষ!";
        }
        return resp.optString("error", "Secret Key ঠিক নেই");
    }

    private static JSONObject post(Context ctx, String path, JSONObject body) {
        HttpURLConnection conn = null;
        try {
            String server = prefs(ctx).getString("server", "").replaceAll("/+$", "");
            conn = (HttpURLConnection) new URL(server + path).openConnection();
            conn.setRequestMethod("POST");
            //  instant: ছোট timeout, keep-alive সংযোগ আবার ব্যবহার হয়
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8000);
            conn.setDoOutput(true);
            conn.setUseCaches(false);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("Connection", "keep-alive");
            conn.setRequestProperty("X-SMS-Secret", prefs(ctx).getString("secret", ""));
            byte[] payload = body.toString().getBytes(StandardCharsets.UTF_8);
            conn.setFixedLengthStreamingMode(payload.length);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(payload);
            }
            int code = conn.getResponseCode();
            InputStream in = code >= 200 && code < 300
                    ? conn.getInputStream() : conn.getErrorStream();
            if (in == null) {
                return null;
            }
            StringBuilder sb = new StringBuilder();
            try (BufferedReader br = new BufferedReader(
                    new InputStreamReader(in, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line);
                }
            }
            return new JSONObject(sb.toString());
        } catch (Exception e) {
            if (conn != null) {
                conn.disconnect();
            }
            return null;
        }
    }
}
