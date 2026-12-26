package com.autopay.sms;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * ফোন চালু / App update / unlock হলেই instant service আবার চালু,
 * inbox scan করে বন্ধ থাকা অবস্থায় আসা SMS ধরে, queue পাঠায়।
 */
public class BootReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        String a = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(a)
                && !"android.intent.action.QUICKBOOT_POWERON".equals(a)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)
                && !Intent.ACTION_USER_UNLOCKED.equals(a)
                && !Intent.ACTION_USER_PRESENT.equals(a)
                && !Intent.ACTION_TIME_CHANGED.equals(a)
                && !Intent.ACTION_DATE_CHANGED.equals(a)) {
            return;
        }
        if (!Sender.isEnabled(context)) {
            return;
        }
        InstantService.startIfEnabled(context);
        Watchdog.schedule(context);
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
