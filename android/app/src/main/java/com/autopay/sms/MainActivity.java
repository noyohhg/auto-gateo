package com.autopay.sms;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Setup screen: Server URL, নিজের SMS Secret Key, নিজের নম্বর,
 * SMS permission, চালু/বন্ধ switch, শেষ পাঠানো SMS-এর list।
 * সব লেখা বাংলা, ছোট সাজানো সবুজ design।
 */
public class MainActivity extends Activity {

    private static final int REQ_SMS = 10;
    private static final int GREEN = Color.rgb(10, 157, 77);
    private static final int INK = Color.rgb(18, 36, 26);
    private static final int MUTED = Color.rgb(95, 114, 104);

    private EditText serverEt, secretEt, bkashEt, nagadEt, rocketEt;
    private Switch enabledSw;
    private TextView statusTv, historyTv;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(18), dp(16), dp(24));
        root.setBackgroundColor(Color.rgb(238, 246, 241));

        TextView title = text("⚡ AutoPay SMS", 22, INK, true);
        root.addView(title);
        root.addView(text("বিকাশ/নগদ/রকেটে টাকা আসার SMS থেকে TrxID নিজে নিজে "
                + "সার্ভারে পাঠাবে, ডিপোজিট অটো যাচাই হবে।", 13, MUTED, false));

        statusTv = card(root);
        statusTv.setTextSize(13.5f);

        root.addView(label("🌐 Server URL (মিনি অ্যাপের API পেজ থেকে কপি করুন)"));
        serverEt = field("https://আপনার-server.up.railway.app",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        root.addView(serverEt);

        root.addView(label("🔑 আপনার নিজের SMS Secret Key (মিনি অ্যাপের API পেজে আছে)"));
        secretEt = field("Secret Key বসান",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        root.addView(secretEt);

        root.addView(label("📱 নিজের বিকাশ নম্বর"));
        bkashEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        root.addView(bkashEt);
        root.addView(label("📱 নিজের নগদ নম্বর"));
        nagadEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        root.addView(nagadEt);
        root.addView(label("📱 নিজের রকেট নম্বর"));
        rocketEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        root.addView(rocketEt);

        LinearLayout switchRow = new LinearLayout(this);
        switchRow.setOrientation(LinearLayout.HORIZONTAL);
        switchRow.setGravity(Gravity.CENTER_VERTICAL);
        switchRow.setPadding(0, dp(14), 0, dp(4));
        TextView switchLabel = text("🟢 অটো পাঠানো চালু", 15, INK, true);
        switchLabel.setLayoutParams(new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        switchRow.addView(switchLabel);
        enabledSw = new Switch(this);
        switchRow.addView(enabledSw);
        root.addView(switchRow);

        root.addView(button("💾 সেভ করুন", v -> save()));
        root.addView(button("📩 SMS permission দিন", v -> askSmsPermission()));
        root.addView(button("🔋 ব্যাটারি সাশ্রয় বন্ধ করুন (App যেন ঘুমিয়ে না যায়)",
                v -> askBattery()));
        root.addView(button("✅ সংযোগ পরীক্ষা করুন", v -> ping()));
        root.addView(button("🔄 বাকি থাকা SMS আবার পাঠান", v -> retry()));

        TextView guide = card(root);
        guide.setText("📋 Setup ধাপ\n"
                + "১. Telegram বটের মিনি অ্যাপ → API পেজ থেকে Server URL আর "
                + "আপনার SMS Secret Key কপি করে উপরে বসান।\n"
                + "২. নিজের বিকাশ/নগদ/রকেট নম্বর বসান (মিনি অ্যাপের সেটিংসেও "
                + "একই নম্বর রাখুন)।\n"
                + "৩. “সেভ করুন” চাপ দিন, চালু switch ON করুন।\n"
                + "৪. “SMS permission দিন” → Allow করুন।\n"
                + "৫. “ব্যাটারি সাশ্রয় বন্ধ করুন” → Allow করুন, না হলে ফোন "
                + "App বন্ধ করে দিতে পারে।\n"
                + "৬. “সংযোগ পরীক্ষা” চাপ দিন — ✅ আসলেই setup শেষ।\n"
                + "৭. এরপর এই ফোনে টাকা আসার SMS এলেই TrxID সার্ভারে যাবে। "
                + "ফোনে ইন্টারনেট থাকতে হবে।\n"
                + "⚠️ Secret Key কাউকে দেবেন না। এই App শুধু বিকাশ/নগদ/রকেটের "
                + "টাকা-আসা SMS পড়ে, অন্য SMS পড়ে না।");

        root.addView(label("🧾 শেষ পাঠানো SMS"));
        historyTv = card(root);
        historyTv.setTextSize(13f);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);

        loadPrefs();
        enabledSw.setOnCheckedChangeListener((b, on) -> {
            Sender.prefs(this).edit().putBoolean("enabled", on).apply();
            refreshStatus();
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
        refreshHistory();
        // App খুললেই queue-তে থাকা SMS পাঠানোর চেষ্টা
        if (Sender.isEnabled(this) && Sender.pendingCount(this) > 0) {
            new Thread(() -> {
                Sender.retryPending(getApplicationContext());
                runOnUiThread(this::refreshHistory);
            }).start();
        }
    }

    // ------------------------------------------------------------ কাজ
    private void loadPrefs() {
        SharedPreferences p = Sender.prefs(this);
        serverEt.setText(p.getString("server", ""));
        secretEt.setText(p.getString("secret", ""));
        bkashEt.setText(p.getString("bkash", ""));
        nagadEt.setText(p.getString("nagad", ""));
        rocketEt.setText(p.getString("rocket", ""));
        enabledSw.setChecked(p.getBoolean("enabled", false));
    }

    private void save() {
        String server = serverEt.getText().toString().trim().replaceAll("/+$", "");
        String secret = secretEt.getText().toString().trim();
        if (!server.startsWith("https://")) {
            toast("⚠️ Server URL https:// দিয়ে শুরু হতে হবে");
            return;
        }
        if (secret.isEmpty()) {
            toast("⚠️ Secret Key বসান (মিনি অ্যাপের API পেজে আছে)");
            return;
        }
        String bkash = bkashEt.getText().toString().trim();
        String nagad = nagadEt.getText().toString().trim();
        String rocket = rocketEt.getText().toString().trim();
        if (bkash.isEmpty() && nagad.isEmpty() && rocket.isEmpty()) {
            toast("⚠️ অন্তত একটা নিজের নম্বর বসান");
            return;
        }
        Sender.prefs(this).edit()
                .putString("server", server)
                .putString("secret", secret)
                .putString("bkash", bkash)
                .putString("nagad", nagad)
                .putString("rocket", rocket)
                .putBoolean("enabled", enabledSw.isChecked())
                .apply();
        toast("✅ সেভ হয়েছে");
        refreshStatus();
    }

    private boolean hasSmsPermission() {
        return checkSelfPermission(Manifest.permission.RECEIVE_SMS)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void askSmsPermission() {
        if (hasSmsPermission()) {
            toast("✅ SMS permission আগেই দেওয়া আছে");
            return;
        }
        requestPermissions(new String[]{Manifest.permission.RECEIVE_SMS}, REQ_SMS);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == REQ_SMS) {
            toast(hasSmsPermission()
                    ? "✅ SMS permission পাওয়া গেছে"
                    : "⚠️ Permission না দিলে SMS পড়া যাবে না");
            refreshStatus();
        }
    }

    private void askBattery() {
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (pm != null && pm.isIgnoringBatteryOptimizations(getPackageName())) {
            toast("✅ ব্যাটারি সাশ্রয় আগেই বন্ধ আছে");
            return;
        }
        try {
            Intent i = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + getPackageName()));
            startActivity(i);
        } catch (Exception e) {
            toast("ফোনের Settings → Battery → এই App-কে Unrestricted করুন");
        }
    }

    private void ping() {
        saveQuiet();
        toast("⏳ পরীক্ষা হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.ping(getApplicationContext());
            runOnUiThread(() -> {
                toast(msg);
                refreshStatus();
            });
        }).start();
    }

    private void retry() {
        new Thread(() -> {
            int sent = Sender.retryPending(getApplicationContext());
            runOnUiThread(() -> {
                toast(sent > 0 ? "✅ " + sent + "টা SMS সার্ভারে গেছে"
                        : "পাঠানোর মতো বাকি SMS নেই / পাঠানো যায়নি");
                refreshHistory();
                refreshStatus();
            });
        }).start();
    }

    /** Ping-এর আগে ফর্মের লেখা সেভ করে নিই, যাতে পুরনো মান দিয়ে পরীক্ষা না হয়। */
    private void saveQuiet() {
        String server = serverEt.getText().toString().trim().replaceAll("/+$", "");
        String secret = secretEt.getText().toString().trim();
        if (server.startsWith("https://") && !secret.isEmpty()) {
            Sender.prefs(this).edit()
                    .putString("server", server)
                    .putString("secret", secret)
                    .putString("bkash", bkashEt.getText().toString().trim())
                    .putString("nagad", nagadEt.getText().toString().trim())
                    .putString("rocket", rocketEt.getText().toString().trim())
                    .apply();
        }
    }

    private void refreshStatus() {
        boolean perm = hasSmsPermission();
        boolean conf = Sender.isConfigured(this);
        boolean on = Sender.isEnabled(this);
        int pending = Sender.pendingCount(this);
        statusTv.setText("অবস্থা: " + (on && perm && conf ? "🟢 চালু আছে" : "🔴 এখনো পুরো চালু হয়নি")
                + "\n• অটো পাঠানো: " + (on ? "ON" : "OFF (switch চালু করুন)")
                + "\n• SMS permission: " + (perm ? "✅ দেওয়া আছে" : "❌ দেওয়া হয়নি")
                + "\n• Server + Secret Key: " + (conf ? "✅ বসানো আছে" : "❌ বসানো হয়নি")
                + (pending > 0 ? "\n• পাঠানো বাকি: " + pending + "টা SMS" : ""));
    }

    private void refreshHistory() {
        JSONArray h = Sender.history(this);
        if (h.length() == 0) {
            historyTv.setText("এখনো কোনো SMS পাঠানো হয়নি। টাকা আসার SMS এলে এখানে দেখাবে।");
            return;
        }
        StringBuilder sb = new StringBuilder();
        SimpleDateFormat fmt = new SimpleDateFormat("dd MMM, hh:mm a", Locale.ENGLISH);
        for (int i = 0; i < h.length(); i++) {
            JSONObject o = h.optJSONObject(i);
            if (o == null) {
                continue;
            }
            if (i > 0) {
                sb.append("\n\n");
            }
            sb.append(SmsParser.methodBn(o.optString("method")))
                    .append(" ৳").append(String.format(Locale.ENGLISH, "%.2f", o.optDouble("amount")))
                    .append(" · ").append(o.optString("trx"))
                    .append("\n").append(fmt.format(new Date(o.optLong("time"))))
                    .append(" · ").append(o.optString("status"));
        }
        historyTv.setText(sb.toString());
    }

    // ------------------------------------------------------------ ছোট UI helper
    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private TextView text(String s, float size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        if (bold) {
            t.setTypeface(Typeface.DEFAULT_BOLD);
        }
        t.setPadding(0, dp(3), 0, dp(3));
        return t;
    }

    private TextView label(String s) {
        TextView t = text(s, 13, MUTED, true);
        t.setPadding(0, dp(13), 0, dp(4));
        return t;
    }

    private TextView card(LinearLayout root) {
        TextView t = text("", 13.5f, INK, false);
        t.setBackgroundColor(Color.WHITE);
        t.setPadding(dp(13), dp(11), dp(13), dp(11));
        t.setLineSpacing(0, 1.25f);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(10), 0, dp(2));
        t.setLayoutParams(lp);
        root.addView(t);
        return t;
    }

    private EditText field(String hint, int inputType) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setInputType(inputType);
        e.setTextSize(14.5f);
        e.setBackgroundColor(Color.WHITE);
        e.setPadding(dp(12), dp(11), dp(12), dp(11));
        return e;
    }

    private Button button(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(14.5f);
        b.setTextColor(Color.WHITE);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setBackgroundColor(GREEN);
        b.setAllCaps(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(48));
        lp.setMargins(0, dp(10), 0, 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_LONG).show();
    }
}
