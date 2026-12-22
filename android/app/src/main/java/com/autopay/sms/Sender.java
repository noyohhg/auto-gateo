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

/**
 * Setup (server URL, নিজের SMS secret, নিজের নম্বর), পাঠানোর queue আর
 * শেষ পাঠানো SMS-এর history — সব ফোনেই থাকে, secret ফোন ছাড়ে না
 * (শুধু নিজের server-এ header হয়ে যায়)।
 */
public final class Sender {

    private static final String PREF = "autopay_sms";
    private static final Object LOCK = new Object();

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

    public static String phoneFor(Context ctx, String method) {
        return prefs(ctx).getString(method, "");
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

    /** History-তে নতুন entry সবার উপরে, সর্বোচ্চ ২০টা। */
    private static void addHistory(Context ctx, JSONObject item) {
        JSONArray old = readList(ctx, "history");
        JSONArray out = new JSONArray();
        out.put(item);
        for (int i = 0; i < old.length() && out.length() < 20; i++) {
            out.put(old.optJSONObject(i));
        }
        writeList(ctx, "history", out);
    }

    private static void setStatus(Context ctx, String trx, long time, String status) {
        JSONArray h = readList(ctx, "history");
        for (int i = 0; i < h.length(); i++) {
            JSONObject o = h.optJSONObject(i);
            if (o != null && trx.equals(o.optString("trx")) && o.optLong("time") == time) {
                try {
                    o.put("status", status);
                } catch (JSONException ignored) {
                }
            }
        }
        writeList(ctx, "history", h);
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

    // ------------------------------------------------------------ পাঠানো
    /** SMS এলে ডাকা হয় (background thread-এ)। পাঠাতে না পারলে queue-তে থাকে। */
    public static void handleSms(Context ctx, SmsParser.Result r, String sender, String raw) {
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
                item.put("status", "পাঠানো হচ্ছে…");
            } catch (JSONException ignored) {
            }
            addHistory(ctx, item);
            if (sendOne(ctx, item)) {
                setStatus(ctx, r.trxId, time, "✅ সার্ভারে গেছে");
            } else {
                JSONArray pending = readList(ctx, "pending");
                pending.put(item);
                writeList(ctx, "pending", pending);
                setStatus(ctx, r.trxId, time, "⏳ পাঠানো বাকি (ইন্টারনেট/setup দেখুন)");
            }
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
                if (sendOne(ctx, item)) {
                    sent++;
                    setStatus(ctx, item.optString("trx"), item.optLong("time"),
                            "✅ সার্ভারে গেছে");
                } else {
                    left.put(item);
                }
            }
            writeList(ctx, "pending", left);
            return sent;
        }
    }

    private static boolean sendOne(Context ctx, JSONObject item) {
        if (!isConfigured(ctx)) {
            return false;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("trx_id", item.optString("trx"));
            body.put("amount", item.optDouble("amount"));
            body.put("method", item.optString("method"));
            body.put("sender", item.optString("sender"));
            body.put("phone", phoneFor(ctx, item.optString("method")));
            body.put("raw", item.optString("raw"));
            JSONObject resp = post(ctx, "/api/sms", body);
            return resp != null && resp.optBoolean("ok");
        } catch (Exception e) {
            return false;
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
