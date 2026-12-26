package com.autopay.sms;

import android.app.Notification;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.Locale;

/**
 * Taniya AI-র notification feature-এর মতো: ফোনের notification ২৪ ঘণ্টা
 * নজরে থাকে। বিকাশ/নগদ/রকেটের টাকা-আসা notification এলেই সঙ্গে সঙ্গে
 * ধরে server-এ পাঠায় — SMS-এর পাশাপাশি আরেকটা পথ, যাতে SMS miss
 * হলেও payment verify হয়। একই TrxID SMS দিয়েও এলে Sender-এর
 * knownTrx dedupe-এ duplicate যাবে না, double credit হবে না।
 * Data/internet না থাকলে queue-তে থাকে, internet এলেই যায়
 * (Sender.handleSms-এর একই queue)।
 *
 * চালু করতে user-কে নিজে Settings > Notification access থেকে
 * QuickPay SMS Allow করতে হবে — App নিজে এই permission নিতে পারে না।
 * অন্য notification-এর লেখা save/পাঠানো হয় না, শুধু সংখ্যা আর
 * শেষ সময়টুকু থাকে (status দেখানোর জন্য)।
 */
public class NotifListener extends NotificationListenerService {

    public static volatile NotifListener instance;

    /** Notification access দেওয়া আছে কিনা (Settings-এর list দেখে)। */
    public static boolean isAccessEnabled(Context ctx) {
        try {
            String enabled = Settings.Secure.getString(
                    ctx.getContentResolver(), "enabled_notification_listeners");
            if (enabled == null) return false;
            String flat = new ComponentName(ctx, NotifListener.class)
                    .flattenToString();
            String flatShort = new ComponentName(ctx, NotifListener.class)
                    .flattenToShortString();
            return enabled.contains(flat) || enabled.contains(flatShort);
        } catch (Exception e) {
            return false;
        }
    }

    @Override
    public void onListenerConnected() {
        instance = this;
        // Service আবার চালু হলে (ফোন restart / App update-এর পর) তখন
        // screen-এ থাকা payment notification-ও ধরে নিই — মাঝখানে
        // আসা টাকার খবর যেন miss না হয়। পুরনো হলে server-এর
        // ৫ মিনিট expiry নিয়মই ঠিক করবে, dedupe TrxID দিয়ে।
        try {
            StatusBarNotification[] active = getActiveNotifications();
            if (active != null) {
                for (StatusBarNotification sbn : active) {
                    capture(sbn, true);
                }
            }
        } catch (Throwable ignored) {
        }
    }

    @Override
    public void onListenerDisconnected() {
        if (instance == this) instance = null;
        // System কোনো কারণে ছিন্ন করলে নিজে আবার জোড়া লাগার চেষ্টা —
        // ২৪ ঘণ্টা নজরদারি যেন থেমে না থাকে (access দেওয়া থাকলেই হবে)।
        try {
            requestRebind(new ComponentName(this, NotifListener.class));
        } catch (Throwable ignored) {
        }
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        capture(sbn, false);
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification sbn) {
    }

    private void capture(StatusBarNotification sbn, boolean fromActiveList) {
        try {
            if (sbn == null || getPackageName().equals(sbn.getPackageName())) {
                return;
            }
            Notification n = sbn.getNotification();
            if (n == null || n.extras == null) return;
            Bundle ex = n.extras;
            String title = text(ex, Notification.EXTRA_TITLE);
            String body = text(ex, Notification.EXTRA_BIG_TEXT);
            if (body.isEmpty()) body = text(ex, Notification.EXTRA_TEXT);
            String sub = text(ex, Notification.EXTRA_SUB_TEXT);
            String all = (title + " " + body + " " + sub).trim();
            if (all.isEmpty()) return;

            // Status-এর জন্য শুধু সংখ্যা + শেষ সময় (লেখা save নয়)
            SharedPreferences p = Sender.prefs(this);
            p.edit()
                    .putLong("notif_seen_count",
                            p.getLong("notif_seen_count", 0) + 1)
                    .putLong("notif_last_at", System.currentTimeMillis())
                    .apply();

            if (!Sender.isEnabled(this)) return;

            // কোন method, sender hint থেকে: package নাম + title-এই
            // bkash/nagad/rocket/dbbl থাকে (যেমন com.bKash.customerapp,
            // com.konasl.nagad)। SmsParser টাকা-আসা + TrxID + amount
            // মিললেই শুধু নেয়, পাঠানো/তোলার notification বাদ দেয়।
            String hint = sbn.getPackageName() + " " + title;
            SmsParser.Result r = SmsParser.parse(hint, all);
            if (r == null) return;

            // একই notification বার বার update হলে একবারই পাঠাব
            // (TrxID dedupe তো Sender-এ আছেই, এটা বাড়তি সুরক্ষা)
            String sig = r.method + "|" + r.trxId;
            long now = System.currentTimeMillis();
            synchronized (NotifListener.class) {
                if (sig.equals(p.getString("notif_last_sig", ""))
                        && now - p.getLong("notif_last_sig_at", 0) < 60000) {
                    return;
                }
                p.edit().putString("notif_last_sig", sig)
                        .putLong("notif_last_sig_at", now)
                        .putLong("notif_payment_at", now)
                        .apply();
            }
            if (Sender.knownTrx(this, r.trxId)) {
                return;   // SMS দিয়ে আগেই গেছে — duplicate নয়
            }

            InstantService.startIfEnabled(this);
            final Context app = getApplicationContext();
            final String from = "notification:" + sbn.getPackageName();
            final String raw = all;
            // সঙ্গে সঙ্গে server-এ; internet না থাকলে Sender queue-তে
            // রাখবে, internet ফিরলেই InstantService পাঠিয়ে দেবে
            new Thread(() -> {
                PowerManager.WakeLock wl = Sender.wakeLock(app);
                try {
                    Sender.handleSms(app, r, from, raw);
                } finally {
                    if (wl != null && wl.isHeld()) wl.release();
                }
            }).start();
        } catch (Throwable ignored) {
        }
    }

    private static String text(Bundle ex, String key) {
        try {
            CharSequence cs = ex.getCharSequence(key);
            return cs == null ? "" : cs.toString().trim();
        } catch (Exception e) {
            return "";
        }
    }

    /** শেষ payment notification ধরার সময় (0 = এখনো হয়নি)। */
    public static long lastPaymentAt(Context ctx) {
        return Sender.prefs(ctx).getLong("notif_payment_at", 0);
    }

    /** মোট কত notification নজরে এসেছে (শুধু সংখ্যা)। */
    public static long seenCount(Context ctx) {
        return Sender.prefs(ctx).getLong("notif_seen_count", 0);
    }

    static String pkgHint(String pkg) {
        return pkg == null ? "" : pkg.toLowerCase(Locale.ROOT);
    }
}
