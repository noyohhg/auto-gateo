package com.autopay.sms;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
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
 * AutoPay SMS — professional design, ৩টা tab:
 *   🏠 হোম    — আজকের হিসাব (ধরেছে / verify হয়েছে / হয়নি), অবস্থা, সাম্প্রতিক
 *   🧾 মেসেজ  — সব message-এর list + filter + manually message যোগ
 *   ⚙️ সেটআপ  — Server URL, Secret Key, বিকাশ/নগদ/রকেট নম্বর, permission
 * সব লেখা বাংলা, ছোট সাজানো রঙিন card, সবুজ theme (mini app-এর মতো)।
 */
public class MainActivity extends Activity {

    private static final int REQ_SMS = 10;
    private static final int GREEN = Color.rgb(10, 157, 77);
    private static final int GREEN_DARK = Color.rgb(6, 122, 60);
    private static final int GREEN_LIGHT = Color.rgb(220, 245, 231);
    private static final int INK = Color.rgb(18, 36, 26);
    private static final int MUTED = Color.rgb(95, 114, 104);
    private static final int BG = Color.rgb(238, 246, 241);
    private static final int BLUE = Color.rgb(37, 99, 235);
    private static final int ORANGE = Color.rgb(234, 122, 10);
    private static final int RED = Color.rgb(220, 38, 38);
    private static final int BKASH = Color.rgb(226, 19, 110);
    private static final int NAGAD = Color.rgb(238, 110, 0);
    private static final int ROCKET = Color.rgb(140, 52, 148);

