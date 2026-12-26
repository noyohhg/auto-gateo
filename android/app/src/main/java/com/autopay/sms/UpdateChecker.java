package com.autopay.sms;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.app.ProgressDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 *  App update popup system:
 * App খুললেই server-এর /api/app/version check হয়। Server-এ নতুন version
 * থাকলে বাংলা popup আসে — "এখনই আপডেট করুন"চাপলেই নতুন APK
 * download হয়ে install screen খোলে (একই signing key, তাই পুরনোটার
 * উপরেই update হবে, setup/নম্বর/history থেকে যাবে)।
 *
 * ভবিষ্যতে নতুন version বের করলে server.py-তে APP_VERSION_CODE/NAME
 * বাড়ালেই পুরনো App-গুলোতে নিজে নিজে popup যাবে।
 */
public final class UpdateChecker {

    /**
     * Server URL বসানো না থাকলেও / ভুল থাকলেও popup যেন আসে —
     * মূল server। আগের server-টাও fallback হিসেবে check হয়, কারণ
     * পুরনো App-এ আগের link সেভ থাকতে পারে।
     */
    private static final String DEFAULT_SERVER =
            "https://web-production-03820eb5.up.railway.app";
    private static final String FALLBACK_SERVER =
            "https://web-production-446519ca.up.railway.app";

    /**
     * Popup একবার দেখানোর পর এই সময়ের মধ্যে আবার দেখানো হয় না।
     * আগে "session-এ একবার" ছিল — কিন্তু foreground service-এর জন্য
     * App বন্ধ করলেও process বেঁচে থাকে, তাই একবার popup মিস হলে
     * আর কখনো আসত না। এখন সময়ভিত্তিক: ৩০ মিনিট পর আবার আসবে,
     * আর popup সত্যিই দেখানো হলেই শুধু "দেখানো" ধরা হয়।
     */
    // আগে ৩০ মিনিট চুপ থাকত — একবার "পরে করব" চাপলে বা popup মিস হলে
    // user বারবার App খুললেও popup আসত না, মনে হতো update আসেই না।
    // এখন: নতুন version code এলেই সঙ্গে সঙ্গে, আর একই version বন্ধ
    // করলেও ৫ মিনিট পর আবার আসবে। App খোলা থাকলেও প্রতি মিনিটে
    // check হয় (MainActivity), background-এ থাকলে notification আসে।
    private static final long RESHOW_AFTER_MS = 5L * 60L * 1000L;
    private static volatile long checkingSince = 0;
    private static volatile AlertDialog currentDialog = null;

    private UpdateChecker() {
    }

