package com.autopay.sms;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.SystemClock;

/**
 * ২৪ ঘণ্টা নজরদারির watchdog: প্রতি ৫ মিনিটে জেগে দেখে instant
 * service চলছে কিনা, inbox scan করে missed SMS ধরে, queue-তে
 * server ack না পাওয়া SMS আবার পাঠায়। Service কোনো কারণে মরে
 * গেলে আবার চালু করার চেষ্টা করে (Android আটকালে পরের বার App
 * খুললেই চালু হবে — notification না থাকলে বুঝবেন বন্ধ আছে)।
 */
public class Watchdog extends BroadcastReceiver {

    private static final int REQ = 77;

    private static PendingIntent pending(Context ctx) {
        Intent i = new Intent(ctx, Watchdog.class);
        return PendingIntent.getBroadcast(ctx, REQ, i,
                PendingIntent.FLAG_UPDATE_CURRENT
                        | PendingIntent.FLAG_IMMUTABLE);
    }

    /** প্রতি ৫ মিনিটের watchdog চালু রাখো। */
    public static void schedule(Context ctx) {
        if (!Sender.isEnabled(ctx)) return;
        try {
            AlarmManager am =
                    (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
            if (am == null) return;
            if (android.os.Build.VERSION.SDK_INT >= 31
                    && am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(
                        AlarmManager.ELAPSED_REALTIME_WAKEUP,
                        SystemClock.elapsedRealtime() + 5 * 60 * 1000L,
                        pending(ctx));
            } else {
                // inexact repeating Doze-এ অনেক দেরি করে; একবারের
                // allow-while-idle alarm chain (প্রতিবার নিজে আবার schedule)
                am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP,
                        SystemClock.elapsedRealtime() + 5 * 60 * 1000L,
                        pending(ctx));
            }
        } catch (Exception ignored) {
        }
    }

    /** একবারের দ্রুত restart (swipe-kill-এর পর)। */
    public static void scheduleRestart(Context ctx, long delayMs) {
        try {
            AlarmManager am =
                    (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
            if (am == null) return;
            am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP,
                    SystemClock.elapsedRealtime() + delayMs, pending(ctx));
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!Sender.isEnabled(context)) return;
        InstantService.startIfEnabled(context);
        schedule(context);
        final PendingResult pending = goAsync();
        final Context app = context.getApplicationContext();
        new Thread(() -> {
            try {
                Sender.scanInbox(app);
                Sender.retryPending(app);
                Sender.recheckUnverified(app);
            } finally {
                pending.finish();
            }
        }).start();
    }
}