    private LinearLayout homePage, msgPage, setupPage;
    private Button tabHome, tabMsg, tabSetup;
    private TextView statusPill, statTotal, statVerified, statUnverified, statTaka;
    private TextView statusTv, recentBox, msgListBox;
    private LinearLayout recentList, msgList;
    private EditText serverEt, secretEt, bkashEt, nagadEt, rocketEt;
    private EditText manualPasteEt, manualTrxEt, manualAmountEt;
    private Button chipBkash, chipNagad, chipRocket;
    private Button filterAll, filterVerified, filterUnverified, filterPending;
    private Switch enabledSw;
    private String manualMethod = "bkash";
    private String filter = "all";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);

        root.addView(buildHeader());
        root.addView(buildTabs());

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout pages = new LinearLayout(this);
        pages.setOrientation(LinearLayout.VERTICAL);
        pages.setPadding(dp(14), dp(12), dp(14), dp(26));
        homePage = buildHome();
        msgPage = buildMessages();
        setupPage = buildSetup();
        pages.addView(homePage);
        pages.addView(msgPage);
        pages.addView(setupPage);
        scroll.addView(pages);
        root.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);
        loadPrefs();
        showTab("home");
        enabledSw.setOnCheckedChangeListener((b, on) -> {
            Sender.prefs(this).edit().putBoolean("enabled", on).apply();
            refreshAll();
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshAll();
        if (Sender.isEnabled(this) && Sender.pendingCount(this) > 0) {
            new Thread(() -> {
                Sender.retryPending(getApplicationContext());
                runOnUiThread(this::refreshAll);
            }).start();
        }
    }

    // ============================================================ header + tabs
    private View buildHeader() {
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.VERTICAL);
        head.setPadding(dp(18), dp(20), dp(18), dp(16));
        GradientDrawable grad = new GradientDrawable(
                GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{GREEN_DARK, GREEN, Color.rgb(16, 185, 129)});
        head.setBackground(grad);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text("⚡ AutoPay SMS", 21, Color.WHITE, true);
        title.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        row.addView(title);
        statusPill = text("● বন্ধ", 12, Color.WHITE, true);
        statusPill.setPadding(dp(10), dp(4), dp(10), dp(4));
        statusPill.setBackground(rounded(Color.argb(70, 255, 255, 255), 20));
        row.addView(statusPill);
        head.addView(row);

        TextView sub = text("বিকাশ · নগদ · রকেট — টাকা আসার SMS থেকে অটো verify",
                12.5f, Color.rgb(209, 250, 229), false);
        sub.setPadding(0, dp(2), 0, dp(10));
        head.addView(sub);

        LinearLayout switchRow = new LinearLayout(this);
        switchRow.setOrientation(LinearLayout.HORIZONTAL);
        switchRow.setGravity(Gravity.CENTER_VERTICAL);
        switchRow.setPadding(dp(12), dp(8), dp(12), dp(8));
        switchRow.setBackground(rounded(Color.argb(55, 255, 255, 255), 14));
        TextView switchLabel = text("🟢 অটো পাঠানো চালু", 14.5f, Color.WHITE, true);
        switchLabel.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        switchRow.addView(switchLabel);
        enabledSw = new Switch(this);
        switchRow.addView(enabledSw);
        head.addView(switchRow);
        return head;
    }

    private View buildTabs() {
        LinearLayout tabs = new LinearLayout(this);
        tabs.setOrientation(LinearLayout.HORIZONTAL);
        tabs.setPadding(dp(14), dp(10), dp(14), dp(2));
        tabHome = tabButton("🏠 হোম", v -> showTab("home"));
        tabMsg = tabButton("🧾 মেসেজ", v -> showTab("msg"));
        tabSetup = tabButton("⚙️ সেটআপ", v -> showTab("setup"));
        tabs.addView(tabHome);
        tabs.addView(tabMsg);
        tabs.addView(tabSetup);
        return tabs;
    }

    private Button tabButton(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(13.5f);
        b.setAllCaps(false);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(40), 1f);
        lp.setMargins(dp(3), 0, dp(3), 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private void showTab(String tab) {
        homePage.setVisibility("home".equals(tab) ? View.VISIBLE : View.GONE);
        msgPage.setVisibility("msg".equals(tab) ? View.VISIBLE : View.GONE);
        setupPage.setVisibility("setup".equals(tab) ? View.VISIBLE : View.GONE);
        styleTab(tabHome, "home".equals(tab));
        styleTab(tabMsg, "msg".equals(tab));
        styleTab(tabSetup, "setup".equals(tab));
        refreshAll();
    }

    private void styleTab(Button b, boolean active) {
        b.setTextColor(active ? Color.WHITE : MUTED);
        b.setBackground(rounded(active ? GREEN : Color.WHITE, 20));
    }

    // ============================================================ হোম
    private LinearLayout buildHome() {
        LinearLayout page = page();

        page.addView(sectionTitle("📊 আজকের হিসাব"));
        LinearLayout stats = new LinearLayout(this);
        stats.setOrientation(LinearLayout.HORIZONTAL);
        statTotal = statCard(stats, "📩 ধরেছে", BLUE);
        statVerified = statCard(stats, "✅ Verify হয়েছে", GREEN);
        statUnverified = statCard(stats, "🟠 Verify হয়নি", ORANGE);
        page.addView(stats);

        LinearLayout takaCard = cardBox();
        statTaka = text("", 14, INK, true);
        takaCard.addView(statTaka);
        page.addView(takaCard);

        page.addView(sectionTitle("🔎 অবস্থা"));
        LinearLayout statusCard = cardBox();
        statusTv = text("", 13.5f, INK, false);
        statusTv.setLineSpacing(0, 1.3f);
        statusCard.addView(statusTv);
        page.addView(statusCard);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        Button pingBtn = smallButton("✅ সংযোগ পরীক্ষা", GREEN, v -> ping());
        Button retryBtn = smallButton("🔄 বাকি SMS পাঠান", BLUE, v -> retry());
        btnRow.addView(pingBtn);
        btnRow.addView(retryBtn);
        page.addView(btnRow);

        page.addView(sectionTitle("🧾 সাম্প্রতিক মেসেজ"));
        recentList = new LinearLayout(this);
        recentList.setOrientation(LinearLayout.VERTICAL);
        page.addView(recentList);
        recentBox = text("", 13, MUTED, false);
        page.addView(recentBox);
        return page;
    }

    private TextView statCard(LinearLayout parent, String label, int color) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(6), dp(12), dp(6), dp(12));
        box.setBackground(rounded(Color.WHITE, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        lp.setMargins(dp(3), dp(4), dp(3), dp(4));
        box.setLayoutParams(lp);
        TextView num = text("০", 24, color, true);
        num.setGravity(Gravity.CENTER);
        box.addView(num);
        TextView lab = text(label, 11.5f, MUTED, true);
        lab.setGravity(Gravity.CENTER);
        box.addView(lab);
        parent.addView(box);
        return num;
    }

    // ============================================================ মেসেজ
    private LinearLayout buildMessages() {
        LinearLayout page = page();

        page.addView(sectionTitle("➕ Manually মেসেজ যোগ করুন"));
        LinearLayout manual = cardBox();
        manual.addView(text("SMS আসেনি বা test করতে চাইলে নিজে মেসেজ বসিয়ে পাঠান। "
                + "পুরো SMS লেখাটা paste করলে TrxID আর টাকা নিজে বের করে নেবে।",
                12.5f, MUTED, false));
        manualPasteEt = field("এখানে পুরো SMS লেখাটা paste করুন…",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        manualPasteEt.setMinLines(2);
        manual.addView(manualPasteEt);
        manual.addView(smallButton("🔍 SMS থেকে TrxID বের করুন", BLUE,
                v -> parsePasted()));

        LinearLayout chips = new LinearLayout(this);
        chips.setOrientation(LinearLayout.HORIZONTAL);
        chips.setPadding(0, dp(10), 0, dp(2));
        chipBkash = chip("বিকাশ", BKASH, v -> setManualMethod("bkash"));
        chipNagad = chip("নগদ", NAGAD, v -> setManualMethod("nagad"));
        chipRocket = chip("রকেট", ROCKET, v -> setManualMethod("rocket"));
        chips.addView(chipBkash);
        chips.addView(chipNagad);
        chips.addView(chipRocket);
        manual.addView(chips);

        manual.addView(label("TrxID"));
        manualTrxEt = field("যেমন: ABC123XYZ9",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        manual.addView(manualTrxEt);
        manual.addView(label("টাকার পরিমাণ (৳)"));
        manualAmountEt = field("যেমন: 100",
                InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        manual.addView(manualAmountEt);
        manual.addView(bigButton("📤 যোগ করে সার্ভারে পাঠান", v -> sendManual()));
        page.addView(manual);

        page.addView(sectionTitle("🧾 সব মেসেজ"));
        LinearLayout filters = new LinearLayout(this);
        filters.setOrientation(LinearLayout.HORIZONTAL);
        filterAll = chip("সব", INK, v -> setFilter("all"));
        filterVerified = chip("✅ হয়েছে", GREEN, v -> setFilter("verified"));
        filterUnverified = chip("🟠 হয়নি", ORANGE, v -> setFilter("unverified"));
        filterPending = chip("⏳ বাকি", RED, v -> setFilter("pending"));
        filters.addView(filterAll);
        filters.addView(filterVerified);
        filters.addView(filterUnverified);
        filters.addView(filterPending);
        page.addView(filters);

        msgList = new LinearLayout(this);
        msgList.setOrientation(LinearLayout.VERTICAL);
        page.addView(msgList);
        msgListBox = text("", 13, MUTED, false);
        page.addView(msgListBox);
        return page;
    }

    private Button chip(String s, int color, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(12.5f);
        b.setAllCaps(false);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTag(color);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(36), 1f);
        lp.setMargins(dp(3), dp(4), dp(3), dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private void styleChip(Button b, boolean active) {
        int color = (Integer) b.getTag();
        b.setTextColor(active ? Color.WHITE : color);
        b.setBackground(rounded(active ? color : Color.WHITE, 18));
    }

    private void setManualMethod(String method) {
        manualMethod = method;
        styleChip(chipBkash, "bkash".equals(method));
        styleChip(chipNagad, "nagad".equals(method));
        styleChip(chipRocket, "rocket".equals(method));
    }

    private void setFilter(String f) {
        filter = f;
        styleChip(filterAll, "all".equals(f));
        styleChip(filterVerified, "verified".equals(f));
        styleChip(filterUnverified, "unverified".equals(f));
        styleChip(filterPending, "pending".equals(f));
        refreshMessages();
    }

    private void parsePasted() {
        String raw = manualPasteEt.getText().toString().trim();
        if (raw.isEmpty()) {
            toast("⚠️ আগে SMS লেখাটা paste করুন");
            return;
        }
        SmsParser.Result r = SmsParser.parse("", raw);
        if (r == null) {
            // method-এর নাম SMS-এ না থাকলে বেছে নেওয়া method ধরে আবার দেখি
            r = SmsParser.parse(manualMethod, raw);
        }
        if (r == null) {
            toast("⚠️ এই লেখা থেকে TrxID/টাকা পাওয়া যায়নি — নিজে বসিয়ে দিন");
            return;
        }
        setManualMethod(r.method);
        manualTrxEt.setText(r.trxId);
        manualAmountEt.setText(String.format(Locale.ENGLISH, "%.2f", r.amount));
        toast("✅ পাওয়া গেছে: " + SmsParser.methodBn(r.method)
                + " ৳" + bnNum(r.amount) + " · " + r.trxId);
    }

    private void sendManual() {
        String trx = manualTrxEt.getText().toString().trim().toUpperCase(Locale.ROOT);
        double amount;
        try {
            amount = Double.parseDouble(manualAmountEt.getText().toString().trim());
        } catch (Exception e) {
            amount = 0;
        }
        if (trx.length() < 6) {
            toast("⚠️ ঠিক TrxID বসান (কমপক্ষে ৬ অক্ষর)");
            return;
        }
        if (amount <= 0) {
            toast("⚠️ টাকার পরিমাণ বসান");
            return;
        }
        if (!Sender.isConfigured(this)) {
            toast("⚠️ আগে সেটআপে Server URL আর Secret Key বসিয়ে সেভ করুন");
            showTab("setup");
            return;
        }
        String raw = manualPasteEt.getText().toString().trim();
        SmsParser.Result r = new SmsParser.Result(manualMethod, trx, amount);
        toast("⏳ পাঠানো হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.addManual(getApplicationContext(), r, raw);
            runOnUiThread(() -> {
                toast(msg);
                manualTrxEt.setText("");
                manualAmountEt.setText("");
                manualPasteEt.setText("");
                refreshAll();
            });
        }).start();
    }

    // ============================================================ সেটআপ
    private LinearLayout buildSetup() {
        LinearLayout page = page();

        page.addView(sectionTitle("🌐 সার্ভার সংযোগ"));
        LinearLayout conn = cardBox();
        conn.addView(label("Server URL (মিনি অ্যাপের API পেজ থেকে কপি করুন)"));
        serverEt = field("https://আপনার-server.up.railway.app",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        conn.addView(serverEt);
        conn.addView(label("🔑 আপনার নিজের SMS Secret Key (মিনি অ্যাপের API পেজে আছে)"));
        secretEt = field("Secret Key বসান",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        conn.addView(secretEt);
        page.addView(conn);

        page.addView(sectionTitle("📱 আমার অটোপে নম্বর"));
        LinearLayout numbers = cardBox();
        numbers.addView(numberLabel("বিকাশ নম্বর", BKASH));
        bkashEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        numbers.addView(bkashEt);
        numbers.addView(numberLabel("নগদ নম্বর", NAGAD));
        nagadEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        numbers.addView(nagadEt);
        numbers.addView(numberLabel("রকেট নম্বর", ROCKET));
        rocketEt = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        numbers.addView(rocketEt);
        numbers.addView(text("যেই নম্বরে টাকা আসবে, সেই নম্বরের SMS এই ফোনেই আসতে হবে। "
                + "মিনি অ্যাপের সেটিংসেও একই নম্বর রাখুন।", 12, MUTED, false));
        page.addView(numbers);

        page.addView(bigButton("💾 সেভ করুন", v -> save()));
        page.addView(smallButton("📩 SMS permission দিন", GREEN,
                v -> askSmsPermission()));
        page.addView(smallButton("🔋 ব্যাটারি সাশ্রয় বন্ধ করুন", BLUE,
                v -> askBattery()));
        page.addView(smallButton("✅ সংযোগ পরীক্ষা করুন", GREEN_DARK, v -> ping()));

        page.addView(sectionTitle("📋 Setup ধাপ"));
        LinearLayout guide = cardBox();
        TextView g = text("১. Telegram বটের মিনি অ্যাপ → API পেজ থেকে Server URL আর "
                + "আপনার SMS Secret Key কপি করে উপরে বসান।\n"
                + "২. নিজের বিকাশ/নগদ/রকেট নম্বর বসান, “সেভ করুন” চাপ দিন।\n"
                + "৩. উপরের চালু switch ON করুন।\n"
                + "৪. “SMS permission দিন” → Allow করুন।\n"
                + "৫. “ব্যাটারি সাশ্রয় বন্ধ করুন” → Allow করুন, না হলে ফোন "
                + "App বন্ধ করে দিতে পারে।\n"
                + "৬. “সংযোগ পরীক্ষা” — ✅ আসলেই setup শেষ।\n"
                + "৭. এরপর এই ফোনে টাকা আসার SMS এলেই অটো verify হবে। "
                + "ফোনে ইন্টারনেট থাকতে হবে।\n"
                + "⚠️ Secret Key কাউকে দেবেন না। এই App শুধু বিকাশ/নগদ/রকেটের "
                + "টাকা-আসা SMS পড়ে, অন্য SMS পড়ে না।", 13, INK, false);
        g.setLineSpacing(0, 1.3f);
        guide.addView(g);
        page.addView(guide);
        return page;
    }

    private TextView numberLabel(String s, int color) {
        TextView t = text("● " + s, 13, color, true);
        t.setPadding(0, dp(10), 0, dp(4));
        return t;
    }

    // ============================================================ কাজ
    private void loadPrefs() {
        SharedPreferences p = Sender.prefs(this);
        serverEt.setText(p.getString("server", ""));
        secretEt.setText(p.getString("secret", ""));
        bkashEt.setText(p.getString("bkash", ""));
        nagadEt.setText(p.getString("nagad", ""));
        rocketEt.setText(p.getString("rocket", ""));
        enabledSw.setChecked(p.getBoolean("enabled", false));
        setManualMethod("bkash");
        setFilter("all");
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
        refreshAll();
    }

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
            refreshAll();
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
                refreshAll();
            });
        }).start();
    }

    private void retry() {
        new Thread(() -> {
            int sent = Sender.retryPending(getApplicationContext());
            runOnUiThread(() -> {
                toast(sent > 0 ? "✅ " + bnNum(sent) + "টা SMS সার্ভারে গেছে"
                        : "পাঠানোর মতো বাকি SMS নেই / পাঠানো যায়নি");
                refreshAll();
            });
        }).start();
    }

    // ============================================================ refresh
    private void refreshAll() {
        if (statusTv == null) {
            return;
        }
        boolean perm = hasSmsPermission();
        boolean conf = Sender.isConfigured(this);
        boolean on = Sender.isEnabled(this);
        int pending = Sender.pendingCount(this);
        boolean live = on && perm && conf;
        statusPill.setText(live ? "● চালু আছে" : "● বন্ধ");
        statusTv.setText((live ? "🟢 সব ঠিক আছে, অটো verify চলছে"
                        : "🔴 এখনো পুরো চালু হয়নি")
                + "\n• অটো পাঠানো: " + (on ? "ON ✅" : "OFF — উপরের switch চালু করুন")
                + "\n• SMS permission: " + (perm ? "✅ দেওয়া আছে" : "❌ দেওয়া হয়নি")
                + "\n• Server + Secret Key: " + (conf ? "✅ বসানো আছে" : "❌ বসানো হয়নি")
                + (pending > 0 ? "\n• পাঠানো বাকি: " + bnNum(pending) + "টা SMS" : ""));

        double[] s = Sender.todayStats(this);
        statTotal.setText(bnNum((int) s[0]));
        statVerified.setText(bnNum((int) s[1]));
        statUnverified.setText(bnNum((int) s[2] + (int) s[3]));
        statTaka.setText("💰 আজকে মোট ধরা টাকা: ৳" + bnNum(s[4])
                + (s[3] > 0 ? "   ·   ⏳ পাঠানো বাকি: " + bnNum((int) s[3]) + "টা" : ""));

        refreshRecent();
        refreshMessages();
    }

    private void refreshRecent() {
        recentList.removeAllViews();
        JSONArray h = Sender.history(this);
        int shown = 0;
        for (int i = 0; i < h.length() && shown < 5; i++) {
            JSONObject o = h.optJSONObject(i);
            if (o == null) {
                continue;
            }
            recentList.addView(messageCard(o));
            shown++;
        }
        recentBox.setText(shown == 0
                ? "এখনো কোনো মেসেজ ধরা হয়নি। টাকা আসার SMS এলে এখানে দেখাবে।"
                : "");
    }

    private void refreshMessages() {
        if (msgList == null) {
            return;
        }
        msgList.removeAllViews();
        JSONArray h = Sender.history(this);
        int shown = 0;
        for (int i = 0; i < h.length(); i++) {
            JSONObject o = h.optJSONObject(i);
            if (o == null) {
                continue;
            }
            if (!"all".equals(filter) && !filter.equals(Sender.stateOf(o))) {
                continue;
            }
            msgList.addView(messageCard(o));
            shown++;
        }
        msgListBox.setText(shown == 0
                ? ("all".equals(filter)
                        ? "এখনো কোনো মেসেজ নেই। টাকা আসার SMS এলে, বা উপরে manually "
                                + "যোগ করলে এখানে দেখাবে।"
                        : "এই ধরনের মেসেজ এখনো নেই।")
                : "মোট " + bnNum(shown) + "টা মেসেজ দেখানো হচ্ছে");
    }

    private View messageCard(JSONObject o) {
        String method = o.optString("method");
        String state = Sender.stateOf(o);
        int mColor = "bkash".equals(method) ? BKASH
                : "nagad".equals(method) ? NAGAD : ROCKET;
        int sColor = "verified".equals(state) ? GREEN
                : "unverified".equals(state) ? ORANGE : RED;

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setPadding(dp(12), dp(10), dp(12), dp(10));
        card.setBackground(rounded(Color.WHITE, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(4), 0, dp(4));
        card.setLayoutParams(lp);

        TextView dot = text("●", 18, mColor, true);
        dot.setPadding(0, 0, dp(10), 0);
        card.addView(dot);

        LinearLayout mid = new LinearLayout(this);
        mid.setOrientation(LinearLayout.VERTICAL);
        mid.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        String when = new SimpleDateFormat("dd MMM, hh:mm a", Locale.ENGLISH)
                .format(new Date(o.optLong("time")));
        mid.addView(text(SmsParser.methodBn(method) + "  ·  ৳" + bnNum(o.optDouble("amount"))
                + (o.optBoolean("manual") ? "  ·  ✍️ Manual" : ""), 14, INK, true));
        mid.addView(text(o.optString("trx") + "  ·  " + when, 11.5f, MUTED, false));
        card.addView(mid);

        TextView badge = text(Sender.statusBn(state), 10.5f, sColor, true);
        badge.setGravity(Gravity.CENTER);
        badge.setPadding(dp(8), dp(4), dp(8), dp(4));
        badge.setBackground(rounded(Color.argb(28, Color.red(sColor),
                Color.green(sColor), Color.blue(sColor)), 12));
        card.addView(badge);
        return card;
    }

    // ============================================================ ছোট UI helper
    private LinearLayout page() {
        LinearLayout p = new LinearLayout(this);
        p.setOrientation(LinearLayout.VERTICAL);
        return p;
    }

    private LinearLayout cardBox() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(14), dp(12), dp(14), dp(14));
        box.setBackground(rounded(Color.WHITE, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(4), 0, dp(8));
        box.setLayoutParams(lp);
        return box;
    }

    private GradientDrawable rounded(int color, int radiusDp) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        return d;
    }

    private TextView sectionTitle(String s) {
        TextView t = text(s, 15, INK, true);
        t.setPadding(dp(2), dp(14), 0, dp(6));
        return t;
    }

    private TextView label(String s) {
        TextView t = text(s, 12.5f, MUTED, true);
        t.setPadding(0, dp(10), 0, dp(4));
        return t;
    }

    private TextView text(String s, float size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        if (bold) {
            t.setTypeface(Typeface.DEFAULT_BOLD);
        }
        t.setPadding(0, dp(2), 0, dp(2));
        return t;
    }

    private EditText field(String hint, int inputType) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setInputType(inputType);
        e.setTextSize(14f);
        e.setTextColor(INK);
        e.setHintTextColor(Color.rgb(150, 165, 156));
        e.setPadding(dp(12), dp(11), dp(12), dp(11));
        GradientDrawable bg = rounded(Color.rgb(247, 251, 248), 12);
        bg.setStroke(dp(1), Color.rgb(205, 225, 213));
        e.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(2), 0, dp(2));
        e.setLayoutParams(lp);
        return e;
    }

    private Button bigButton(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(15f);
        b.setTextColor(Color.WHITE);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        GradientDrawable grad = new GradientDrawable(
                GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{GREEN_DARK, GREEN});
        grad.setCornerRadius(dp(14));
        b.setBackground(grad);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(50));
        lp.setMargins(0, dp(12), 0, dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private Button smallButton(String s, int color, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(13f);
        b.setTextColor(color);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        GradientDrawable bg = rounded(Color.WHITE, 14);
        bg.setStroke(dp(1), color);
        b.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(44), 1f);
        lp.setMargins(dp(3), dp(6), dp(3), dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    /** সংখ্যা বাংলায়: 123 → ১২৩, টাকা হলে ১০০.৫০ */
    private String bnNum(double v) {
        String s = v == Math.floor(v)
                ? String.format(Locale.ENGLISH, "%,.0f", v)
                : String.format(Locale.ENGLISH, "%,.2f", v);
        StringBuilder out = new StringBuilder();
        for (char c : s.toCharArray()) {
            out.append(c >= '0' && c <= '9' ? (char) ('০' + c - '0') : c);
        }
        return out.toString();
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_LONG).show();
    }
}
