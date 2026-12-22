package com.autopay.sms;

import android.content.Context;
import android.content.SharedPreferences;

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
 */
public final class Sender {

    private static final String PREF = "autopay_sms";
    private static final Object LOCK = new Object();
    private static final int HISTORY_MAX = 100;

    private Sender() {
    }

    public static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE);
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
            for (String m : new String[]{"bkash", "nagad", "rocket"}) {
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
                out.put("bkash", new JSONArray());
                out.put("nagad", new JSONArray());
                out.put("rocket", new JSONArray());
            } catch (JSONException ignored) {
            }
        }
        return out;
    }

    public static void saveNumbers(Context ctx, JSONObject numbers) {
        SharedPreferences.Editor e = prefs(ctx).edit()
                .putString("numbers_json", numbers.toString());
        // পুরনো একক নম্বরের জায়গাতেও প্রথম নম্বরটা রাখি (phoneFor-এর জন্য)
        for (String m : new String[]{"bkash", "nagad", "rocket"}) {
            JSONArray arr = numbers.optJSONArray(m);
            e.putString(m, arr != null && arr.length() > 0 ? arr.optString(0) : "");
        }
        e.apply();
    }

    public static String phoneFor(Context ctx, String method) {
        JSONArray arr = numbers(ctx).optJSONArray(method);
        return arr != null && arr.length() > 0 ? arr.optString(0) : "";
    }

    /** নম্বরের list server-এ sync করে (background thread-এ ডাকুন)।
     *  প্রথম নম্বরটাই কাস্টমার payment page-এ দেখবে। */
    public static String syncNumbers(Context ctx) {
        if (!isConfigured(ctx)) {
            return "💾 নম্বর ফোনে সেভ হয়েছে — Server URL + Secret Key বসালে server-এও যাবে";
        }
        JSONObject resp = post(ctx, "/api/sms/numbers", numbers(ctx));
        if (resp == null) {
            return "💾 নম্বর ফোনে সেভ হয়েছে, server-এ পাঠানো যায়নি — ইন্টারনেট দেখে আবার সেভ করুন";
        }
        if (resp.optBoolean("ok")) {
            return resp.optString("msg", "✅ নম্বর সেভ হয়েছে");
        }
        return "⚠️ " + resp.optString("error", "নম্বর সেভ হয়নি");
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
        prefs(ctx).edit().putString(key, arr.toString()).apply();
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
        for (int i = 0; i < h.length(); i++) {
            JSONObject o = h.optJSONObject(i);
            if (o != null && trx.equals(o.optString("trx")) && o.optLong("time") == time) {
                try {
                    o.put("state", state);
                    o.put("status", statusBn(state));
                } catch (JSONException ignored) {
                }
            }
        }
        writeList(ctx, "history", h);
    }

    public static String statusBn(String state) {
        if ("verified".equals(state)) return "✅ Verify হয়েছে";
        if ("unverified".equals(state)) return "🟠 Server-এ গেছে, এখনো মেলেনি";
        return "⏳ পাঠানো বাকি";
    }

    /** পুরনো version-এর entry-তে state নেই — status লেখা থেকে বুঝে নিই। */
    public static String stateOf(JSONObject o) {
        String s = o.optString("state", "");
        if (!s.isEmpty()) {
            return s;
        }
        String st = o.optString("status", "");
        if (st.contains("গেছে")) return "unverified";
        return "pending";
    }

    public static JSONArray history(Context ctx) {
        synchronized (LOCK) {
            return readList(ctx, "history");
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
                if (o == null || o.optLong("time") < start) {
                    continue;
                }
                double amt = o.optDouble("amount");
                total++;
                taka += amt;
                String s = stateOf(o);
                if ("verified".equals(s)) {
                    verified++;
                    verifiedTaka += amt;
                } else if ("unverified".equals(s)) {
                    unverified++;
                    missTaka += amt;
                } else {
                    pending++;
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
        handle(ctx, r, sender, raw, false);
    }

    /** Manually যোগ করা message (background thread-এ ডাকুন)। ফলাফলের লেখা ফেরত দেয়। */
    public static String addManual(Context ctx, SmsParser.Result r, String raw) {
        return handle(ctx, r, "manual", raw, true);
    }

    private static String handle(Context ctx, SmsParser.Result r, String sender,
                                 String raw, boolean manual) {
        synchronized (LOCK) {
            JSONObject item = new JSONObject();
            long time = System.currentTimeMillis();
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
            addHistory(ctx, item);
            String state = sendOne(ctx, item);
            if (state == null) {
                JSONArray pending = readList(ctx, "pending");
                pending.put(item);
                writeList(ctx, "pending", pending);
                setState(ctx, r.trxId, time, "pending");
                return "⏳ পাঠানো যায়নি — queue-তে রাখা হয়েছে, ইন্টারনেট/setup ঠিক হলে নিজে যাবে";
            }
            setState(ctx, r.trxId, time, state);
            return statusBn(state);
        }
    }

    /** Queue-তে থাকা SMS আবার পাঠানোর চেষ্টা (background thread-এ ডাকুন)। */
    public static int retryPending(Context ctx) {
        synchronized (LOCK) {
            JSONArray pending = readList(ctx, "pending");
            JSONArray left = new JSONArray();
            int sent = 0;
            for (int i = 0; i < pending.length(); i++) {
                JSONObject item = pending.optJSONObject(i);
                if (item == null) {
                    continue;
                }
                String state = sendOne(ctx, item);
                if (state != null) {
                    sent++;
                    setState(ctx, item.optString("trx"), item.optLong("time"), state);
                } else {
                    left.put(item);
                }
            }
            writeList(ctx, "pending", left);
            return sent;
        }
    }

    /**
     * একটা message server-এ পাঠায়।
     * ফেরত: "verified" / "unverified", পাঠানো না গেলে null।
     */
    private static String sendOne(Context ctx, JSONObject item) {
        if (!isConfigured(ctx)) {
            return null;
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
            JSONObject resp = post(ctx, "/api/sms", body);
            if (resp == null || !resp.optBoolean("ok")) {
                return null;
            }
            boolean verified = resp.optBoolean("verified")
                    || resp.optJSONArray("matched") != null
                    && resp.optJSONArray("matched").length() > 0;
            return verified ? "verified" : "unverified";
        } catch (Exception e) {
            return null;
        }
    }

    /** "সংযোগ পরীক্ষা" বাটন: server + secret ঠিক কিনা। */
    public static String ping(Context ctx) {
        if (!isConfigured(ctx)) {
            return "⚠️ আগে Server URL আর Secret Key বসিয়ে সেভ করুন";
        }
        JSONObject resp = post(ctx, "/api/sms/ping", new JSONObject());
        if (resp == null) {
            return "❌ সার্ভারে পৌঁছানো যায়নি — Server URL আর ইন্টারনেট দেখুন";
        }
        if (resp.optBoolean("ok")) {
            return "✅ সংযোগ ঠিক আছে, setup শেষ!";
        }
        return "❌ " + resp.optString("error", "Secret Key ঠিক নেই");
    }

    private static JSONObject post(Context ctx, String path, JSONObject body) {
        HttpURLConnection conn = null;
        try {
            String server = prefs(ctx).getString("server", "").replaceAll("/+$", "");
            conn = (HttpURLConnection) new URL(server + path).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(20000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("X-SMS-Secret", prefs(ctx).getString("secret", ""));
            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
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
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }
}
