package com.autopay.sms;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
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

import org.json.JSONObject;

/**
 * আলাদা Binance App (হোম স্ক্রিনে "QuickPay Binance" icon):
 * UID / Pay ID / BEP20 / TRC20 / ERC20 ইত্যাদি সেটআপ, নিয়ম,
 * copy বাটন, Binance app খোলা। সেভ করলে QuickPay server-এ sync হয়,
 * কাস্টমার ডিপোজিট/পেমেন্ট পেজে Binance-এ USDT পাঠাতে পারে।
 */
public class BinanceActivity extends Activity {

    private static final int INK = Color.rgb(17, 24, 39);
    private static final int MUTED = Color.rgb(107, 114, 128);
    private static final int GOLD = Color.rgb(184, 134, 11);
    private static final int DARK = Color.rgb(30, 35, 41);
    private static final int BG = Color.rgb(238, 243, 255);

    private EditText[] ets;
    private final String[] labels = {"Binance UID", "Binance Pay ID",
            "BEP20 (BSC) address", "TRC20 (Tron) address",
            "ERC20 (Ethereum) address", "Polygon address",
            "Arbitrum address", "Solana address",
            "USDT rate (1 USDT = কত টাকা)"};

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private TextView text(String s, float size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setLineSpacing(0, 1.35f);
        return t;
    }

