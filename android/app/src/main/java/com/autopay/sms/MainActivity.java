package com.autopay.sms;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.Outline;
import android.graphics.PorterDuff;
import android.graphics.drawable.GradientDrawable;
import android.view.ViewOutlineProvider;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.WindowManager;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.security.SecureRandom;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * QuickPay SMS — নীল-সোনালি design:
 *    হোম        — logo + সংযুক্ত badge, শুভেচ্ছা card, আজকের ডিপোজিট/
 *                    verify/miss টাকার হিসাব, "পেমেন্টের খবর"list + filter
 *    মেসেজ যোগ  — manually message যোগ, নিজের মনমতো TrxID তৈরি করে বসানো
 *    হিস্ট্রি     — সব মেসেজ, সফল/ফেল/অপেক্ষায় filter, মোট হিসাব
 *    প্রোফাইল   — Server URL, Secret Key, সব মাধ্যমের নম্বর, permission
 * বাটন নিচে না, সাইড মেনুতে (উপরে মেনু বাটন), সব লেখা বাংলা,
 * ছোট colorful বাটন, সাজানো সাদা card।
 */
public class MainActivity extends Activity {

    private static final int REQ_SMS = 10;
    private static final int BLUE = Color.rgb(21, 94, 239);
    private static final int BLUE_DARK = Color.rgb(7, 26, 77);
    private static final int BLUE_SOFT = Color.rgb(219, 232, 255);
    private static final int INK = Color.rgb(17, 24, 39);
    private static final int MUTED = Color.rgb(107, 114, 128);
    private static final int BG = Color.rgb(238, 243, 255);
    private static final int GREEN = Color.rgb(21, 94, 239);
    private static final int GREEN_BG = Color.rgb(219, 234, 255);
    private static final int ORANGE = Color.rgb(217, 119, 6);
    private static final int ORANGE_BG = Color.rgb(254, 243, 199);
    private static final int RED = Color.rgb(220, 38, 38);
    private static final int RED_BG = Color.rgb(254, 226, 226);
    private static final int CHIP_BG = Color.rgb(241, 245, 249);
    private static final int BKASH = Color.rgb(226, 19, 110);
    private static final int NAGAD = Color.rgb(238, 110, 0);
    private static final int ROCKET = Color.rgb(140, 52, 148);

