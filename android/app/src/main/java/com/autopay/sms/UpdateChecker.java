package com.autopay.sms;

import android.app.Activity;
import android.app.AlertDialog;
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
 * 🔄 App update popup system:
 * App খুললেই server-এর /api/app/version check হয়। Server-এ নতুন version
 * থাকলে বাংলা popup আসে — "⬇️ এখনই আপডেট করুন" চাপলেই নতুন APK
 * download হয়ে install screen খোলে (একই signing key, তাই পুরনোটার
 * উপরেই update হবে, setup/নম্বর/history থেকে যাবে)।
 *
 * ভবিষ্যতে নতুন version বের করলে server.py-তে APP_VERSION_CODE/NAME
 * বাড়ালেই পুরনো App-গুলোতে নিজে নিজে popup যাবে।
 */
public final class UpdateChecker {

    /** Server URL বসানো না থাকলেও popup যেন আসে — মূল server। */
    private static final String DEFAULT_SERVER =
            "https://web-production-446519ca.up.railway.app";

    /** এই session-এ কোন version-এর popup দেখানো হয়েছে (বারবার না আসে)। */
    private static int shownForCode = 0;
    private static boolean checking = false;

    private UpdateChecker() {
    }

    public static int currentVersionCode(Activity a) {
        try {
            PackageInfo pi = a.getPackageManager()
                    .getPackageInfo(a.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28
                    ? (int) pi.getLongVersionCode() : pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    public static String currentVersionName(Activity a) {
        try {
            PackageInfo pi = a.getPackageManager()
                    .getPackageInfo(a.getPackageName(), 0);
            return pi.versionName == null ? "" : pi.versionName;
        } catch (Exception e) {
            return "";
        }
    }

    private static String serverBase(Activity a) {
        String s = Sender.prefs(a).getString("server", "").trim()
                .replaceAll("/+$", "");
        return s.startsWith("https://") ? s : DEFAULT_SERVER;
    }

    /**
     * App খুললে (onResume) ডাকুন — নীরবে check করে, নতুন version
     * থাকলেই শুধু popup দেখায়। manual=true হলে (প্রোফাইলের বাটন)
     * ফলাফল যাই হোক toast-এ জানায়।
     */
    public static void check(Activity a, boolean manual) {
        if (checking) return;
        checking = true;
        final String base = serverBase(a);
        final int mine = currentVersionCode(a);
        new Thread(() -> {
            JSONObject info = getJson(base + "/api/app/version");
            checking = false;
            if (info == null || !info.optBoolean("ok")) {
                if (manual) {
                    a.runOnUiThread(() -> toast(a,
                            "❌ আপডেট check করা যায়নি — ইন্টারনেট দেখুন"));
                }
                return;
            }
            int latest = info.optInt("version_code", 0);
            int min = info.optInt("min_version_code", 0);
            if (latest <= mine) {
                if (manual) {
                    a.runOnUiThread(() -> toast(a,
                            "✅ আপনার App-ই সর্বশেষ (v"
                                    + currentVersionName(a) + ")"));
                }
                return;
            }
            if (!manual && shownForCode == latest) return;
            shownForCode = latest;
            String name = info.optString("version_name", "");
            String msg = info.optString("message", "");
            String url = info.optString("download_url", "");
            if (url.startsWith("/")) url = base + url;
            if (url.isEmpty()) url = base + "/download/app.apk";
            // cache-এ পুরনো APK থাকলে যেন সেটা না নামে
            final String dl = url + (url.contains("?") ? "&" : "?") + "v=" + latest;
            final boolean force = min > 0 && mine < min;
            a.runOnUiThread(() -> showPopup(a, name, msg, dl, force));
        }).start();
    }

    private static void showPopup(Activity a, String versionName, String msg,
                                  String downloadUrl, boolean force) {
        if (a.isFinishing()) return;
        String body = "AutoPay SMS App-এর নতুন version v" + versionName
                + " এসেছে।\nআপনার এখনকার version: v" + currentVersionName(a)
                + "\n\n" + (msg == null || msg.isEmpty()
                        ? "আপডেট করলে সব নতুন সুবিধা পাবেন, আগের setup সব থেকে যাবে।"
                        : msg);
        AlertDialog.Builder b = new AlertDialog.Builder(a)
                .setTitle("🔄 App আপডেট করুন")
                .setMessage(body)
                .setCancelable(!force)
                .setPositiveButton("⬇️ এখনই আপডেট করুন",
                        (d, w) -> downloadAndInstall(a, downloadUrl));
        if (!force) {
            b.setNegativeButton("পরে করব", null);
        }
        b.show();
    }

    /** নতুন APK download করে install screen খোলে। */
    private static void downloadAndInstall(Activity a, String url) {
        // Android 8+: এই App থেকে install-এর অনুমতি আগে লাগবে
        if (Build.VERSION.SDK_INT >= 26
                && !a.getPackageManager().canRequestPackageInstalls()) {
            toast(a, "⚙️ আগে “Install unknown apps” Allow করুন, তারপর আবার আপডেট চাপুন");
            try {
                Intent i = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + a.getPackageName()));
                a.startActivity(i);
            } catch (Exception e) {
                toast(a, "Settings → Apps → AutoPay SMS → Install unknown apps → Allow করুন");
            }
            return;
        }
        ProgressDialog pd = new ProgressDialog(a);
        pd.setTitle("⬇️ আপডেট download হচ্ছে");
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
                    toast(a, "❌ Download হয়নি — ইন্টারনেট দেখে আবার চেষ্টা করুন");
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
            toast(a, "📦 Install চাপুন — পুরনোটার উপরেই update হবে");
        } catch (Exception e) {
            toast(a, "❌ Install screen খোলা যায়নি — মিনি অ্যাপের API পেজ থেকে download করুন");
        }
    }

    private static JSONObject getJson(String url) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8000);
            conn.setUseCaches(false);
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
}