    private GradientDrawable rounded(int color, int radius) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radius));
        return g;
    }

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(16), dp(18), dp(16), dp(24));
        scroll.addView(page);

        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.VERTICAL);
        head.setGravity(Gravity.CENTER);
        head.setPadding(dp(16), dp(18), dp(16), dp(18));
        head.setBackground(rounded(DARK, 20));
        TextView logo = text("$ Binance", 24, Color.rgb(240, 185, 11), true);
        logo.setGravity(Gravity.CENTER);
        head.addView(logo);
        TextView sub = text("QuickPay Binance — আলাদা Binance App",
                13, Color.WHITE, false);
        sub.setGravity(Gravity.CENTER);
        head.addView(sub);
        page.addView(head);

        LinearLayout rules = card();
        rules.addView(text("Binance নিয়ম", 16, INK, true));
        rules.addView(text(
                "১) নিচে নিজের Binance UID, Pay ID আর BEP20/TRC20/ERC20 "
                + "wallet address বসিয়ে সেভ করুন — server-এ sync হয়ে "
                + "কাস্টমারের ডিপোজিট/পেমেন্ট পেজে Binance দেখাবে।\n"
                + "২) কাস্টমার Binance বেছে USDT পাঠাবে। হিসাব: টাকা ÷ USDT "
                + "rate = USDT। ডিপোজিট ফি চালু থাকলে ফিসহ পাঠাতে হবে "
                + "(যেমন ফি ১% হলে ১০০ টাকা ব্যালেন্স নিতে ১০১ টাকার USDT)।\n"
                + "৩) পাঠানোর পর কাস্টমার Order ID/TxID দেবে। Binance API "
                + "Key (read-only) মিনি অ্যাপ প্রোফাইলে বসানো থাকলে অটো "
                + "যাচাই হবে, না থাকলে এডমিন approve করলে ব্যালেন্সে "
                + "একবারই যোগ হবে। একই Order ID দিয়ে দুইবার যোগ হবে না।\n"
                + "৪) ভুল network-এ পাঠালে (BEP20-র বদলে ERC20) টাকা "
                + "হারাতে পারে — কাস্টমারকে ঠিক network বেছে নিতে বলুন।\n"
                + "৫) API Key-তে শুধু Enable Reading ON রাখুন, Withdrawals "
                + "আর Trading সবসময় OFF। Key/Secret কাউকে দেবেন না।",
                13, MUTED, false));
        page.addView(rules);

        LinearLayout setup = card();
        setup.addView(text("আমার Binance সেটআপ", 16, INK, true));
        ets = new EditText[Sender.BINANCE_KEYS.length];
        JSONObject savedFields = Sender.binanceFields(this);
        for (int i = 0; i < Sender.BINANCE_KEYS.length; i++) {
            TextView lb = text(labels[i], 13, INK, true);
            lb.setPadding(0, dp(12), 0, dp(4));
            setup.addView(lb);
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            ets[i] = new EditText(this);
            ets[i].setHint(labels[i]);
            ets[i].setTextSize(14);
            ets[i].setInputType(InputType.TYPE_CLASS_TEXT);
            ets[i].setText(savedFields.optString(Sender.BINANCE_KEYS[i], ""));
            ets[i].setLayoutParams(new LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
            row.addView(ets[i]);
            final int idx = i;
            Button copy = smallBtn("কপি", v -> {
                String val = ets[idx].getText().toString().trim();
                if (val.isEmpty()) { toast("আগে বসান"); return; }
                ClipboardManager cm = (ClipboardManager)
                        getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) {
                    cm.setPrimaryClip(ClipData.newPlainText(labels[idx], val));
                    toast("কপি হয়েছে");
                }
            });
            row.addView(copy);
            setup.addView(row);
        }
        Switch binSw = new Switch(this);
        binSw.setText("চালু — UID/address বসানো থাকলে কাস্টমার পেজে দেখাবে; OFF হলে লুকাবে");
        binSw.setTextSize(13);
        binSw.setChecked(!Sender.methodsOff(this).contains("binance"));
        binSw.setPadding(0, dp(14), 0, 0);
        binSw.setOnCheckedChangeListener((v, on) -> {
            Sender.setMethodOff(this, "binance", !on);
            toast(on ? "ON হয়েছে" : "OFF হয়েছে — কাস্টমার পেজে আর দেখাবে না");
            new Thread(() -> {
                String msg = Sender.syncNumbers(getApplicationContext());
                runOnUiThread(() -> toast(msg));
            }).start();
        });
        setup.addView(binSw);
        Button save = bigBtn("Binance সেভ করুন", v -> save());
        setup.addView(save);
        setup.addView(smallBtn("Binance App খুলুন", v -> openBinance()));
        setup.addView(smallBtn("QuickPay SMS App খুলুন", v ->
                startActivity(new Intent(this, MainActivity.class))));
        page.addView(setup);
        setContentView(scroll);
    }

    private LinearLayout card() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setPadding(dp(16), dp(14), dp(16), dp(16));
        c.setBackground(rounded(Color.WHITE, 20));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(12), 0, 0);
        c.setLayoutParams(lp);
        return c;
    }

    private Button bigBtn(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(15);
        b.setTextColor(Color.WHITE);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        b.setBackground(rounded(GOLD, 14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(50));
        lp.setMargins(0, dp(16), 0, 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private Button smallBtn(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(13);
        b.setTextColor(DARK);
        b.setAllCaps(false);
        b.setBackground(rounded(Color.rgb(254, 243, 199), 12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, dp(42));
        lp.setMargins(dp(8), dp(10), 0, 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private void save() {
        try {
            JSONObject f = new JSONObject();
            for (int i = 0; i < Sender.BINANCE_KEYS.length; i++) {
                f.put(Sender.BINANCE_KEYS[i],
                        ets[i].getText().toString().trim());
            }
            Sender.saveBinanceFields(this, f);
        } catch (Exception ignored) { }
        toast("Binance সেভ হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.syncNumbers(getApplicationContext());
            runOnUiThread(() -> toast(msg));
        }).start();
    }

    private void openBinance() {
        Intent launch = getPackageManager()
                .getLaunchIntentForPackage("com.binance.dev");
        if (launch == null) {
            launch = new Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://www.binance.com"));
        }
        try { startActivity(launch); }
        catch (Exception e) { toast("Binance খোলা যায়নি"); }
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_LONG).show();
    }
}