    private LinearLayout homePage, addPage, histPage, profilePage;
    private FrameLayout drawerWrap;
    private LinearLayout drawerPanel;
    private View drawerScrim;
    private boolean drawerOpen = false;
    private final List<LinearLayout> navItems = new ArrayList<>();
    private final List<LinearLayout> bottomItems = new ArrayList<>();
    private final List<Button> filterBtns = new ArrayList<>();
    private Button connectPill;
    private TextView greetDate, greetTitle, sentPill, statusTv;
    private TextView statDeposit, statVerifyTaka, statMissTaka;
    private TextView histSummary, homeEmpty, histEmpty;
    private LinearLayout homeList, histList;
    private EditText serverEt, secretEt, feePercentEt;
    private Switch feeSw;
    private TextView feeExampleTv;
    private EditText[] binanceEts;
    private LinearLayout numbersBox, permCard, updateCard;
    private TextView updateTv;
    private TextView permStatusTv, notifStatusTv;
    private final String[] methods = Sender.ALL_METHODS;
    private final int[] methodColors = {BKASH, NAGAD, ROCKET,
            Color.rgb(0, 87, 168), Color.rgb(0, 122, 61),
            Color.rgb(109, 40, 217), Color.rgb(194, 65, 12),
            Color.rgb(15, 118, 110), Color.rgb(180, 83, 9),
            Color.rgb(184, 134, 11)};
    private final EditText[] addNumberEts = new EditText[9];
    private final java.util.Map<String, LinearLayout> chipMap =
            new java.util.HashMap<>();
    private EditText manualPasteEt, manualTrxEt, manualAmountEt;
    private LinearLayout chipBkash, chipNagad, chipRocket;
    private Switch enabledSw;
    private String manualMethod = "bkash";
    private String filter = "all";
    private String tab = "home";
    /** বাকি সময় দেখানো লেখাগুলো — প্রতি সেকেন্ডে update হয়। */
    private final List<TextView> countdownViews = new ArrayList<>();
    private final List<Long> countdownEnds = new ArrayList<>();
    private final android.os.Handler ticker =
            new android.os.Handler(android.os.Looper.getMainLooper());
    private int tickSeconds = 0;
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            // App খোলা থাকা অবস্থায় নতুন version বের হলেও সঙ্গে সঙ্গে
            // popup আসবে — প্রতি ৬০ সেকেন্ডে নীরবে check
            if (++tickSeconds % 60 == 0 && !isFinishing() && !isDestroyed()) {
                UpdateChecker.check(MainActivity.this, false);
            }
            boolean crossed = false;
            for (int i = 0; i < countdownViews.size(); i++) {
                long left = countdownEnds.get(i) - System.currentTimeMillis();
                if (left <= 0) {
                    crossed = true;
                } else {
                    countdownViews.get(i).setText(countdownText(left));
                }
            }
            if (crossed) {
                refreshLists();   // সময় শেষ — badge expired হয়ে যাবে
            }
            ticker.postDelayed(this, 1000);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // Screen share / record-এ কালো হবে না: secure window flag কখনোই নয়,
        // থাকলে সরিয়ে দিই — share-এ App ঠিকমতো দেখা যাবে।
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
        getWindow().setStatusBarColor(BLUE_DARK);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(BG);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setBackgroundColor(BG);
        root.addView(content, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));

        content.addView(buildHeader());

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout pages = new LinearLayout(this);
        pages.setOrientation(LinearLayout.VERTICAL);
        pages.setPadding(dp(16), dp(6), dp(16), dp(26));
        homePage = buildHome();
        addPage = buildAdd();
        histPage = buildHistory();
        profilePage = buildProfile();
        pages.addView(homePage);
        pages.addView(addPage);
        pages.addView(histPage);
        pages.addView(profilePage);
        // নিচের ফাঁকা জায়গায় সাজানো footer card
        pages.addView(footerCard());
        scroll.addView(pages);
        content.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        // v4.8: নিচে শুধু হোম + মেনু বাটন, বাকি সব সাইড মেনুতে
        content.addView(buildBottomNav());

        // সাইড মেনু (drawer), উপরের মেনু বাটনে খুলবে
        root.addView(buildSideMenu());
        setContentView(root);
        loadPrefs();
        showTab("home");
        enabledSw.setOnCheckedChangeListener((b, on) -> {
            Sender.prefs(this).edit().putBoolean("enabled", on).apply();
            if (on) {
                // Notification permission লাগবে না — না দিলে / OFF
                // থাকলেও ২৪ ঘণ্টা চালু থাকবে, SMS সঙ্গে সঙ্গে যাবে।
                InstantService.startIfEnabled(this);
                toast("Instant চালু — SMS এলেই সঙ্গে সঙ্গে verify হবে");
            } else {
                InstantService.stop(this);
            }
            refreshAll();
        });
    }

    /** SMS এলে/verify হলে হোম সঙ্গে সঙ্গে নিজে update হবে। */
    private final BroadcastReceiver updateReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context c, Intent i) {
            refreshAll();
        }
    };

    @Override
    protected void onResume() {
        super.onResume();
        IntentFilter f = new IntentFilter(Sender.ACTION_UPDATED);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(updateReceiver, f, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(updateReceiver, f);
        }
        InstantService.startIfEnabled(this);
        refreshAll();
        ticker.removeCallbacks(tick);
        ticker.postDelayed(tick, 1000);
        //  নতুন version থাকলে "আপডেট করুন"popup — App পুরোপুরি
        //  সামনে আসার পর একটু দেরি করে check, যাতে popup মিস না হয়
        new android.os.Handler(android.os.Looper.getMainLooper())
                .postDelayed(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        UpdateChecker.check(this, false);
                    }
                }, 300);
        // বাকি SMS + বাকি remove-এর খবর — দুটোই আবার পাঠানোর চেষ্টা
        Watchdog.schedule(this);
        new Thread(() -> {
            Sender.scanInbox(getApplicationContext());
            Sender.retryPending(getApplicationContext());
            Sender.recheckUnverified(getApplicationContext());
            runOnUiThread(this::refreshAll);
        }).start();
    }

    @Override
    protected void onPause() {
        super.onPause();
        ticker.removeCallbacks(tick);
        try {
            unregisterReceiver(updateReceiver);
        } catch (Exception ignored) {
        }
    }


    // ============================================================ header
    private View buildHeader() {
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        head.setPadding(dp(12), dp(16), dp(14), dp(20));
        GradientDrawable banner = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{Color.rgb(43, 140, 255), Color.rgb(7, 26, 77)});
        float r = dp(28);
        banner.setCornerRadii(new float[]{0, 0, 0, 0, r, r, r, r});
        head.setBackground(banner);

        // সাইড মেনু খোলার ছোট বাটন — বামে
        LinearLayout menuBtn = new LinearLayout(this);
        menuBtn.setGravity(Gravity.CENTER);
        GradientDrawable menuBg = rounded(Color.argb(46, 255, 255, 255), 12);
        menuBg.setStroke(dp(1), Color.rgb(255, 210, 62));
        menuBtn.setBackground(menuBg);
        LinearLayout.LayoutParams menuLp =
                new LinearLayout.LayoutParams(dp(66), dp(40));
        menuLp.setMargins(0, 0, dp(10), 0);
        menuBtn.setLayoutParams(menuLp);
        menuBtn.addView(iconView(R.drawable.ic_menu, Color.WHITE, 20));
        TextView menuTx = text("মেনু", 12, Color.WHITE, true);
        menuTx.setPadding(dp(5), 0, 0, 0);
        menuBtn.addView(menuTx);
        menuBtn.setOnClickListener(v -> setDrawer(true));
        head.addView(menuBtn);

        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setGravity(Gravity.CENTER);
        logoBox.setBackground(rounded(Color.WHITE, 14));
        logoBox.setLayoutParams(new LinearLayout.LayoutParams(dp(46), dp(46)));
        logoBox.addView(quickLogoView(46));
        head.addView(logoBox);

        LinearLayout names = new LinearLayout(this);
        names.setOrientation(LinearLayout.VERTICAL);
        names.setPadding(dp(10), 0, 0, 0);
        names.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        names.addView(text("QuickPay", 19, Color.WHITE, true));
        String model = Build.MODEL == null ? "" : Build.MODEL.toUpperCase(Locale.ROOT);
        names.addView(text("SMS App \u00b7 " + model, 12,
                Color.rgb(191, 219, 255), false));
        head.addView(names);

        connectPill = new Button(this);
        connectPill.setText("সংযুক্ত");
        connectPill.setTextSize(12f);
        connectPill.setTypeface(Typeface.DEFAULT_BOLD);
        connectPill.setAllCaps(false);
        connectPill.setPadding(dp(12), dp(6), dp(12), dp(6));
        connectPill.setOnClickListener(v -> ping());
        head.addView(connectPill);
        return head;
    }

    // ============================================================ সাইড মেনু
    /** SMM panel admin drawer style: অপশন (মেনু) বাটনে চাপ দিলেই
     *  বাম দিক থেকে গাঢ় নীল drawer স্লাইড হয়ে আসবে — উপরে নীল-সোনালি
     *  header, "কন্ট্রোল মেনু", group ভাগ করা card বাটন (রঙিন icon +
     *  নাম + ছোট বর্ণনা + পাশে \u203a), active বাটনে সোনালি border। */
    private View buildSideMenu() {
        drawerWrap = new FrameLayout(this);
        drawerWrap.setVisibility(View.GONE);

        drawerScrim = new View(this);
        drawerScrim.setBackgroundColor(Color.argb(165, 4, 18, 34));
        drawerScrim.setAlpha(0f);
        drawerScrim.setOnClickListener(v -> setDrawer(false));
        drawerWrap.addView(drawerScrim, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));

        drawerPanel = new LinearLayout(this);
        drawerPanel.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable panelBg = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Color.rgb(10, 26, 48), Color.rgb(8, 20, 38)});
        float pr = dp(24);
        panelBg.setCornerRadii(new float[]{0, 0, pr, pr, pr, pr, 0, 0});
        panelBg.setStroke(dp(1), Color.rgb(29, 53, 86));
        drawerPanel.setBackground(panelBg);
        drawerPanel.setElevation(dp(16));
        int panelW = Math.min(dp(304),
                (int) (getResources().getDisplayMetrics().widthPixels * 0.88f));
        FrameLayout.LayoutParams panelLp = new FrameLayout.LayoutParams(
                panelW, FrameLayout.LayoutParams.MATCH_PARENT);
        panelLp.gravity = Gravity.START;
        drawerWrap.addView(drawerPanel, panelLp);

        // drawer-এর উপরে নীল header: logo + নাম + version pill + বন্ধ বাটন
        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.HORIZONTAL);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        brand.setPadding(dp(14), dp(20), dp(14), dp(16));
        brand.setBackground(new GradientDrawable(
                GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{Color.rgb(11, 63, 168), Color.rgb(21, 94, 239),
                        Color.rgb(56, 182, 255)}));
        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setGravity(Gravity.CENTER);
        logoBox.setBackground(rounded(Color.WHITE, 13));
        logoBox.setLayoutParams(new LinearLayout.LayoutParams(dp(42), dp(42)));
        logoBox.addView(quickLogoView(42));
        brand.addView(logoBox);
        LinearLayout names = new LinearLayout(this);
        names.setOrientation(LinearLayout.VERTICAL);
        names.setGravity(Gravity.START);
        names.setPadding(dp(10), 0, 0, 0);
        names.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        names.addView(text("QuickPay", 17, Color.WHITE, true));
        TextView verPill = text("SMS App v"
                + UpdateChecker.currentVersionName(this), 10.5f,
                Color.rgb(255, 226, 122), true);
        verPill.setPadding(dp(10), dp(2), dp(10), dp(2));
        verPill.setBackground(rounded(Color.argb(64, 0, 0, 0), 99));
        LinearLayout.LayoutParams pillLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        pillLp.setMargins(0, dp(4), 0, 0);
        verPill.setLayoutParams(pillLp);
        names.addView(verPill);
        brand.addView(names);
        LinearLayout closeBtn = new LinearLayout(this);
        closeBtn.setGravity(Gravity.CENTER);
        GradientDrawable closeBg = rounded(Color.argb(41, 255, 255, 255), 12);
        closeBg.setStroke(dp(1), Color.argb(128, 255, 255, 255));
        closeBtn.setBackground(closeBg);
        closeBtn.setLayoutParams(new LinearLayout.LayoutParams(dp(34), dp(34)));
        closeBtn.addView(iconView(R.drawable.ic_close, Color.WHITE, 17));
        closeBtn.setOnClickListener(v -> setDrawer(false));
        brand.addView(closeBtn);
        drawerPanel.addView(brand);
        View goldLine = new View(this);
        goldLine.setBackgroundColor(Color.rgb(255, 184, 0));
        drawerPanel.addView(goldLine, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(3)));

        // বাটনগুলো scroll হবে, যাতে ছোট ফোনেও সব দেখা যায়
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(12), dp(4), dp(12), dp(16));
        scroll.addView(content);
        drawerPanel.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        TextView menuLabel = text("কন্ট্রোল মেনু", 11.5f,
                Color.rgb(157, 180, 207), true);
        menuLabel.setPadding(dp(5), dp(10), 0, dp(2));
        content.addView(menuLabel);
        content.addView(groupLabel("প্রধান মেনু"));

        content.addView(navItem("home", R.drawable.ic_home, "হোম",
                "আজকের হিসাব ও পেমেন্টের খবর", Color.rgb(21, 94, 239)));
        content.addView(navItem("add", R.drawable.ic_plus, "মেসেজ যোগ",
                "নিজে TrxID বসিয়ে যাচাই", Color.rgb(245, 166, 35)));
        content.addView(navItem("hist", R.drawable.ic_history, "হিস্ট্রি",
                "সব মেসেজের তালিকা", Color.rgb(140, 52, 148)));
        content.addView(navItem("profile", R.drawable.ic_user, "প্রোফাইল",
                "Server, Key ও নম্বর সেটআপ", Color.rgb(226, 19, 110)));

        content.addView(groupLabel("শর্টকাট"));
        content.addView(shortcutItem(R.drawable.ic_refresh, "সংযোগ পরীক্ষা",
                "Server-এর সঙ্গে যোগাযোগ দেখুন",
                Color.rgb(56, 182, 255), v -> {
                    setDrawer(false);
                    ping();
                }));
        content.addView(shortcutItem(R.drawable.ic_send, "বাকি পাঠান",
                "আটকে থাকা SMS আবার পাঠান",
                Color.rgb(238, 110, 0), v -> {
                    setDrawer(false);
                    retry();
                }));
        content.addView(shortcutItem(R.drawable.ic_star, "App আপডেট check",
                "নতুন version আছে কিনা দেখুন",
                Color.rgb(255, 184, 0), v -> {
                    setDrawer(false);
                    UpdateChecker.check(this, true);
                }));

        TextView foot = text("SMS এলেই অটো verify — ৩০ মিনিটের মধ্যে।",
                11, Color.rgb(147, 169, 196), false);
        foot.setPadding(dp(5), dp(12), dp(5), 0);
        content.addView(foot);
        return drawerWrap;
    }

    /** drawer-এর group শিরোনাম + পাশে হালকা দাগ (SMM admin-এর মতো)। */
    private LinearLayout groupLabel(String label) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(5), dp(14), dp(5), dp(8));
        row.addView(text(label, 11, Color.rgb(127, 156, 189), true));
        View line = new View(this);
        line.setBackgroundColor(Color.argb(46, 255, 255, 255));
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(
                0, dp(1), 1f);
        llp.setMargins(dp(9), 0, 0, 0);
        line.setLayoutParams(llp);
        row.addView(line);
        return row;
    }

    /** সাইড মেনু খোলা/বন্ধ — স্লাইড animationসহ। */
    private void setDrawer(boolean open) {
        if (drawerWrap == null) {
            return;
        }
        drawerOpen = open;
        if (open) {
            drawerWrap.setVisibility(View.VISIBLE);
            drawerPanel.setTranslationX(-drawerPanel.getWidth() - dp(8));
            drawerPanel.animate().translationX(0).setDuration(230).start();
            drawerScrim.animate().alpha(1f).setDuration(230).start();
        } else {
            drawerPanel.animate()
                    .translationX(-drawerPanel.getWidth() - dp(8))
                    .setDuration(200).start();
            drawerScrim.animate().alpha(0f).setDuration(200)
                    .withEndAction(() -> {
                        if (!drawerOpen) {
                            drawerWrap.setVisibility(View.GONE);
                        }
                    }).start();
        }
    }

    @Override
    public void onBackPressed() {
        if (drawerOpen) {
            setDrawer(false);
            return;
        }
        super.onBackPressed();
    }

    /** সাইড মেনুর card বাটন: রঙিন icon + নাম + বর্ণনা + পাশে \u203a। */
    private LinearLayout navItem(String key, int iconRes, String label,
                                 String desc, int color) {
        LinearLayout item = sideRow(iconRes, label, desc, color);
        item.setTag(key);
        item.setOnClickListener(v -> showTab(key));
        navItems.add(item);
        return item;
    }

    private LinearLayout shortcutItem(int iconRes, String label, String desc,
                                      int color,
                                      View.OnClickListener click) {
        LinearLayout item = sideRow(iconRes, label, desc, color);
        item.setOnClickListener(click);
        return item;
    }

    private GradientDrawable sideCardBg(boolean active) {
        GradientDrawable bg = rounded(
                active ? Color.rgb(35, 52, 84) : Color.rgb(17, 37, 63), 15);
        bg.setStroke(dp(active ? 2 : 1),
                active ? Color.rgb(255, 184, 0) : Color.rgb(29, 53, 86));
        return bg;
    }

    private LinearLayout sideRow(int iconRes, String label, String desc,
                                 int color) {
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.HORIZONTAL);
        item.setGravity(Gravity.CENTER_VERTICAL);
        item.setPadding(dp(10), dp(8), dp(10), dp(8));
        item.setBackground(sideCardBg(false));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, 0, 0, dp(7));
        item.setLayoutParams(lp);
        LinearLayout tile = new LinearLayout(this);
        tile.setGravity(Gravity.CENTER);
        GradientDrawable tbg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{lighten(color), color});
        tbg.setCornerRadius(dp(11));
        tile.setBackground(tbg);
        LinearLayout.LayoutParams tlp =
                new LinearLayout.LayoutParams(dp(34), dp(34));
        tlp.setMargins(0, 0, dp(10), 0);
        tile.setLayoutParams(tlp);
        tile.addView(iconView(iconRes, Color.WHITE, 17));
        item.addView(tile);
        LinearLayout tx = new LinearLayout(this);
        tx.setOrientation(LinearLayout.VERTICAL);
        tx.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        tx.addView(text(label, 13.5f, Color.WHITE, true));
        tx.addView(text(desc, 10.5f, Color.rgb(147, 169, 196), true));
        item.addView(tx);
        TextView chev = text("\u203a", 21, Color.rgb(102, 131, 166), true);
        chev.setPadding(dp(4), 0, 0, 0);
        item.addView(chev);
        return item;
    }



    /** v4.8 bottom button bar: নিচে শুধু হোম + মেনু বাটন।
     *  মেনু চাপলেই সাইড মেনু খুলবে, বাকি সব বাটন ওখানেই। */
    private LinearLayout buildBottomNav() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        bar.setPadding(dp(5), dp(7), dp(5), dp(7));
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{Color.rgb(5, 15, 51), Color.rgb(11, 63, 168),
                        Color.rgb(21, 94, 239)});
        bg.setCornerRadius(dp(24));
        bg.setStroke(dp(2), Color.rgb(255, 184, 0));
        bar.setBackground(bg);
        bar.setElevation(dp(10));
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                dp(250), LinearLayout.LayoutParams.WRAP_CONTENT);
        blp.gravity = Gravity.CENTER_HORIZONTAL;
        blp.setMargins(dp(9), dp(2), dp(9), dp(10));
        bar.setLayoutParams(blp);

        bar.addView(bottomItem("home", R.drawable.ic_home, "হোম",
                Color.rgb(21, 94, 239), v -> showTab("home")));
        bar.addView(bottomItem(null, R.drawable.ic_menu, "মেনু",
                Color.rgb(255, 184, 0), v -> setDrawer(true)));
        return bar;
    }

    private LinearLayout bottomItem(String key, int iconRes, String label,
                                    int color,
                                    View.OnClickListener click) {
        boolean center = "home".equals(key);
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.VERTICAL);
        item.setGravity(Gravity.CENTER);
        item.setPadding(dp(1), dp(3), dp(1), dp(3));
        item.setTag(key);
        item.setOnClickListener(click);
        item.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        LinearLayout tile = new LinearLayout(this);
        tile.setGravity(Gravity.CENTER);
        GradientDrawable tbg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{lighten(color), color});
        tbg.setCornerRadius(dp(99));
        if (center) {
            tbg.setStroke(dp(3), Color.rgb(255, 210, 62));
        }
        tile.setBackground(tbg);
        int tileSize = center ? 46 : 31;
        tile.setLayoutParams(new LinearLayout.LayoutParams(
                dp(tileSize), dp(tileSize)));
        tile.addView(iconView(iconRes, Color.WHITE, center ? 23 : 17));
        item.addView(tile);

        TextView lb = text(label, 9.5f, Color.rgb(219, 234, 255), true);
        lb.setGravity(Gravity.CENTER);
        lb.setPadding(0, dp(3), 0, 0);
        lb.setSingleLine(true);
        item.addView(lb);
        if (key != null) {
            bottomItems.add(item);
        }
        return item;
    }

    private GradientDrawable bottomItemBg(boolean active) {
        GradientDrawable bg = rounded(active
                ? Color.argb(46, 255, 255, 255) : Color.TRANSPARENT, 16);
        if (active) {
            bg.setStroke(dp(1), Color.rgb(255, 210, 62));
        }
        return bg;
    }

    /** v4.6 footer: নিচে সাজানো নীল-সোনালি card — logo, নাম, নিয়ম, সাহায্য।
     *  নিচে শুধু হোম + মেনু বাটন, বাকি সব বাটন সাইড মেনুতে। */
    private LinearLayout footerCard() {
        LinearLayout foot = new LinearLayout(this);
        foot.setOrientation(LinearLayout.VERTICAL);
        foot.setPadding(dp(15), dp(14), dp(15), dp(12));
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{Color.rgb(5, 15, 51), Color.rgb(11, 63, 168),
                        Color.rgb(21, 94, 239)});
        bg.setCornerRadius(dp(22));
        bg.setStroke(dp(2), Color.rgb(255, 184, 0));
        foot.setBackground(bg);
        foot.setElevation(dp(4));
        LinearLayout.LayoutParams flp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        flp.setMargins(0, dp(14), 0, dp(4));
        foot.setLayoutParams(flp);

        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setGravity(Gravity.CENTER);
        GradientDrawable logoBg = rounded(Color.WHITE, 12);
        logoBg.setStroke(dp(2), Color.rgb(255, 210, 62));
        logoBox.setBackground(logoBg);
        logoBox.setLayoutParams(new LinearLayout.LayoutParams(dp(42), dp(42)));
        logoBox.addView(quickLogoView(40));
        head.addView(logoBox);
        LinearLayout names = new LinearLayout(this);
        names.setOrientation(LinearLayout.VERTICAL);
        names.setPadding(dp(10), 0, dp(8), 0);
        names.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        names.addView(text("QuickPay SMS", 16, Color.WHITE, true));
        names.addView(text("বিকাশ \u00b7 নগদ \u00b7 রকেট — অটো যাচাই",
                11, Color.rgb(207, 224, 255), false));
        head.addView(names);
        TextView ver = text("v" + UpdateChecker.currentVersionName(this),
                10.5f, Color.rgb(92, 61, 0), true);
        ver.setPadding(dp(10), dp(4), dp(10), dp(4));
        GradientDrawable verBg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{Color.rgb(255, 226, 122), Color.rgb(255, 184, 0)});
        verBg.setCornerRadius(dp(99));
        ver.setBackground(verBg);
        head.addView(ver);
        foot.addView(head);

        LinearLayout grid = new LinearLayout(this);
        grid.setOrientation(LinearLayout.HORIZONTAL);
        grid.setPadding(0, dp(12), 0, 0);
        grid.addView(footItem(R.drawable.ic_shield, "নিরাপদ যাচাই",
                "Key কাউকে দেবেন না", Color.rgb(0, 168, 107)));
        grid.addView(footItem(R.drawable.ic_clock, "৩০ মিনিট নিয়ম",
                "এর মধ্যে verify করুন", Color.rgb(245, 166, 35)));
        grid.addView(footItem(R.drawable.ic_phone, "SMS চালু রাখুন",
                "permission Allow করুন", Color.rgb(56, 182, 255)));
        foot.addView(grid);

        LinearLayout help = new LinearLayout(this);
        help.setOrientation(LinearLayout.HORIZONTAL);
        help.setGravity(Gravity.CENTER_VERTICAL);
        help.setPadding(dp(10), dp(8), dp(10), dp(8));
        GradientDrawable helpBg = rounded(Color.argb(70, 0, 0, 0), 13);
        helpBg.setStroke(dp(1), Color.argb(160, 255, 210, 62));
        help.setBackground(helpBg);
        LinearLayout.LayoutParams hlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        hlp.setMargins(0, dp(11), 0, 0);
        help.setLayoutParams(hlp);
        help.addView(iconView(R.drawable.ic_star, Color.rgb(255, 210, 62), 18));
        TextView helpTx = text("নিচে শুধু হোম আর মেনু বাটন আছে, "
                + "বাকি সব বাটন মেনু চাপলে সাইড মেনুতে পাবেন।",
                11.5f, Color.rgb(234, 241, 255), false);
        helpTx.setPadding(dp(8), 0, 0, 0);
        helpTx.setLineSpacing(0, 1.35f);
        helpTx.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        help.addView(helpTx);
        foot.addView(help);

        TextView line = text("QuickPay \u00b7 অটো পেমেন্ট সার্ভিস",
                10.5f, Color.rgb(157, 180, 207), true);
        line.setGravity(Gravity.CENTER);
        line.setPadding(0, dp(11), 0, 0);
        foot.addView(line);
        return foot;
    }

    private LinearLayout footItem(int iconRes, String title, String sub,
                                  int color) {
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.VERTICAL);
        item.setGravity(Gravity.CENTER);
        item.setPadding(dp(6), dp(9), dp(6), dp(9));
        GradientDrawable bg = rounded(Color.argb(30, 255, 255, 255), 14);
        bg.setStroke(dp(1), Color.argb(60, 255, 255, 255));
        item.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        lp.setMargins(dp(3), 0, dp(3), 0);
        item.setLayoutParams(lp);
        LinearLayout tile = new LinearLayout(this);
        tile.setGravity(Gravity.CENTER);
        GradientDrawable tileBg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{lighten(color), color});
        tileBg.setCornerRadius(dp(10));
        tile.setBackground(tileBg);
        tile.setLayoutParams(new LinearLayout.LayoutParams(dp(30), dp(30)));
        tile.addView(iconView(iconRes, Color.WHITE, 17));
        item.addView(tile);
        TextView b = text(title, 11.5f, Color.WHITE, true);
        b.setGravity(Gravity.CENTER);
        b.setPadding(0, dp(5), 0, 0);
        item.addView(b);
        TextView s = text(sub, 10, Color.rgb(207, 224, 255), false);
        s.setGravity(Gravity.CENTER);
        s.setLineSpacing(0, 1.3f);
        item.addView(s);
        return item;
    }

    private int lighten(int color) {
        return Color.rgb(
                Math.min(255, Color.red(color) + 70),
                Math.min(255, Color.green(color) + 70),
                Math.min(255, Color.blue(color) + 70));
    }

    private void showTab(String key) {
        tab = key;
        if (drawerOpen) {
            setDrawer(false);
        }
        homePage.setVisibility("home".equals(key) ? View.VISIBLE : View.GONE);
        addPage.setVisibility("add".equals(key) ? View.VISIBLE : View.GONE);
        histPage.setVisibility("hist".equals(key) ? View.VISIBLE : View.GONE);
        profilePage.setVisibility("profile".equals(key) ? View.VISIBLE : View.GONE);
        for (LinearLayout item : navItems) {
            boolean active = key.equals(item.getTag());
            item.setBackground(sideCardBg(active));
            TextView chev = (TextView) item.getChildAt(2);
            chev.setTextColor(active
                    ? Color.rgb(255, 210, 62) : Color.rgb(102, 131, 166));
        }
        for (LinearLayout item : bottomItems) {
            boolean active = key.equals(item.getTag());
            item.setBackground(bottomItemBg(active));
            TextView lb = (TextView) item.getChildAt(1);
            lb.setTextColor(active ? Color.WHITE
                    : Color.rgb(219, 234, 255));
        }
        refreshAll();
    }

    // ============================================================ হোম
    private LinearLayout buildHome() {
        LinearLayout page = page();

        // Update banner — popup মিস হলেও Home-এই update বাটন থাকবে
        updateCard = cardBox(18);
        updateCard.setBackground(rounded(RED_BG, 18));
        updateTv = text("", 14, RED, true);
        updateCard.addView(updateTv);
        updateCard.addView(bigButton("এখনই আপডেট করুন",
                v -> UpdateChecker.check(this, true)));
        updateCard.setVisibility(View.GONE);
        page.addView(updateCard);

        // শুভেচ্ছা card (pic-এর মতো সাদা বড় card)
        LinearLayout greet = cardBox(22);
        greet.setPadding(dp(20), dp(18), dp(20), dp(18));
        greetDate = text("", 13, MUTED, false);
        greet.addView(greetDate);
        greetTitle = text("শুভ রাত্রি!", 26, INK, true);
        greet.addView(greetTitle);
        sentPill = text("মোট পাঠানো: ০টি", 13, BLUE, true);
        sentPill.setPadding(dp(14), dp(7), dp(14), dp(7));
        sentPill.setBackground(rounded(BLUE_SOFT, 18));
        LinearLayout pillRow = new LinearLayout(this);
        pillRow.setOrientation(LinearLayout.HORIZONTAL);
        pillRow.setPadding(0, dp(10), 0, dp(4));
        pillRow.addView(sentPill);
        greet.addView(pillRow);

        LinearLayout switchRow = new LinearLayout(this);
        switchRow.setOrientation(LinearLayout.HORIZONTAL);
        switchRow.setGravity(Gravity.CENTER_VERTICAL);
        switchRow.setPadding(0, dp(8), 0, 0);
        TextView swLabel = text("অটো পাঠানো চালু", 14, INK, true);
        swLabel.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        switchRow.addView(swLabel);
        enabledSw = new Switch(this);
        switchRow.addView(enabledSw);
        greet.addView(switchRow);
        page.addView(greet);
        page.addView(featureRow());
        page.addView(logoRow());

        // আজকের টাকার হিসাব
        LinearLayout stats = new LinearLayout(this);
        stats.setOrientation(LinearLayout.HORIZONTAL);
        statDeposit = statCard(stats, R.drawable.ic_wallet, "মোট ডিপোজিট", BLUE);
        statVerifyTaka = statCard(stats, R.drawable.ic_check, "Verify টাকা", GREEN);
        statMissTaka = statCard(stats, R.drawable.ic_alert, "Miss টাকা", ORANGE);
        page.addView(stats);

        LinearLayout statusCard = cardBox(18);
        statusTv = text("", 13, INK, false);
        statusTv.setLineSpacing(0, 1.3f);
        statusCard.addView(statusTv);
        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.addView(smallButton("সংযোগ পরীক্ষা", v -> ping()));
        btnRow.addView(smallButton("বাকি পাঠান", v -> retry()));
        statusCard.addView(btnRow);
        page.addView(statusCard);

        // SMS permission না থাকলে বড় সতর্ক card — এক tap-এ permission
        permCard = cardBox(18);
        permCard.setBackground(rounded(RED_BG, 18));
        TextView permWarn = text("SMS permission দেওয়া হয়নি — permission ছাড়া "
                + "টাকা আসার SMS ধরা যাবে না, অটো verify হবে না।", 13.5f, RED, true);
        permWarn.setLineSpacing(0, 1.3f);
        permCard.addView(permWarn);
        permCard.addView(bigButton("SMS permission দিন", v -> askSmsPermission()));
        permCard.addView(smallButton("ফোনের Settings থেকে দিন",
                v -> showPermissionSteps()));
        page.addView(permCard);

        page.addView(sectionTitle("পেমেন্টের খবর"));
        page.addView(filterRow());
        homeList = new LinearLayout(this);
        homeList.setOrientation(LinearLayout.VERTICAL);
        page.addView(homeList);
        homeEmpty = text("", 13, MUTED, false);
        page.addView(homeEmpty);
        return page;
    }

    private TextView statCard(LinearLayout parent, int iconRes, String label, int color) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(4), dp(12), dp(4), dp(12));
        box.setBackground(rounded(Color.WHITE, 18));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        lp.setMargins(dp(3), dp(4), dp(3), dp(8));
        box.setLayoutParams(lp);
        LinearLayout iconCircle = new LinearLayout(this);
        iconCircle.setGravity(Gravity.CENTER);
        iconCircle.setBackground(rounded(BLUE_SOFT, 20));
        iconCircle.setLayoutParams(new LinearLayout.LayoutParams(dp(38), dp(38)));
        iconCircle.addView(iconView(iconRes, color, 20));
        box.addView(iconCircle);
        TextView num = text("৳০", 16, color, true);
        num.setGravity(Gravity.CENTER);
        num.setSingleLine(true);
        box.addView(num);
        TextView lab = text(label, 10.5f, MUTED, true);
        lab.setGravity(Gravity.CENTER);
        box.addView(lab);
        parent.addView(box);
        return num;
    }

    /** pic-এর মতো filter pill: সব / সফল / অপেক্ষায় / ফেল */
    private LinearLayout filterRow() {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(2), 0, dp(8));
        row.addView(filterPill("সব", "all"));
        row.addView(filterPill("সফল", "verified"));
        row.addView(filterPill("অপেক্ষায়", "pending"));
        row.addView(filterPill("ফেল", "unverified"));
        return row;
    }

    private Button filterPill(String label, String value) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextSize(13f);
        b.setAllCaps(false);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTag(value);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(42), 1f);
        lp.setMargins(dp(3), 0, dp(3), 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(v -> setFilter(value));
        filterBtns.add(b);
        return b;
    }

    private void setFilter(String f) {
        filter = f;
        for (Button b : filterBtns) {
            boolean active = f.equals(b.getTag());
            b.setTextColor(active ? Color.WHITE : MUTED);
            b.setBackground(rounded(active ? BLUE : Color.WHITE, 21));
        }
        refreshLists();
    }

    // ============================================================ মেসেজ যোগ
    private LinearLayout buildAdd() {
        LinearLayout page = page();
        page.addView(sectionTitle("Manually মেসেজ যোগ করুন"));
        LinearLayout manual = cardBox(20);
        manual.addView(text("SMS আসেনি বা নিজে TrxID বানিয়ে জমা দিতে চাইলে এখানে যোগ করুন। "
                + "এই TrxID সার্ভারে জমা থাকবে — ওই ID দিয়ে পরে verify হবে।",
                12.5f, MUTED, false));

        // প্রতি লাইনে ২টা করে সব মাধ্যম
        LinearLayout chips = new LinearLayout(this);
        chips.setOrientation(LinearLayout.VERTICAL);
        chips.setPadding(0, dp(10), 0, dp(2));
        LinearLayout chipRow = null;
        for (int i = 0; i < methods.length; i++) {
            if (i % 2 == 0) {
                chipRow = new LinearLayout(this);
                chipRow.setOrientation(LinearLayout.HORIZONTAL);
                chips.addView(chipRow);
            }
            final String m = methods[i];
            LinearLayout c = chip(m, SmsParser.methodBn(m),
                    methodColors[i], v -> setManualMethod(m));
            chipMap.put(m, c);
            chipRow.addView(c);
        }
        manual.addView(chips);

        manual.addView(label("TrxID (নিজের মনমতো বসান বা তৈরি করুন)"));
        manualTrxEt = field("যেমন: ABC123XYZ9",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        manual.addView(manualTrxEt);
        manual.addView(smallButton("নিজে TrxID তৈরি করুন", v -> generateTrx()));

        manual.addView(label("টাকার পরিমাণ (৳)"));
        manualAmountEt = field("যেমন: 100",
                InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        manual.addView(manualAmountEt);

        manual.addView(label("অথবা পুরো SMS লেখাটা paste করুন"));
        manualPasteEt = field("এখানে পুরো SMS লেখাটা paste করুন…",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        manualPasteEt.setMinLines(2);
        manual.addView(manualPasteEt);
        manual.addView(smallButton("SMS থেকে TrxID বের করুন", v -> parsePasted()));

        manual.addView(bigButton("যোগ করে সার্ভারে পাঠান", v -> sendManual()));
        page.addView(manual);
        return page;
    }

    /** সব মাধ্যমের আসল logo pic-সহ বেছে নেওয়ার card। */
    private LinearLayout chip(String method, String s, int color,
                              View.OnClickListener click) {
        LinearLayout b = new LinearLayout(this);
        b.setOrientation(LinearLayout.VERTICAL);
        b.setGravity(Gravity.CENTER);
        b.setTag(color);
        b.setPadding(dp(6), dp(10), dp(6), dp(8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        lp.setMargins(dp(4), dp(4), dp(4), dp(4));
        b.setLayoutParams(lp);
        b.addView(methodLogoView(method, 52));
        TextView lb = text(s, 13, color, true);
        lb.setGravity(Gravity.CENTER);
        lb.setPadding(0, dp(6), 0, 0);
        b.addView(lb);
        b.setOnClickListener(click);
        return b;
    }

    private void styleChip(LinearLayout b, boolean active) {
        int color = (Integer) b.getTag();
        GradientDrawable bg = rounded(active
                ? Color.argb(28, Color.red(color), Color.green(color),
                        Color.blue(color))
                : Color.WHITE, 18);
        bg.setStroke(dp(active ? 2 : 1), active ? color
                : Color.rgb(211, 224, 250));
        b.setBackground(bg);
    }

    private void setManualMethod(String method) {
        manualMethod = method;
        for (java.util.Map.Entry<String, LinearLayout> e : chipMap.entrySet()) {
            styleChip(e.getValue(), e.getKey().equals(method));
        }
    }

    /** আসল logo থাকলে pic, না থাকলে রঙিন নামের badge। */
    private View methodLogoView(String method, int sizeDp) {
        if ("bkash".equals(method) || "nagad".equals(method)
                || "rocket".equals(method)) {
            return logoView(method, sizeDp);
        }
        int idx = java.util.Arrays.asList(methods).indexOf(method);
        TextView t = text(methodEn(method), 13, Color.WHITE, true);
        t.setGravity(Gravity.CENTER);
        t.setBackground(rounded(idx >= 0 ? methodColors[idx] : BLUE, 12));
        t.setLayoutParams(new LinearLayout.LayoutParams(
                dp(sizeDp + 28), dp(sizeDp)));
        return t;
    }

    /** নিজের মনমতো TrxID: ১০ অক্ষরের random ID, চাইলে বদলে নেওয়া যাবে। */
    private void generateTrx() {
        String chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
        SecureRandom rnd = new SecureRandom();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 10; i++) {
            sb.append(chars.charAt(rnd.nextInt(chars.length())));
        }
        manualTrxEt.setText(sb.toString());
        toast("TrxID তৈরি: " + sb + " — চাইলে নিজের মতো বদলে নিন");
    }

    private void parsePasted() {
        String raw = manualPasteEt.getText().toString().trim();
        if (raw.isEmpty()) {
            toast("আগে SMS লেখাটা paste করুন");
            return;
        }
        SmsParser.Result r = SmsParser.parse("", raw);
        if (r == null) {
            r = SmsParser.parse(manualMethod, raw);
        }
        if (r == null) {
            toast("এই লেখা থেকে TrxID/টাকা পাওয়া যায়নি — নিজে বসিয়ে দিন");
            return;
        }
        setManualMethod(r.method);
        manualTrxEt.setText(r.trxId);
        manualAmountEt.setText(String.format(Locale.ENGLISH, "%.2f", r.amount));
        toast("পাওয়া গেছে: " + SmsParser.methodBn(r.method)
                + "৳" + bnNum(r.amount) + " · " + r.trxId);
    }

    private void sendManual() {
        String trx = manualTrxEt.getText().toString().trim()
                .toUpperCase(Locale.ROOT).replaceAll("\\s+", "");
        double amount;
        try {
            amount = Double.parseDouble(manualAmountEt.getText().toString().trim());
        } catch (Exception e) {
            amount = 0;
        }
        if (trx.length() < 6) {
            toast("ঠিক TrxID বসান (কমপক্ষে ৬ অক্ষর) বা নিচের বাটনে তৈরি করুন");
            return;
        }
        if (amount <= 0) {
            toast("টাকার পরিমাণ বসান");
            return;
        }
        if (!Sender.isConfigured(this)) {
            toast("আগে প্রোফাইলে Server URL আর Secret Key বসিয়ে সেভ করুন");
            showTab("profile");
            return;
        }
        String raw = manualPasteEt.getText().toString().trim();
        SmsParser.Result r = new SmsParser.Result(manualMethod, trx, amount);
        toast("পাঠানো হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.addManual(getApplicationContext(), r, raw);
            runOnUiThread(() -> {
                toast(msg);
                manualTrxEt.setText("");
                manualAmountEt.setText("");
                manualPasteEt.setText("");
                refreshAll();
                showTab("home");
            });
        }).start();
    }

    // ============================================================ হিস্ট্রি
    private LinearLayout buildHistory() {
        LinearLayout page = page();
        page.addView(sectionTitle("হিস্ট্রি — সব মেসেজ"));
        LinearLayout sum = cardBox(20);
        histSummary = text("", 13.5f, INK, false);
        histSummary.setLineSpacing(0, 1.35f);
        sum.addView(histSummary);
        page.addView(sum);
        page.addView(filterRow());
        histList = new LinearLayout(this);
        histList.setOrientation(LinearLayout.VERTICAL);
        page.addView(histList);
        histEmpty = text("", 13, MUTED, false);
        page.addView(histEmpty);
        return page;
    }

    // ============================================================ প্রোফাইল / সেটআপ
    private LinearLayout buildProfile() {
        LinearLayout page = page();

        LinearLayout prof = cardBox(20);
        LinearLayout prow = new LinearLayout(this);
        prow.setOrientation(LinearLayout.HORIZONTAL);
        prow.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setGravity(Gravity.CENTER);
        logoBox.setBackground(rounded(BLUE_SOFT, 16));
        logoBox.setLayoutParams(new LinearLayout.LayoutParams(dp(52), dp(52)));
        logoBox.addView(quickLogoView(52));
        prow.addView(logoBox);
        LinearLayout pnames = new LinearLayout(this);
        pnames.setOrientation(LinearLayout.VERTICAL);
        pnames.setPadding(dp(12), 0, 0, 0);
        pnames.addView(text("QuickPay", 17, INK, true));
        pnames.addView(text("SMS App v" + UpdateChecker.currentVersionName(this)
                + " \u00b7 " + Build.MODEL, 12, MUTED, false));
        prow.addView(pnames);
        prof.addView(prow);
        page.addView(prof);

        page.addView(sectionTitle("সার্ভার সংযোগ"));
        LinearLayout conn = cardBox(20);
        conn.addView(label("Server URL (মিনি অ্যাপের প্রোফাইল পেজ থেকে কপি করুন)"));
        serverEt = field("https://আপনার-server.up.railway.app",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        conn.addView(serverEt);
        conn.addView(label("আপনার নিজের SMS Secret Key (মিনি অ্যাপের প্রোফাইলে আছে)"));
        secretEt = field("Secret Key বসান",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        conn.addView(secretEt);
        page.addView(conn);

        page.addView(sectionTitle("আমার QuickPay নম্বর"));
        LinearLayout numbers = cardBox(20);
        numbers.addView(text("নম্বর শুধু এই App-এর ভিতরেই add/edit/delete হবে — "
                + "মিনি অ্যাপে বসাতে হবে না। সব মাধ্যমেরে একাধিক নম্বরও রাখা যাবে। "
                + "প্রতি method-এর প্রথম নম্বরটা কাস্টমার পেমেন্ট পেজে দেখবে। "
                + "যেটা OFF করবেন বা যেটার নম্বর বসাননি, সেটা আপনার "
                + "কাস্টমার পেজে দেখাবে না।",
                12.5f, MUTED, false));
        numbersBox = new LinearLayout(this);
        numbersBox.setOrientation(LinearLayout.VERTICAL);
        numbers.addView(numbersBox);
        page.addView(numbers);

        page.addView(sectionTitle("আমার ডিপোজিট ফি"));
        LinearLayout feeCard = cardBox(20);
        feeCard.addView(text("আপনার নিজের বট/সাইটের পেমেন্ট পেজে এই ফি "
                + "চলবে। ফি ON থাকলে কাস্টমার ফিসহ পাঠাবে — যেমন ১০০ "
                + "টাকা নিতে ১% ফিতে পাঠাতে হবে ১০১, ব্যালেন্সে যোগ হবে "
                + "১০০। ফি বন্ধ রাখলে ফ্রি — ১০০ পাঠালেই ১০০।",
                12.5f, MUTED, false));
        LinearLayout feeRow = new LinearLayout(this);
        feeRow.setOrientation(LinearLayout.HORIZONTAL);
        feeRow.setGravity(Gravity.CENTER_VERTICAL);
        TextView feeT = text("ডিপোজিট ফি চালু", 13, INK, true);
        feeT.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        feeRow.addView(feeT);
        feeSw = new Switch(this);
        feeSw.setText("চালু");
        feeSw.setTextSize(12.5f);
        feeSw.setChecked(Sender.feeOn(this));
        feeSw.setOnCheckedChangeListener((v, on) -> updateFeeExample());
        feeRow.addView(feeSw);
        feeCard.addView(feeRow);
        feeCard.addView(label("ফি কত % (যেমন 1 = ১০০ টাকায় ১ টাকা ফি)"));
        feePercentEt = field("যেমন 1",
                InputType.TYPE_CLASS_NUMBER
                        | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        feePercentEt.setText(Sender.feePercent(this));
        feeCard.addView(feePercentEt);
        feeExampleTv = text("", 12.5f, MUTED, false);
        feeCard.addView(feeExampleTv);
        updateFeeExample();
        feeCard.addView(bigButton("ফি সেভ করুন", v -> saveFee()));
        page.addView(feeCard);

        page.addView(sectionTitle("Binance ($) — আলাদা Binance App-ও আছে"));
        LinearLayout bin = cardBox(20);
        bin.addView(text("Binance নিয়ম: ১) নিচে নিজের Binance UID, Pay ID আর "
                + "BEP20/TRC20/ERC20 wallet address বসিয়ে সেভ করুন। "
                + "২) কাস্টমার ডিপোজিট/পেমেন্ট পেজে Binance বেছে USDT পাঠাবে "
                + "(1 USDT = সেট করা rate অনুযায়ী টাকা, ডিপোজিট ফি থাকলে "
                + "ফিসহ পাঠাতে হবে)। ৩) পাঠানোর পর কাস্টমার Order ID/TxID "
                + "দেবে — API Key থাকলে অটো যাচাই, না থাকলে এডমিন approve "
                + "করলে ব্যালেন্সে একবারই যোগ হবে। ৪) ভুল network-এ (যেমন "
                + "BEP20-র বদলে ERC20) পাঠালে টাকা হারাতে পারে — কাস্টমারকে "
                + "ঠিক network বেছে নিতে বলুন। ফোনের হোম স্ক্রিনে আলাদা "
                + "\"QuickPay Binance\" app icon-ও পাবেন — ওখান থেকেও এই "
                + "সেটআপ আর নিয়ম দেখা যাবে।",
                12.5f, MUTED, false));
        String[] binLabels = {"Binance UID", "Binance Pay ID",
                "BEP20 (BSC) address", "TRC20 (Tron) address",
                "ERC20 (Ethereum) address", "Polygon address",
                "Arbitrum address", "Solana address",
                "USDT rate (1 USDT = কত টাকা)"};
        binanceEts = new EditText[Sender.BINANCE_KEYS.length];
        JSONObject binSaved = Sender.binanceFields(this);
        for (int i = 0; i < Sender.BINANCE_KEYS.length; i++) {
            bin.addView(label(binLabels[i]));
            binanceEts[i] = field(binLabels[i], InputType.TYPE_CLASS_TEXT);
            binanceEts[i].setText(binSaved.optString(Sender.BINANCE_KEYS[i], ""));
            bin.addView(binanceEts[i]);
        }
        LinearLayout binSwRow = new LinearLayout(this);
        binSwRow.setOrientation(LinearLayout.HORIZONTAL);
        binSwRow.setGravity(Gravity.CENTER_VERTICAL);
        TextView binSwT = text("Binance কাস্টমার পেজে দেখাবে (UID/address বসানো থাকলে)",
                13, INK, true);
        binSwT.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        binSwRow.addView(binSwT);
        binSwRow.addView(methodSwitch("binance"));
        bin.addView(binSwRow);
        bin.addView(bigButton("Binance সেভ করুন", v -> saveBinance()));
        bin.addView(smallButton("আলাদা Binance App খুলুন", v ->
                startActivity(new Intent(this, BinanceActivity.class))));
        page.addView(bin);

        page.addView(sectionTitle("SMS permission"));
        LinearLayout perm = cardBox(20);
        permStatusTv = text("", 13.5f, INK, true);
        permStatusTv.setLineSpacing(0, 1.3f);
        perm.addView(permStatusTv);
        perm.addView(bigButton("SMS permission দিন", v -> askSmsPermission()));
        perm.addView(smallButton("Settings থেকে permission দিন",
                v -> showPermissionSteps()));
        perm.addView(text("Allow চাপার জায়গা না এলে / ধূসর হয়ে থাকলে: ফোনের "
                + "Settings > Apps > QuickPay SMS > উপরের ডানদিকের ⋮  "
                + "“Allow restricted settings” > তারপর Permissions > SMS > Allow করুন। "
                + "Xiaomi/Redmi ফোনে আরও: Settings > Apps > QuickPay SMS > Autostart ON করুন।",
                12.5f, MUTED, false));
        page.addView(perm);

        page.addView(sectionTitle("Notification নজরদারি (২৪ ঘণ্টা)"));
        LinearLayout notif = cardBox(20);
        notifStatusTv = text("", 13.5f, INK, true);
        notifStatusTv.setLineSpacing(0, 1.3f);
        notif.addView(notifStatusTv);
        notif.addView(text("Taniya AI-র মতো ফোনের notification ২৪ ঘণ্টা নজরে "
                + "থাকবে। সব মাধ্যমেরের টাকা-আসা notification এলেই "
                + "সঙ্গে সঙ্গে server-এ যাবে — SMS miss হলেও verify হবে। "
                + "একই টাকা SMS + notification দুই দিয়েই এলে একবারই "
                + "credit হবে, double হবে না। Data/internet না থাকলে "
                + "queue-তে থাকবে, internet এলেই নিজে যাবে। অন্য "
                + "notification-এর লেখা পড়া/পাঠানো হয় না।", 12.5f, MUTED, false));
        notif.addView(bigButton("Notification access চালু করুন",
                v -> openNotificationAccess()));
        notif.addView(text("বাটনে চাপ দিলে ফোনের Settings খুলবে > "
                + "QuickPay SMS খুঁজে Allow / ON করুন > ফিরে আসুন। "
                + "Allow ধূসর থাকলে: Settings > Apps > QuickPay SMS > "
                + "উপরের ডানদিকের ⋮ “Allow restricted settings” দিয়ে "
                + "আবার এই বাটনে আসুন।", 12.5f, MUTED, false));
        page.addView(notif);

        page.addView(bigButton("সেভ করুন", v -> save()));
        page.addView(sectionTitle("২৪ ঘণ্টা নজরদারি (SMS miss হবে না)"));
        LinearLayout guard = cardBox(20);
        guard.addView(text("ইন্টারনেট ২৪ ঘণ্টা ON রাখুন। App নিজে নজর রাখবে: "
                + "SMS এলেই সঙ্গে সঙ্গে পাঠাবে, কোনো কারণে miss হলে প্রতি "
                + "মিনিটে inbox খুঁজে পাঠাবে, server-এ না পৌঁছালে queue "
                + "থেকে বার বার চেষ্টা করবে, ফোন চালু হলেই নিজে চালু হবে। "
                + "শুধু নিচের ৩টা একবার করে দিন, না হলে ফোন App বন্ধ "
                + "করে দিতে পারে:", 13, INK, false));
        guard.addView(smallButton("১. ব্যাটারি সাশ্রয় বন্ধ করুন (Unrestricted)",
                v -> askBattery()));
        guard.addView(smallButton("২. Autostart ON করুন (Xiaomi/Redmi)",
                v -> openAutostart()));
        guard.addView(text("৩. Recent apps-এ QuickPay SMS lock করে রাখুন "
                + "(নিচে টেনে lock চিহ্ন)। উপরে “QuickPay instant চালু” "
                + "notification থাকলেও হবে, না থাকলেও হবে — "
                + "notification বন্ধ রাখলেও App ২৪ ঘণ্টা চালু থাকবে, "
                + "SMS এলেই সঙ্গে সঙ্গে server-এ যাবে।", 12.5f, MUTED, false));
        page.addView(guard);
        page.addView(smallButton("সংযোগ পরীক্ষা করুন", v -> ping()));
        page.addView(smallButton("App আপডেট check করুন",
                v -> UpdateChecker.check(this, true)));

        page.addView(sectionTitle("Setup ধাপ"));
        LinearLayout guide = cardBox(20);
        TextView g = text("১. Telegram বটের মিনি অ্যাপ প্রোফাইল পেজ থেকে Server URL আর "
                + "আপনার SMS Secret Key কপি করে উপরে বসান।\n"
                + "২. এই পেজে নিজের সব মাধ্যমের নম্বর যোগ করুন (একাধিকও পারবেন, "
                + "edit/delete বাটন দিয়ে বদলানো যাবে)। নম্বর মিনি অ্যাপে বসাতে হবে না।\n"
                + "৩. হোমের অটো পাঠানো switch ON করুন।\n"
                + "৪. “SMS permission দিন” > Allow করুন। Allow না এলে উপরের "
                + "restricted settings ধাপ অনুসরণ করুন।\n"
                + "৫. “ব্যাটারি সাশ্রয় বন্ধ করুন” > Allow করুন, না হলে ফোন "
                + "App বন্ধ করে দিতে পারে।\n"
                + "৬. “সংযোগ পরীক্ষা” সফল আসলেই setup শেষ, উপরে “সংযুক্ত” দেখাবে।\n"
                + "৭. এরপর এই ফোনে টাকা আসার SMS এলেই সঙ্গে সঙ্গে (১ সেকেন্ডে) "
                + "অটো verify হবে। ফোনে ইন্টারনেট থাকতে হবে।\n"
                + "Notification থাকলেও হবে, না থাকলেও হবে — বন্ধ "
                + "রাখলেও ২৪ ঘণ্টা নজরদারি চলবে। Xiaomi/Redmi হলে "
                + "Autostart ON + Battery “No restrictions” + Recent apps-এ "
                + "App-টা lock করে রাখুন, নাহলে ফোন background-এ বন্ধ করে "
                + "দিলে SMS ধরতে দেরি হবে।\n"
                + "Secret Key কাউকে দেবেন না। এই App শুধু সব মাধ্যমেরের "
                + "টাকা-আসা SMS পড়ে, অন্য SMS পড়ে না।", 13, INK, false);
        g.setLineSpacing(0, 1.3f);
        guide.addView(g);
        page.addView(guide);
        return page;
    }

    private View numberLabel(String method, String s, int color) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(12), 0, dp(6));
        row.addView(methodLogoView(method, 34));
        TextView t = text(s, 14, color, true);
        t.setPadding(dp(10), 0, 0, 0);
        t.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        row.addView(t);
        row.addView(methodSwitch(method));
        return row;
    }

    /** প্রতি মাধ্যম ON/OFF — OFF বা নম্বর/UID না বসালে কাস্টমার পেজে
     *  এই মাধ্যম দেখাবে না; সেটআপে সবসময় থাকবে। */
    private Switch methodSwitch(final String method) {
        Switch sw = new Switch(this);
        sw.setText("চালু");
        sw.setTextSize(12.5f);
        sw.setChecked(!Sender.methodsOff(this).contains(method));
        sw.setOnCheckedChangeListener((v, on) -> {
            Sender.setMethodOff(this, method, !on);
            saveQuiet();
            toast(on ? "ON হয়েছে — নম্বর/UID বসানো থাকলে কাস্টমার পেজে দেখাবে"
                    : "OFF হয়েছে — কাস্টমার পেজে আর দেখাবে না");
            new Thread(() -> {
                String msg = Sender.syncNumbers(getApplicationContext());
                runOnUiThread(() -> toast(msg));
            }).start();
        });
        return sw;
    }

    // ============================================================ নম্বর manager
    /** সব মাধ্যমের — প্রতিটার সব নম্বর, add/edit/deleteসহ। */
    private void refreshNumbers() {
        if (numbersBox == null) {
            return;
        }
        numbersBox.removeAllViews();
        JSONObject all = Sender.numbers(this);
        int[] colors = methodColors;
        for (int mi = 0; mi < Sender.METHODS.length; mi++) {
            final String method = methods[mi];
            numbersBox.addView(numberLabel(method,
                    SmsParser.methodBn(method) + " নম্বর", colors[mi]));
            JSONArray arr = all.optJSONArray(method);
            if (arr == null || arr.length() == 0) {
                numbersBox.addView(text("এখনো নম্বর যোগ করা হয়নি", 12.5f, MUTED, false));
            } else {
                for (int i = 0; i < arr.length(); i++) {
                    final int idx = i;
                    final String num = arr.optString(i);
                    LinearLayout row = new LinearLayout(this);
                    row.setOrientation(LinearLayout.HORIZONTAL);
                    row.setGravity(Gravity.CENTER_VERTICAL);
                    row.setPadding(dp(12), dp(6), dp(6), dp(6));
                    row.setBackground(rounded(CHIP_BG, 12));
                    LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT);
                    rlp.setMargins(0, dp(3), 0, dp(3));
                    row.setLayoutParams(rlp);
                    TextView nt = text(num + (idx == 0 ? "  (প্রথম)" : ""),
                            14.5f, INK, true);
                    nt.setLayoutParams(new LinearLayout.LayoutParams(0,
                            LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
                    row.addView(nt);
                    row.addView(iconButton(R.drawable.ic_edit, BLUE, v -> editNumber(method, idx, num)));
                    row.addView(iconButton(R.drawable.ic_trash, RED, v -> deleteNumber(method, idx, num)));
                    numbersBox.addView(row);
                }
            }
            LinearLayout addRow = new LinearLayout(this);
            addRow.setOrientation(LinearLayout.HORIZONTAL);
            addRow.setGravity(Gravity.CENTER_VERTICAL);
            EditText et = field("নতুন " + SmsParser.methodBn(method) + "নম্বর 01XXXXXXXXX",
                    InputType.TYPE_CLASS_PHONE);
            et.setLayoutParams(new LinearLayout.LayoutParams(0,
                    LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
            addNumberEts[mi] = et;
            addRow.addView(et);
            Button addBtn = new Button(this);
            addBtn.setText("যোগ করুন");
            addBtn.setTextSize(13f);
            addBtn.setTextColor(Color.WHITE);
            addBtn.setTypeface(Typeface.DEFAULT_BOLD);
            addBtn.setAllCaps(false);
            addBtn.setBackground(rounded(colors[mi], 12));
            LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, dp(46));
            blp.setMargins(dp(8), 0, 0, 0);
            addBtn.setLayoutParams(blp);
            addBtn.setOnClickListener(v -> addNumber(method, et));
            addRow.addView(addBtn);
            numbersBox.addView(addRow);
        }
    }

    private ImageButton iconButton(int iconRes, int tint,
                                   View.OnClickListener click) {
        ImageButton b = new ImageButton(this);
        b.setImageResource(iconRes);
        b.setColorFilter(tint, PorterDuff.Mode.SRC_IN);
        b.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        b.setPadding(dp(10), dp(8), dp(10), dp(8));
        b.setBackground(rounded(Color.WHITE, 10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(44), dp(40));
        lp.setMargins(dp(4), 0, 0, 0);
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    /** নম্বর পরিষ্কার করে: +8801... -> 01...; ভুল হলে ""। */
    private String cleanNumber(String raw) {
        String d = raw == null ? "" : raw.replaceAll("\\D", "");
        if (d.startsWith("880") && d.length() > 11) {
            d = d.substring(2);
        }
        return d.length() >= 11 && d.length() <= 12 && d.startsWith("01") ? d : "";
    }

    private void addNumber(String method, EditText et) {
        String num = cleanNumber(et.getText().toString());
        if (num.isEmpty()) {
            toast("ঠিক নম্বর বসান (01 দিয়ে শুরু, ১১ সংখ্যা)");
            return;
        }
        JSONObject all = Sender.numbers(this);
        JSONArray arr = all.optJSONArray(method);
        for (int i = 0; i < arr.length(); i++) {
            if (num.equals(arr.optString(i))) {
                toast("এই নম্বর আগেই যোগ করা আছে");
                return;
            }
        }
        arr.put(num);
        saveNumbersAndSync(all);
        et.setText("");
    }

    private void editNumber(String method, int idx, String oldNum) {
        EditText et = field("01XXXXXXXXX", InputType.TYPE_CLASS_PHONE);
        et.setText(oldNum);
        et.setSelection(oldNum.length());
        new AlertDialog.Builder(this)
                .setTitle(SmsParser.methodBn(method) + " নম্বর বদলান")
                .setView(et)
                .setPositiveButton("সেভ", (d, w) -> {
                    String num = cleanNumber(et.getText().toString());
                    if (num.isEmpty()) {
                        toast("ঠিক নম্বর বসান (01 দিয়ে শুরু, ১১ সংখ্যা)");
                        return;
                    }
                    JSONObject all = Sender.numbers(this);
                    JSONArray arr = all.optJSONArray(method);
                    JSONArray out = new JSONArray();
                    for (int i = 0; i < arr.length(); i++) {
                        out.put(i == idx ? num : arr.optString(i));
                    }
                    try {
                        all.put(method, out);
                    } catch (Exception ignored) {
                    }
                    saveNumbersAndSync(all);
                })
                .setNegativeButton("বাতিল", null)
                .show();
    }

    private void deleteNumber(String method, int idx, String num) {
        new AlertDialog.Builder(this)
                .setTitle("নম্বর delete করবেন?")
                .setMessage(SmsParser.methodBn(method) + "নম্বর " + num
                        + "মুছে যাবে। কাস্টমার আর এই নম্বর দেখবে না।")
                .setPositiveButton("Delete", (d, w) -> {
                    JSONObject all = Sender.numbers(this);
                    JSONArray arr = all.optJSONArray(method);
                    JSONArray out = new JSONArray();
                    for (int i = 0; i < arr.length(); i++) {
                        if (i != idx) {
                            out.put(arr.optString(i));
                        }
                    }
                    try {
                        all.put(method, out);
                    } catch (Exception ignored) {
                    }
                    saveNumbersAndSync(all);
                })
                .setNegativeButton("বাতিল", null)
                .show();
    }

    private void saveNumbersAndSync(JSONObject all) {
        // আগে ফোনে সেভ (server/secret পরে বসালেও নম্বর থাকবে), তারপর sync
        saveQuiet();
        Sender.saveNumbers(this, all);
        refreshNumbers();
        toast("নম্বর সেভ হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.syncNumbers(getApplicationContext());
            runOnUiThread(() -> {
                toast(msg);
                refreshAll();
            });
        }).start();
    }

    // ============================================================ কাজ
    private void loadPrefs() {
        SharedPreferences p = Sender.prefs(this);
        serverEt.setText(p.getString("server", ""));
        secretEt.setText(p.getString("secret", ""));
        enabledSw.setChecked(p.getBoolean("enabled", false));
        refreshNumbers();
        setManualMethod("bkash");
        setFilter("all");
    }

    private void save() {
        String server = serverEt.getText().toString().trim().replaceAll("/+$", "");
        String secret = secretEt.getText().toString().trim();
        if (!server.startsWith("https://")) {
            toast("Server URL https:// দিয়ে শুরু হতে হবে");
            return;
        }
        if (secret.isEmpty()) {
            toast("Secret Key বসান (মিনি অ্যাপের API পেজে আছে)");
            return;
        }
        Sender.prefs(this).edit()
                .putString("server", server)
                .putString("secret", secret)
                .putBoolean("enabled", enabledSw.isChecked())
                .apply();
        toast("সেভ হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.syncNumbers(getApplicationContext());
            runOnUiThread(() -> {
                toast(msg);
                refreshAll();
            });
        }).start();
    }

    private void updateFeeExample() {
        if (feeExampleTv == null || feeSw == null) return;
        double pct = 0;
        try {
            pct = Double.parseDouble(feePercentEt.getText().toString().trim());
        } catch (Exception ignored) { }
        feeExampleTv.setText(feeSw.isChecked()
                ? "উদাহরণ: ব্যালেন্সে ৳100 নিতে ফি " + pct
                        + "% সহ কাস্টমার পাঠাবে ৳" + (100 + pct)
                : "ফি বন্ধ (ফ্রি): কাস্টমার ৳100 পাঠালেই ব্যালেন্সে ৳100 যোগ হবে।");
    }

    private void saveFee() {
        saveQuiet();
        String pct = feePercentEt.getText().toString().trim();
        double v;
        try {
            v = Double.parseDouble(pct);
        } catch (Exception e) {
            toast("ফি % ঠিক করে বসান (যেমন 1)");
            return;
        }
        if (v < 0 || v > 100) {
            toast("ডিপোজিট ফি 0–100%-এর মধ্যে হতে হবে");
            return;
        }
        Sender.saveFee(this, feeSw.isChecked(), pct);
        updateFeeExample();
        toast("ফি সেভ হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.syncNumbers(getApplicationContext());
            runOnUiThread(() -> toast(msg));
        }).start();
    }

    private void saveBinance() {
        saveQuiet();
        try {
            JSONObject f = new JSONObject();
            for (int i = 0; i < Sender.BINANCE_KEYS.length; i++) {
                f.put(Sender.BINANCE_KEYS[i],
                        binanceEts[i].getText().toString().trim());
            }
            Sender.saveBinanceFields(this, f);
        } catch (Exception ignored) { }
        toast("Binance সেভ হচ্ছে…");
        new Thread(() -> {
            String msg = Sender.syncNumbers(getApplicationContext());
            runOnUiThread(() -> { toast(msg); refreshAll(); });
        }).start();
    }

    private void saveQuiet() {
        String server = serverEt.getText().toString().trim().replaceAll("/+$", "");
        String secret = secretEt.getText().toString().trim();
        if (server.startsWith("https://") && !secret.isEmpty()) {
            Sender.prefs(this).edit()
                    .putString("server", server)
                    .putString("secret", secret)
                    .apply();
        }
    }

    private boolean hasSmsPermission() {
        return checkSelfPermission(Manifest.permission.RECEIVE_SMS)
                        == PackageManager.PERMISSION_GRANTED
                && checkSelfPermission(Manifest.permission.READ_SMS)
                        == PackageManager.PERMISSION_GRANTED;
    }

    private boolean batteryUnrestricted() {
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        return pm != null
                && pm.isIgnoringBatteryOptimizations(getPackageName());
    }

    /** Xiaomi/Redmi Autostart page সরাসরি খোলার চেষ্টা, না হলে App settings। */
    private void openAutostart() {
        String[][] tries = {
            {"com.miui.securitycenter",
             "com.miui.permcenter.autostart.AutoStartManagementActivity"},
            {"com.coloros.safecenter",
             "com.coloros.safecenter.permission.startup.StartupAppListActivity"},
            {"com.vivo.permissionmanager",
             "com.vivo.permissionmanager.activity.BgStartUpManagerActivity"},
            {"com.huawei.systemmanager",
             "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"},
        };
        for (String[] t : tries) {
            try {
                Intent i = new Intent();
                i.setClassName(t[0], t[1]);
                startActivity(i);
                toast("QuickPay SMS খুঁজে Autostart ON করুন");
                return;
            } catch (Exception ignored) {
            }
        }
        toast("Settings > Apps > QuickPay SMS > Autostart ON করুন");
        openAppSettings();
    }

    private void askSmsPermission() {
        if (hasSmsPermission()) {
            toast("SMS permission আগেই দেওয়া আছে");
            refreshAll();
            return;
        }
        boolean askedBefore = Sender.prefs(this).getBoolean("perm_asked", false);
        boolean canAskAgain = !askedBefore
                || shouldShowRequestPermissionRationale(Manifest.permission.RECEIVE_SMS);
        if (Build.VERSION.SDK_INT >= 23 && canAskAgain) {
            Sender.prefs(this).edit().putBoolean("perm_asked", true).apply();
            requestPermissions(new String[]{
                    Manifest.permission.RECEIVE_SMS,
                    Manifest.permission.READ_SMS,
                    Manifest.permission.RECEIVE_MMS,
                    Manifest.permission.RECEIVE_WAP_PUSH,
                    Manifest.permission.READ_PHONE_STATE}, REQ_SMS);
            // Notification permission ইচ্ছা করে চাওয়া হয় না — ওটা
            // না দিলেও / OFF থাকলেও App ২৪ ঘণ্টা চলবে।
        } else {
            // আর dialog আসবে না (restricted settings / আগেই বন্ধ করা) —
            // ধাপ দেখিয়ে সরাসরি Settings-এ নিয়ে যাই
            showPermissionSteps();
        }
    }

    /** Android 13+ restricted settings-সহ permission দেওয়ার পুরো ধাপ। */
    private void showPermissionSteps() {
        if (hasSmsPermission()) {
            toast("SMS permission আগেই দেওয়া আছে");
            refreshAll();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("SMS permission দিন")
                .setMessage("ধাপগুলো করুন:\n\n"
                        + "১. নিচের “Settings খুলুন” চাপ দিন।\n"
                        + "২. Permissions > SMS > Allow করুন।\n\n"
                        + "SMS অপশন ধূসর/বন্ধ থাকলে (Android 13+ restricted settings):\n"
                        + "৩. Settings পেজের উপরের ডানদিকের ⋮ চাপ দিন।\n"
                        + "৪. “Allow restricted settings” চাপ দিয়ে ফোনের PIN/প্যাটার্ন দিন।\n"
                        + "৫. তারপর Permissions > SMS > Allow করুন।\n\n"
                        + "Xiaomi/Redmi হলে আরও: Autostart ON করুন, "
                        + "Battery saver-এ “No restrictions” দিন।\n\n"
                        + "হয়ে গেলে App-এ ফিরে আসুন — উপরে “সংযুক্ত” দেখাবে।")
                .setPositiveButton("Settings খুলুন", (d, w) -> openAppSettings())
                .setNegativeButton("পরে করবো", null)
                .show();
    }

    /** Notification access-এর Settings page সরাসরি খোলে। */
    private void openNotificationAccess() {
        if (NotifListener.isAccessEnabled(this)) {
            toast("Notification access আগেই চালু আছে — ২৪ ঘণ্টা নজরদারি চলছে");
            refreshAll();
            return;
        }
        try {
            startActivity(new Intent(
                    "android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"));
            toast("QuickPay SMS খুঁজে Allow / ON করুন");
        } catch (Exception e) {
            try {
                startActivity(new Intent(Settings.ACTION_SETTINGS));
            } catch (Exception ignored) {
            }
            toast("Settings > Notification access > QuickPay SMS Allow করুন");
        }
    }

    private void openAppSettings() {
        try {
            Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + getPackageName()));
            startActivity(i);
        } catch (Exception e) {
            toast("ফোনের Settings Apps QuickPay SMS খুলুন");
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == REQ_SMS) {
            if (hasSmsPermission()) {
                toast("SMS permission পাওয়া গেছে");
                refreshAll();
            } else {
                // dialog-এ Allow হয়নি — restricted settings ধাপ দেখাই
                showPermissionSteps();
                refreshAll();
            }
        }
    }

    private void askBattery() {
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (pm != null && pm.isIgnoringBatteryOptimizations(getPackageName())) {
            toast("ব্যাটারি সাশ্রয় আগেই বন্ধ আছে");
            return;
        }
        try {
            Intent i = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + getPackageName()));
            startActivity(i);
        } catch (Exception e) {
            toast("ফোনের Settings Battery এই App-কে Unrestricted করুন");
        }
    }

    private void ping() {
        saveQuiet();
        toast("পরীক্ষা হচ্ছে…");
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
                toast(sent > 0 ? bnNum(sent) + "টা SMS সার্ভারে গেছে"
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

        if (permCard != null) {
            permCard.setVisibility(perm ? View.GONE : View.VISIBLE);
        }
        if (updateCard != null) {
            int latest = Sender.prefs(this).getInt("update_latest_code", 0);
            boolean need = latest > UpdateChecker.currentVersionCode(this);
            updateCard.setVisibility(need ? View.VISIBLE : View.GONE);
            if (need) {
                updateTv.setText("নতুন update v"
                        + Sender.prefs(this).getString("update_latest_name", "")
                        + " এসেছে — আপডেট করুন");
            }
        }
        if (permStatusTv != null) {
            permStatusTv.setText(perm
                    ? "SMS permission দেওয়া আছে — টাকা আসার SMS ধরা যাবে"
                    : "SMS permission দেওয়া হয়নি — নিচের বাটনে চাপ দিয়ে Allow করুন");
            permStatusTv.setTextColor(perm ? GREEN : RED);
        }
        if (notifStatusTv != null) {
            boolean nAccess = NotifListener.isAccessEnabled(this);
            notifStatusTv.setText(nAccess
                    ? "Notification access চালু আছে — সব মাধ্যমেরের "
                            + "টাকা-আসা notification এলেই সঙ্গে সঙ্গে যাবে"
                    : "Notification access চালু হয়নি — নিচের বাটনে চাপ "
                            + "দিয়ে QuickPay SMS Allow করুন");
            notifStatusTv.setTextColor(nAccess ? GREEN : RED);
        }
        connectPill.setText(live ? "সংযুক্ত" : "সংযুক্ত নয়");
        connectPill.setTextColor(live ? BLUE_DARK : Color.WHITE);
        connectPill.setBackground(rounded(live ? Color.WHITE
                : Color.argb(70, 255, 255, 255), 22));

        Calendar now = Calendar.getInstance();
        greetDate.setText(bnDate(now.getTimeInMillis()));
        greetTitle.setText(greeting(now.get(Calendar.HOUR_OF_DAY)));

        double[] s = Sender.todayStats(this);
        sentPill.setText("আজকে পাঠানো: " + bnNum((int) s[0]) + "টি");
        statDeposit.setText("৳" + bnNum(s[4]));
        statVerifyTaka.setText("৳" + bnNum(s[5]));
        statMissTaka.setText("৳" + bnNum(s[6]));

        statusTv.setText((live ? "সব ঠিক আছে, অটো verify চলছে"
                        : "এখনো পুরো চালু হয়নি")
                + "\n• অটো পাঠানো: " + (on ? "ON" : "OFF — উপরের switch চালু করুন")
                + "\n• SMS permission: " + (perm ? "দেওয়া আছে" : "দেওয়া হয়নি")
                + "\n• Server + Secret Key: " + (conf ? "বসানো আছে" : "বসানো হয়নি")
                + "\n• আজকে ধরেছে " + bnNum((int) s[0]) + "টা · সফল "
                + bnNum((int) s[1]) + "টা · ফেল " + bnNum((int) s[2])
                + "টা · অপেক্ষায় " + bnNum((int) s[3]) + "টা"
                + "\n• ব্যাটারি: " + (batteryUnrestricted()
                        ? "Unrestricted — ফোন বন্ধ করবে না"
                        : "সাশ্রয় চালু — প্রোফাইলে গিয়ে বন্ধ করুন")
                + "\n• Inbox নজরদারি: " + (Sender.lastScanAt(this) > 0
                        ? "চলছে (missed SMS খুঁজে পাঠায়)" : "শুরু হচ্ছে…")
                + "\n• Notification নজরদারি: "
                + (NotifListener.isAccessEnabled(this)
                        ? "চালু (২৪ ঘণ্টা, টাকার notification এলেই যাবে)"
                        : "বন্ধ — প্রোফাইলে গিয়ে Notification access চালু করুন")
                + (pending > 0 ? "\n• পাঠানো বাকি: " + bnNum(pending) + "টা SMS" : ""));

        double[] a = Sender.allStats(this);
        histSummary.setText("মোট ডিপোজিট ধরা: ৳" + bnNum(a[4])
                + " (" + bnNum((int) a[0]) + "টা মেসেজ)"
                + "\n Verify হয়েছে: ৳" + bnNum(a[5])
                + " (" + bnNum((int) a[1]) + "টা)"
                + "\n Verify miss/ফেল: ৳" + bnNum(a[6])
                + " (" + bnNum((int) (a[2] + a[3])) + "টা)"
                + "\n অপেক্ষায় (পাঠানো বাকি): " + bnNum((int) a[3]) + "টা");

        refreshLists();
    }

    private String greeting(int hour) {
        if (hour < 5) return "শুভ রাত্রি!";
        if (hour < 12) return "শুভ সকাল!";
        if (hour < 16) return "শুভ দুপুর!";
        if (hour < 19) return "শুভ বিকেল!";
        if (hour < 21) return "শুভ সন্ধ্যা!";
        return "শুভ রাত্রি!";
    }

    private void refreshLists() {
        if (homeList == null) {
            return;
        }
        countdownViews.clear();
        countdownEnds.clear();
        JSONArray h = Sender.history(this);
        int homeShown = fillList(homeList, h, 20);
        homeEmpty.setText(homeShown == 0
                ? "এখনো কোনো মেসেজ ধরা হয়নি। টাকা আসার SMS এলে এখানে দেখাবে।"
                : "");
        int histShown = fillList(histList, h, Integer.MAX_VALUE);
        histEmpty.setText(histShown == 0
                ? "এই ধরনের মেসেজ এখনো নেই।"
                : "মোট " + bnNum(histShown) + "টা মেসেজ দেখানো হচ্ছে");
    }

    /** তারিখ অনুযায়ী ভাগ করে message card বসায় (pic-এর মতো)। */
    private int fillList(LinearLayout list, JSONArray h, int max) {
        list.removeAllViews();
        int shown = 0;
        String lastDay = "";
        for (int i = 0; i < h.length() && shown < max; i++) {
            JSONObject o = h.optJSONObject(i);
            if (o == null) {
                continue;
            }
            String st = Sender.stateOf(o);
            if ("removed".equals(st)) {
                continue;   // remove করা মেসেজ list-এ থাকবেই না
            }
            // ফেল filter-এ expired-ও দেখাবে
            boolean match = "all".equals(filter) || filter.equals(st)
                    || ("unverified".equals(filter) && "expired".equals(st));
            if (!match) {
                continue;
            }
            String day = bnDate(o.optLong("time"));
            if (!day.equals(lastDay)) {
                lastDay = day;
                TextView dh = text(day, 12.5f, MUTED, true);
                dh.setPadding(dp(2), dp(12), 0, dp(8));
                list.addView(dh);
            }
            list.addView(messageCard(o));
            shown++;
        }
        return shown;
    }

    /** pic-এর মতো card: নগদ/বিকাশ + chip, সময়, SMS লেখা, Stored badge। */
    private View messageCard(JSONObject o) {
        String method = o.optString("method");
        String state = Sender.stateOf(o);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(16), dp(14), dp(16), dp(14));
        card.setBackground(rounded(Color.WHITE, 20));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, 0, 0, dp(12));
        card.setLayoutParams(lp);

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.addView(logoView(method, 46));
        TextView methodTv = text(SmsParser.methodBn(method), 16, INK, true);
        methodTv.setPadding(dp(11), 0, 0, 0);
        top.addView(methodTv);
        TextView chip = text(methodEn(method), 11, MUTED, false);
        chip.setPadding(dp(8), dp(3), dp(8), dp(3));
        chip.setBackground(rounded(CHIP_BG, 8));
        LinearLayout.LayoutParams chipLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        chipLp.setMargins(dp(8), 0, 0, 0);
        chip.setLayoutParams(chipLp);
        top.addView(chip);
        TextView time = text(bnTime(o.optLong("time")), 12.5f, MUTED, false);
        time.setGravity(Gravity.END);
        time.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        top.addView(time);
        card.addView(top);

        String raw = o.optString("raw", "").trim();
        String body = raw.isEmpty()
                ? "টাকা এসেছে ৳" + bnNum(o.optDouble("amount"))
                        + " · TrxID: " + o.optString("trx")
                : raw;
        TextView bodyTv = text(body, 13.5f, MUTED, false);
        bodyTv.setLineSpacing(0, 1.25f);
        bodyTv.setPadding(0, dp(6), 0, dp(2));
        card.addView(bodyTv);
        card.addView(text("৳" + bnNum(o.optDouble("amount"))
                + "  ·  TrxID: " + o.optString("trx"), 13, INK, true));

        LinearLayout badges = new LinearLayout(this);
        badges.setOrientation(LinearLayout.HORIZONTAL);
        badges.setPadding(0, dp(8), 0, 0);
        String badgeText;
        int badgeColor, badgeBg;
        if ("verified".equals(state)) {
            badgeText = "Stored \u00b7 সফল";
            badgeColor = GREEN;
            badgeBg = GREEN_BG;
        } else if ("removed".equals(state)) {
            badgeText = "Remove করা হয়েছে · আর verify হবে না";
            badgeColor = RED;
            badgeBg = RED_BG;
        } else if ("expired".equals(state)) {
            badgeText = "সময় শেষ · ৩০ মিনিট পার, আর verify হবে না";
            badgeColor = RED;
            badgeBg = RED_BG;
        } else if ("unverified".equals(state)) {
            badgeText = "ফেল · মেলেনি";
            badgeColor = RED;
            badgeBg = RED_BG;
        } else {
            badgeText = "অপেক্ষায়";
            badgeColor = ORANGE;
            badgeBg = ORANGE_BG;
        }
        TextView badge = text(badgeText, 12, badgeColor, true);
        badge.setPadding(dp(12), dp(5), dp(12), dp(5));
        badge.setBackground(rounded(badgeBg, 14));
        badges.addView(badge);
        if (o.optBoolean("manual")) {
            TextView man = text("Manual", 12, MUTED, true);
            man.setPadding(dp(12), dp(5), dp(12), dp(5));
            man.setBackground(rounded(CHIP_BG, 14));
            LinearLayout.LayoutParams manLp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT);
            manLp.setMargins(dp(8), 0, 0, 0);
            man.setLayoutParams(manLp);
            badges.addView(man);
        }
        card.addView(badges);

        // বাকি সময় (৩০ মিনিট expiry) — verify না হওয়া মেসেজে countdown
        if (!"verified".equals(state) && !"removed".equals(state)
                && !"expired".equals(state)) {
            long left = Sender.remainingMs(o);
            if (left > 0) {
                TextView cd = text(countdownText(left), 12.5f, ORANGE, true);
                cd.setPadding(0, dp(7), 0, 0);
                card.addView(cd);
                countdownViews.add(cd);
                countdownEnds.add(o.optLong("time") + Sender.EXPIRY_MS);
            }
        }

        // নিচে Remove বাটন — চাপ দিলে এই মেসেজ আর verify হবে না
        if (!"removed".equals(state)) {
            LinearLayout bottom = new LinearLayout(this);
            bottom.setOrientation(LinearLayout.HORIZONTAL);
            bottom.setGravity(Gravity.CENTER_VERTICAL);
            bottom.setPadding(0, dp(10), 0, 0);
            bottom.addView(iconView(R.drawable.ic_trash, RED, 18));
            Button removeBtn = new Button(this);
            removeBtn.setText("Remove");
            removeBtn.setTextSize(13f);
            removeBtn.setTextColor(RED);
            removeBtn.setTypeface(Typeface.DEFAULT_BOLD);
            removeBtn.setAllCaps(false);
            GradientDrawable rbg = rounded(RED_BG, 18);
            rbg.setStroke(dp(1), RED);
            removeBtn.setBackground(rbg);
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, dp(38));
            rlp.setMargins(dp(8), 0, 0, 0);
            removeBtn.setLayoutParams(rlp);
            final JSONObject item = o;
            final boolean wasVerified = "verified".equals(state);
            removeBtn.setOnClickListener(v -> confirmRemove(item, wasVerified));
            bottom.addView(removeBtn);
            TextView note = text(wasVerified
                    ? "আগেই verify হয়েছে — remove করলে list থেকে মুছে যাবে, টাকা ফেরত যাবে না"
                    : "Remove করলে মেসেজ list থেকে মুছে যাবে, আর verify হবে না",
                    11.5f, MUTED, false);
            note.setPadding(dp(9), 0, 0, 0);
            note.setLayoutParams(new LinearLayout.LayoutParams(0,
                    LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
            bottom.addView(note);
            card.addView(bottom);
        }
        return card;
    }

    /** Remove চাপলে আগে জিজ্ঞেস করে, তারপর ফোন + server দুই জায়গাতেই remove। */
    private void confirmRemove(JSONObject item, boolean wasVerified) {
        new AlertDialog.Builder(this)
                .setTitle("মেসেজ remove করবেন?")
                .setMessage("TrxID: " + item.optString("trx")
                        + "\nRemove করলে মেসেজ list থেকে পুরো মুছে যাবে, আর verify হবে না।"
                        + (wasVerified
                           ? "\nএটা আগেই verify হয়েছে, টাকা ফেরত যাবে না।"
                           : ""))
                .setPositiveButton("Remove", (d, w) -> {
                    toast("Remove হচ্ছে…");
                    new Thread(() -> {
                        String msg = Sender.removeMessage(
                                getApplicationContext(), item);
                        runOnUiThread(() -> {
                            toast(msg);
                            refreshAll();
                        });
                    }).start();
                })
                .setNegativeButton("না", null)
                .show();
    }

    private String methodEn(String method) {
        if ("bkash".equals(method)) return "bKash";
        if ("nagad".equals(method)) return "NAGAD";
        if ("rocket".equals(method)) return "ROCKET";
        if ("upay".equals(method)) return "upay";
        if ("cellfin".equals(method)) return "CellFin";
        if ("tap".equals(method)) return "TAP";
        if ("surecash".equals(method)) return "SureCash";
        if ("mcash".equals(method)) return "mCash";
        if ("okwallet".equals(method)) return "OK Wallet";
        if ("binance".equals(method)) return "$ Binance";
        return method;
    }

    // ============================================================ drawn icon / logo
    /** নিজে আঁকা vector icon (emoji না)। */
    private ImageView iconView(int res, int tint, int sizeDp) {
        ImageView iv = new ImageView(this);
        iv.setImageResource(res);
        iv.setColorFilter(tint, PorterDuff.Mode.SRC_IN);
        iv.setScaleType(ImageView.ScaleType.FIT_CENTER);
        iv.setLayoutParams(new LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp)));
        return iv;
    }

    /** সব মাধ্যমেরের আসল logo pic, গোল কোণায় কাটা। */
        private ImageView quickLogoView(int sizeDp) {
        ImageView iv = new ImageView(this);
        iv.setImageBitmap(LogoImages.get("quickpay"));
        iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
        iv.setLayoutParams(new LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp)));
        return iv;
    }

    private ImageView logoView(String method, int sizeDp) {
        ImageView iv = new ImageView(this);
        iv.setImageBitmap(LogoImages.get(method));
        iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
        final float radius = dp(12);
        iv.setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(),
                        radius);
            }
        });
        iv.setClipToOutline(true);
        iv.setLayoutParams(new LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp)));
        return iv;
    }

    /** হোমের feature সারি — panel-এর মতো সাদা গোল icon button। */
    private View featureRow() {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(2), 0, dp(4));
        row.addView(featureItem(R.drawable.ic_plus, "মেসেজ যোগ",
                Color.rgb(245, 166, 35), v -> showTab("add")));
        row.addView(featureItem(R.drawable.ic_history, "হিস্ট্রি",
                Color.rgb(140, 52, 148), v -> showTab("hist")));
        row.addView(featureItem(R.drawable.ic_user, "প্রোফাইল",
                Color.rgb(226, 19, 110), v -> showTab("profile")));
        row.addView(featureItem(R.drawable.ic_refresh, "সংযোগ পরীক্ষা",
                Color.rgb(21, 94, 239), v -> ping()));
        return row;
    }

    private View featureItem(int iconRes, String label, int color,
                             View.OnClickListener click) {
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.VERTICAL);
        item.setGravity(Gravity.CENTER);
        item.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        LinearLayout circle = new LinearLayout(this);
        circle.setGravity(Gravity.CENTER);
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{lighten(color), color});
        bg.setCornerRadius(dp(24));
        bg.setStroke(dp(2), Color.WHITE);
        circle.setBackground(bg);
        circle.setElevation(dp(3));
        circle.setLayoutParams(new LinearLayout.LayoutParams(dp(48), dp(48)));
        circle.addView(iconView(iconRes, Color.WHITE, 22));
        item.addView(circle);
        TextView lb = text(label, 11f, INK, true);
        lb.setGravity(Gravity.CENTER);
        lb.setPadding(0, dp(4), 0, 0);
        item.addView(lb);
        item.setOnClickListener(click);
        return item;
    }

    /** সব মাধ্যমের আসল logo card সারি — চাপলেই ওই method-এ মেসেজ যোগ। */
    private View logoRow() {
        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setPadding(0, dp(8), 0, dp(6));
        LinearLayout row = null;
        for (int i = 0; i < methods.length; i++) {
            if (i % 2 == 0) {
                row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                wrap.addView(row);
            }
            final String method = methods[i];
            LinearLayout card = new LinearLayout(this);
            card.setOrientation(LinearLayout.VERTICAL);
            card.setGravity(Gravity.CENTER);
            card.setPadding(dp(6), dp(12), dp(6), dp(10));
            GradientDrawable bg = rounded(Color.WHITE, 20);
            bg.setStroke(dp(1), Color.rgb(211, 224, 250));
            card.setBackground(bg);
            card.setElevation(dp(2));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                    LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
            lp.setMargins(dp(4), 0, dp(4), 0);
            card.setLayoutParams(lp);
            card.addView(methodLogoView(method, 54));
            TextView lb = text(SmsParser.methodBn(method), 13, INK, true);
            lb.setGravity(Gravity.CENTER);
            lb.setPadding(0, dp(7), 0, 0);
            card.addView(lb);
            card.setOnClickListener(v -> {
                setManualMethod(method);
                showTab("add");
            });
            row.addView(card);
        }
        return wrap;
    }

    // ============================================================ ছোট UI helper
    private LinearLayout page() {
        LinearLayout p = new LinearLayout(this);
        p.setOrientation(LinearLayout.VERTICAL);
        return p;
    }

    private LinearLayout cardBox(int radius) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(16), dp(14), dp(16), dp(16));
        GradientDrawable cardBg = rounded(Color.WHITE, radius);
        cardBg.setStroke(dp(1), Color.rgb(211, 224, 250));
        box.setBackground(cardBg);
        box.setElevation(dp(2));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(4), 0, dp(10));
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
        TextView t = text(s, 17, INK, true);
        t.setPadding(dp(2), dp(14), 0, dp(8));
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
        e.setHintTextColor(Color.rgb(156, 163, 175));
        e.setPadding(dp(12), dp(11), dp(12), dp(11));
        GradientDrawable bg = rounded(Color.rgb(245, 248, 255), 14);
        bg.setStroke(dp(1), Color.rgb(191, 210, 248));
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
                new int[]{BLUE, BLUE_DARK});
        grad.setCornerRadius(dp(24));
        b.setBackground(grad);
        b.setElevation(dp(3));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(50));
        lp.setMargins(0, dp(12), 0, dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    private Button smallButton(String s, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(13f);
        b.setTextColor(BLUE);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        GradientDrawable bg = rounded(Color.WHITE, 22);
        bg.setStroke(dp(1), BLUE);
        b.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(44), 1f);
        lp.setMargins(dp(3), dp(6), dp(3), dp(4));
        b.setLayoutParams(lp);
        b.setOnClickListener(click);
        return b;
    }

    // ============================================================ বাংলা সংখ্যা/তারিখ
    private String bnDigits(String s) {
        StringBuilder out = new StringBuilder();
        for (char c : s.toCharArray()) {
            out.append(c >= '0' && c <= '9' ? (char) ('০' + c - '0') : c);
        }
        return out.toString();
    }

    /** "Verify করার বাকি সময়: ৪:৩২" — ৩০ মিনিট expiry-র countdown। */
    private String countdownText(long leftMs) {
        long sec = (leftMs + 999) / 1000;
        return "Verify করার বাকি সময়: "
                + bnDigits(String.format(Locale.ENGLISH, "%d:%02d",
                        sec / 60, sec % 60))
                + " — সময় শেষ হলে আর verify হবে না";
    }

    private String bnNum(double v) {
        String s = v == Math.floor(v)
                ? String.format(Locale.ENGLISH, "%,.0f", v)
                : String.format(Locale.ENGLISH, "%,.2f", v);
        return bnDigits(s);
    }

    private String bnDate(long time) {
        return bnDigits(new SimpleDateFormat("dd/MM/yyyy", Locale.ENGLISH)
                .format(new Date(time)));
    }

    private String bnTime(long time) {
        return bnDigits(new SimpleDateFormat("HH:mm", Locale.ENGLISH)
                .format(new Date(time)));
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_LONG).show();
    }
}