    public static int currentVersionCode(Context a) {
        try {
            PackageInfo pi = a.getPackageManager()
                    .getPackageInfo(a.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28
                    ? (int) pi.getLongVersionCode() : pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    public static String currentVersionName(Context a) {
        try {
            PackageInfo pi = a.getPackageManager()
                    .getPackageInfo(a.getPackageName(), 0);
            return pi.versionName == null ? "" : pi.versionName;
        } catch (Exception e) {
            return "";
        }
    }

    /** সেভ করা Server URL থেকে শুধু scheme+host (ভুল path থাকলেও চলবে)। */
    private static String normalizeBase(String s) {
        if (s == null) return "";
        s = s.trim();
        if (!s.startsWith("https://")) return "";
        int slash = s.indexOf('/', "https://".length());
        return slash > 0 ? s.substring(0, slash) : s;
    }

    /** যেসব server-এ version check হবে: সেভ করা, মূল, আগেরটা। */
    private static java.util.List<String> serverBases(Context a) {
        java.util.List<String> out = new java.util.ArrayList<>();
        // মূল server আগে — সেভ করা পুরনো server পুরনো version দিলে
        // সেটা যেন নতুন update ঢেকে না দেয়।
        out.add(DEFAULT_SERVER);
        String saved = normalizeBase(
                Sender.prefs(a).getString("server", ""));
        if (!saved.isEmpty() && !out.contains(saved)) out.add(saved);
        if (!out.contains(FALLBACK_SERVER)) out.add(FALLBACK_SERVER);
        return out;
    }

    /**
     * App খুললে (onResume) ডাকুন — নীরবে check করে, নতুন version
     * থাকলেই শুধু popup দেখায়। manual=true হলে (প্রোফাইলের বাটন)
     * ফলাফল যাই হোক toast-এ জানায়।
     */
    public static void check(Activity a, boolean manual) {
        long now = System.currentTimeMillis();
        // আগের check আটকে থাকলে (২০ সেকেন্ডের বেশি) নতুনটা চলবে;
        // manual বাটনে চাপলে চুপ করে ফিরে যাবে না, জানিয়ে দেবে।
        if (checkingSince > 0 && now - checkingSince < 20000) {
            if (manual) toast(a, "আপডেট check হচ্ছে, একটু অপেক্ষা করুন…");
            return;
        }
        checkingSince = now;
        if (manual) toast(a, "আপডেট check হচ্ছে…");
        final java.util.List<String> bases = serverBases(a);
        final int mine = currentVersionCode(a);
        new Thread(() -> {
          try {
            JSONObject info = null;
            String base = DEFAULT_SERVER;
            // সব server check করে সবচেয়ে নতুন version-টাই নেওয়া হয় —
            // কোনো পুরনো server আগে উত্তর দিয়ে update ঢাকতে পারবে না।
            for (int attempt = 0; attempt < 2 && info == null; attempt++) {
                for (String b : bases) {
                    JSONObject r = getJson(b + "/api/app/version?t="
                            + System.currentTimeMillis());
                    if (r != null && r.optBoolean("ok")
                            && (info == null || r.optInt("version_code", 0)
                                    > info.optInt("version_code", 0))) {
                        info = r;
                        base = b;
                    }
                }
                if (info == null && attempt == 0) {
                    try {
                        Thread.sleep(1500);
                    } catch (InterruptedException ignored) {
                    }
                }
            }
            if (info == null) {
                if (manual) {
                    a.runOnUiThread(() -> toast(a,
                            "আপডেট check করা যায়নি — ইন্টারনেট দেখে আবার চাপুন"));
                }
                return;
            }
            int latest = info.optInt("version_code", 0);
            int min = info.optInt("min_version_code", 0);
            final boolean force = min > 0 && mine < min;
            // Home banner-এর জন্য সেভ + refresh broadcast — popup
            // কোনো কারণে মিস হলেও App-এ update বাটন দেখা যাবে।
            Sender.prefs(a).edit()
                    .putInt("update_latest_code", latest)
                    .putString("update_latest_name",
                            info.optString("version_name", ""))
                    .apply();
            try {
                Intent upd = new Intent(Sender.ACTION_UPDATED);
                upd.setPackage(a.getPackageName());
                a.sendBroadcast(upd);
            } catch (Exception ignored) {
            }
            if (latest <= mine) {
                if (manual) {
                    a.runOnUiThread(() -> toast(a,
                            "আপনার App-ই সর্বশেষ (v"
                                    + currentVersionName(a) + ")"));
                }
                return;
            }
            // Force update হলে কখনো চুপ থাকা যাবে না — App খুললেই
            // popup। শুধু optional update-এ ৫ মিনিটের বিরতি।
            if (!manual && !force) {
                int shownCode = Sender.prefs(a)
                        .getInt("update_shown_code", 0);
                long shownAt = Sender.prefs(a)
                        .getLong("update_shown_at", 0);
                if (shownCode == latest
                        && System.currentTimeMillis() - shownAt
                                < RESHOW_AFTER_MS) {
                    return;
                }
            }
            String name = info.optString("version_name", "");
            String msg = info.optString("message", "");
            String url = info.optString("download_url", "");
            if (url.startsWith("/")) url = base + url;
            if (url.isEmpty()) url = base + "/download/app.apk";
            final String dl = url + (url.contains("?") ? "&" : "?") + "v=" + latest;
            a.runOnUiThread(() -> {
                if (showPopup(a, name, msg, dl, force)) {
                    Sender.prefs(a).edit()
                            .putInt("update_shown_code", latest)
                            .putLong("update_shown_at",
                                    System.currentTimeMillis())
                            .apply();
                }
            });
          } finally {
            checkingSince = 0;
          }
        }).start();
    }

    private static boolean showPopup(Activity a, String versionName,
                                     String msg, String downloadUrl,
                                     boolean force) {
        if (a.isFinishing() || a.isDestroyed()) return false;
        // আগের dialog আটকে থাকলে (Activity বদলে গেলে) reset —
        // static flag আটকে থেকে popup চিরদিন বন্ধ হবে না।
        if (currentDialog != null) {
            if (currentDialog.isShowing()) return true;
            currentDialog = null;
        }
        String body = "QuickPay SMS App-এর নতুন version v" + versionName
                + "এসেছে।\nআপনার এখনকার version: v" + currentVersionName(a)
                + "\n\n" + (msg == null || msg.isEmpty()
                        ? "আপডেট করলে সব নতুন সুবিধা পাবেন, আগের setup সব থেকে যাবে।"
                        : msg);
        AlertDialog.Builder b = new AlertDialog.Builder(a)
                .setTitle("App আপডেট করুন")
                .setMessage(body)
                .setCancelable(!force)
                .setPositiveButton("এখনই আপডেট করুন",
                        (d, w) -> downloadAndInstall(a, downloadUrl));
        if (!force) {
            b.setNegativeButton("পরে করব", null);
        }
        try {
            AlertDialog d = b.create();
            d.setOnDismissListener(x -> {
                if (currentDialog == d) currentDialog = null;
            });
            currentDialog = d;
            d.show();
            return true;
        } catch (Exception e) {
            currentDialog = null;
            return false;
        }
    }

    /** নতুন APK download করে install screen খোলে। */
    private static void downloadAndInstall(Activity a, String url) {
        // Android 8+: এই App থেকে install-এর অনুমতি আগে লাগবে
        if (Build.VERSION.SDK_INT >= 26
                && !a.getPackageManager().canRequestPackageInstalls()) {
            toast(a, "আগে “Install unknown apps” Allow করুন, তারপর আবার আপডেট চাপুন");
            try {
                Intent i = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + a.getPackageName()));
                a.startActivity(i);
            } catch (Exception e) {
                toast(a, "Settings > Apps > QuickPay SMS > Install unknown apps Allow করুন");
            }
            return;
        }
        ProgressDialog pd = new ProgressDialog(a);
        pd.setTitle("আপডেট download হচ্ছে");
        pd.setMessage("একটু অপেক্ষা করুন…");
        pd.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        pd.setMax(100);
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            File out = new File(a.getCacheDir(), "autopay-update.apk");
            boolean ok = download(url, out, pct ->
                    a.runOnUiThread(() -> pd.setProgress(pct)));
            a.runOnUiThread(() -> {
                pd.dismiss();
                if (!ok || !out.isFile() || out.length() < 10000) {
                    toast(a, "Download হয়নি — ইন্টারনেট দেখে আবার চেষ্টা করুন");
                    return;
                }
                install(a, out);
            });
        }).start();
    }

    private interface Progress {
        void on(int pct);
    }

    private static boolean download(String url, File out, Progress progress) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(60000);
            conn.setUseCaches(false);
            conn.setRequestProperty("Cache-Control", "no-cache");
            conn.setInstanceFollowRedirects(true);
            if (conn.getResponseCode() != 200) return false;
            long total = conn.getContentLengthLong();
            long done = 0;
            try (InputStream in = conn.getInputStream();
                 FileOutputStream fos = new FileOutputStream(out)) {
                byte[] buf = new byte[16384];
                int n;
                while ((n = in.read(buf)) > 0) {
                    fos.write(buf, 0, n);
                    done += n;
                    if (total > 0) progress.on((int) (done * 100 / total));
                }
            }
            return true;
        } catch (Exception e) {
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static void install(Activity a, File apk) {
        try {
            Uri uri = Uri.parse("content://" + a.getPackageName()
                    + ".fileprovider/" + apk.getName());
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_ACTIVITY_NEW_TASK);
            a.startActivity(i);
            toast(a, "Install চাপুন — পুরনোটার উপরেই update হবে");
        } catch (Exception e) {
            toast(a, "Install screen খোলা যায়নি — মিনি অ্যাপের API পেজ থেকে download করুন");
        }
    }

    private static JSONObject getJson(String url) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8000);
            conn.setUseCaches(false);
            conn.setRequestProperty("Cache-Control", "no-cache");
            conn.setRequestProperty("Pragma", "no-cache");
            if (conn.getResponseCode() != 200) return null;
            StringBuilder sb = new StringBuilder();
            try (BufferedReader br = new BufferedReader(new InputStreamReader(
                    conn.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) sb.append(line);
            }
            return new JSONObject(sb.toString());
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static void toast(Activity a, String s) {
        Toast.makeText(a, s, Toast.LENGTH_LONG).show();
    }

    /**
     * Background check (InstantService প্রতি ৫ মিনিটে ডাকে): App বন্ধ
     * থাকলেও নতুন version বের হলেই notification যাবে, tap করলেই App
     * খুলে update popup আসবে। একই version-এর notification একবারই।
     */
    public static void checkInBackground(Context ctx) {
        final Context app = ctx.getApplicationContext();
        new Thread(() -> {
            JSONObject info = null;
            for (String b : serverBases(app)) {
                JSONObject r = getJson(b + "/api/app/version?t="
                        + System.currentTimeMillis());
                if (r != null && r.optBoolean("ok")) { info = r; break; }
            }
            if (info == null) return;
            int latest = info.optInt("version_code", 0);
            Sender.prefs(app).edit()
                    .putInt("update_latest_code", latest)
                    .putString("update_latest_name",
                            info.optString("version_name", ""))
                    .apply();
            if (latest <= currentVersionCode(app)) return;
            if (Sender.prefs(app).getInt("update_notified_code", 0) == latest) return;
            // Notification OFF থাকলে চুপচাপ বাদ — App খুললেই popup
            // আসবে, আর notified mark করা হবে না যাতে পরে জানা যায়।
            String name = info.optString("version_name", "");
            NotificationManager nm = (NotificationManager)
                    app.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationChannel ch = new NotificationChannel(
                        "quickpay_update", "App আপডেট",
                        NotificationManager.IMPORTANCE_HIGH);
                ch.setDescription("নতুন version এলে খবর দেবে");
                nm.createNotificationChannel(ch);
            }
            Intent open = new Intent(app, MainActivity.class);
            open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                    | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(app, 77, open,
                    PendingIntent.FLAG_UPDATE_CURRENT
                            | PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder b = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(app, "quickpay_update")
                    : new Notification.Builder(app);
            try {
                if (Build.VERSION.SDK_INT >= 24
                        && !nm.areNotificationsEnabled()) return;
                nm.notify(77, b.setContentTitle("QuickPay App আপডেট করুন")
                        .setContentText("নতুন version v" + name
                                + " এসেছে — tap করে আপডেট করুন")
                        .setSmallIcon(android.R.drawable.stat_sys_download_done)
                        .setContentIntent(pi)
                        .setAutoCancel(true)
                        .build());
                Sender.prefs(app).edit()
                        .putInt("update_notified_code", latest).apply();
            } catch (Exception ignored) {
                // notification permission না থাকলেও App/service চলবে
            }
        }).start();
    }
}
