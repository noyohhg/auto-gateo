package com.autopay.sms;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** ফোন চালু হলে queue-তে থাকা SMS আবার পাঠানোর চেষ্টা করে। */
public class BootReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) {
            return;
        }
        if (!Sender.isEnabled(context)) {
            return;
        }
        // ফোন চালু হলেই instant service আবার চলবে
        InstantService.startIfEnabled(context);
        if (Sender.pendingCount(context) == 0) {
            return;
        }
        final PendingResult pending = goAsync();
        final Context app = context.getApplicationContext();
        new Thread(() -> {
            try {
                Sender.retryPending(app);
            } finally {
                pending.finish();
            }
        }).start();
    }
}
