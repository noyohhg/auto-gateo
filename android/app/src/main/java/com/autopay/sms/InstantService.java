package com.autopay.sms;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

/**
 *  Instant service: অটো পাঠানো ON থাকলে এই foreground service চলতে থাকে,
 * তাই ফোন App-কে background-এ মেরে ফেলতে পারে না — SMS এলেই receiver
 * সঙ্গে সঙ্গে জাগে, ১ সেকেন্ডের মধ্যে server-এ পাঠায়।
 *
 * আরও যা করে:
 *  - ইন্টারনেট ফিরলেই (NetworkCallback) queue-র বাকি SMS সঙ্গে সঙ্গে পাঠায়
 *  - প্রতি ৩০ সেকেন্ডে বাকি SMS আবার চেষ্টা করে (delay-ওয়ালা WorkManager নেই)
 *  - প্রতি ৩ মিনিটে server-এ ছোট্ট ping দিয়ে সংযোগ গরম (warm) রাখে,
 *    যাতে আসল SMS পাঠাতে DNS/TLS-এ সময় না লাগে
 * Notification থাকলেও হবে, না থাকলেও হবে: user notification permission
 * না দিলে / notification OFF রাখলেও foreground service, SMS capture আর
 * queue send বন্ধ হবে না — Android তখন notification-টা শুধু দেখায় না,
 * service ঠিকই চলতে থাকে। Notification দেওয়া থাকলে একদম minimal/
 * silent (IMPORTANCE_MIN, শব্দ/কাঁপুনি/badge নেই)।
 */
public class InstantService extends Service {

    private static final String CHANNEL = "autopay_instant_min";
    private static final String OLD_CHANNEL = "autopay_instant";
    private static final int NOTIF_ID = 41;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private ConnectivityManager.NetworkCallback netCallback;
    private boolean running;

    /** অটো পাঠানো ON থাকলেই service চালু করো (যেকোনো জায়গা থেকে ডাকা যায়)। */
    public static void startIfEnabled(Context ctx) {
        if (!Sender.isEnabled(ctx)) {
            return;
        }
        try {
            Intent i = new Intent(ctx, InstantService.class);
            if (Build.VERSION.SDK_INT >= 26) {
                ctx.startForegroundService(i);
            } else {
                ctx.startService(i);
            }
        } catch (Exception ignored) {
            // background থেকে চালু আটকালে পরের বার App খুললেই চালু হবে
        }
    }

    public static void stop(Context ctx) {
        try {
            ctx.stopService(new Intent(ctx, InstantService.class));
        } catch (Exception ignored) {
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!Sender.isEnabled(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        // Notification permission না থাকলেও / notification OFF থাকলেও
        // startForeground চলবে (Android শুধু notification দেখায় না)।
        // কোনো ফোনে তবু exception এলে service মরবে না — loop গুলো
        // plain service হিসেবেই চলবে, watchdog আবার চেষ্টা করবে।
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIF_ID, buildNotification(),
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(NOTIF_ID, buildNotification());
            }
        } catch (Exception e) {
            try {
                startForeground(NOTIF_ID, buildNotification());
            } catch (Exception ignored) {
                // notification ছাড়াই চলবে — SMS capture/queue বন্ধ না
            }
        }
        if (!running) {
            running = true;
            watchNetwork();
            Watchdog.schedule(this);
            handler.post(retryLoop);
            handler.postDelayed(scanLoop, 3000);
            handler.postDelayed(warmLoop, 5000);
            handler.postDelayed(updateLoop, 20000);
        }
        // ফোন কোনো কারণে মেরে ফেললে নিজে নিজে আবার চালু হবে
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        // ২৪ ঘণ্টা: service মরে গেলে (OEM kill) watchdog দিয়ে আবার চালু।
        // User নিজে OFF করলে isEnabled false, তাই আর চালু হবে না।
        if (Sender.isEnabled(this)) {
            Watchdog.scheduleRestart(this, 5000);
        }
        handler.removeCallbacksAndMessages(null);
        if (netCallback != null) {
            try {
                ConnectivityManager cm =
                        (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
                if (cm != null) cm.unregisterNetworkCallback(netCallback);
            } catch (Exception ignored) {
            }
            netCallback = null;
        }
        super.onDestroy();
    }

    /** Recent apps থেকে swipe করে সরালেও নিজে আবার চালু হবে। */
    @Override
    public void onTaskRemoved(Intent rootIntent) {
        if (Sender.isEnabled(this)) {
            Watchdog.scheduleRestart(this, 5000);
            startIfEnabled(this);
        }
        super.onTaskRemoved(rootIntent);
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    /** ইন্টারনেট ফিরলেই বাকি SMS সঙ্গে সঙ্গে পাঠাও — অপেক্ষা না। */
    private void watchNetwork() {
        try {
            ConnectivityManager cm =
                    (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            if (cm == null) return;
            netCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    retryNow();
                }
            };
            cm.registerNetworkCallback(new NetworkRequest.Builder().build(), netCallback);
        } catch (Exception ignored) {
        }
    }

    private void retryNow() {
        if (Sender.pendingCount(this) == 0) return;
        new Thread(() -> Sender.retryPending(getApplicationContext())).start();
    }

    /** বাকি SMS থাকলে প্রতি ৩০ সেকেন্ডে আবার চেষ্টা। */
    private final Runnable retryLoop = new Runnable() {
        @Override
        public void run() {
            if (!running) return;
            if (!Sender.isEnabled(InstantService.this)) {
                stopSelf();
                return;
            }
            retryNow();
            handler.postDelayed(this, 15000);
        }
    };

    /** প্রতি ২০ সেকেন্ডে inbox scan — receiver miss করলেও SMS ধরা পড়বে। */
    private final Runnable scanLoop = new Runnable() {
        @Override
        public void run() {
            if (!running) return;
            new Thread(() -> {
                android.os.PowerManager.WakeLock wl =
                        Sender.wakeLock(getApplicationContext());
                try {
                    Sender.scanInbox(getApplicationContext());
                    Sender.retryPending(getApplicationContext());
                    Sender.recheckUnverified(getApplicationContext());
                } finally {
                    if (wl != null && wl.isHeld()) wl.release();
                }
            }).start();
            handler.postDelayed(this, 20000);
        }
    };

    /** নতুন App version বের হলেই notification — App বন্ধ থাকলেও। */
    private final Runnable updateLoop = new Runnable() {
        @Override
        public void run() {
            if (!running) return;
            UpdateChecker.checkInBackground(InstantService.this);
            handler.postDelayed(this, 300000);
        }
    };

    /** সংযোগ গরম রাখা: আসল SMS এলে যেন সঙ্গে সঙ্গে যায়। */
    private final Runnable warmLoop = new Runnable() {
        @Override
        public void run() {
            if (!running) return;
            new Thread(() -> Sender.warmPing(getApplicationContext())).start();
            handler.postDelayed(this, 180000);
        }
    };

    private Notification buildNotification() {
        try {
            NotificationManager nm =
                    (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (Build.VERSION.SDK_INT >= 26 && nm != null) {
                // পুরনো LOW channel সরিয়ে নতুন MIN channel — একদম
                // minimal/silent, উপরে ভেসে উঠবে না, শব্দ হবে না।
                try { nm.deleteNotificationChannel(OLD_CHANNEL); }
                catch (Exception ignored) {}
                NotificationChannel ch = new NotificationChannel(
                        CHANNEL, "অটো verify (instant)",
                        NotificationManager.IMPORTANCE_MIN);
                ch.setDescription("SMS এলেই সঙ্গে সঙ্গে verify করার জন্য চালু থাকে। "
                        + "Notification বন্ধ রাখলেও App ২৪ ঘণ্টা চলবে।");
                ch.setShowBadge(false);
                ch.enableVibration(false);
                ch.enableLights(false);
                ch.setSound(null, null);
                ch.setLockscreenVisibility(Notification.VISIBILITY_SECRET);
                nm.createNotificationChannel(ch);
            }
        } catch (Exception ignored) {
            // notification তৈরি না হলেও service চলবে
        }
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL)
                : new Notification.Builder(this);
        b.setContentTitle("QuickPay instant চালু")
                .setContentText(Sender.pendingCount(this) > 0
                        ? "পাঠানো বাকি " + Sender.pendingCount(this)
                                + "টা SMS — ইন্টারনেট এলেই যাবে, বন্ধ করবেন না"
                        : "২৪ ঘণ্টা নজর রাখছে — SMS এলেই verify হবে, বন্ধ করবেন না")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentIntent(pi)
                .setOngoing(true)
                .setPriority(Notification.PRIORITY_MIN)
                .setVisibility(Notification.VISIBILITY_SECRET)
                .setOnlyAlertOnce(true)
                .setShowWhen(false);
        // silent: channel-এ sound null + IMPORTANCE_MIN
        return b.build();
    }
}
