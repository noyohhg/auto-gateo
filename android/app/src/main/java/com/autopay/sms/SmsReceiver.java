package com.autopay.sms;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.PowerManager;
import android.telephony.SmsMessage;

import java.util.LinkedHashMap;
import java.util.Map;

/** SMS এলেই জাগে: বিকাশ/নগদ/রকেটের টাকা-আসা SMS হলে server-এ পাঠায়। */
public class SmsReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!"android.provider.Telephony.SMS_RECEIVED".equals(intent.getAction())) {
            return;
        }
        if (!Sender.isEnabled(context)) {
            return;
        }
        Bundle bundle = intent.getExtras();
        if (bundle == null) {
            return;
        }
        Object[] pdus = (Object[]) bundle.get("pdus");
        if (pdus == null) {
            return;
        }
        String format = bundle.getString("format");
        // লম্বা SMS টুকরো টুকরো আসে — একই পাঠকের টুকরো জোড়া দিই
        Map<String, StringBuilder> bySender = new LinkedHashMap<>();
        for (Object pdu : pdus) {
            SmsMessage msg = SmsMessage.createFromPdu((byte[]) pdu, format);
            if (msg == null) {
                continue;
            }
            String from = msg.getOriginatingAddress();
            String body = msg.getMessageBody();
            if (from == null || body == null) {
                continue;
            }
            bySender.computeIfAbsent(from, k -> new StringBuilder()).append(body);
        }
        // ⚡ instant service চলমান রাখি, যাতে পরের SMS-ও সঙ্গে সঙ্গে ধরা পড়ে
        InstantService.startIfEnabled(context);
        for (Map.Entry<String, StringBuilder> e : bySender.entrySet()) {
            String raw = e.getValue().toString();
            SmsParser.Result r = SmsParser.parse(e.getKey(), raw);
            if (r == null) {
                continue;
            }
            final PendingResult pending = goAsync();
            final Context app = context.getApplicationContext();
            final String from = e.getKey();
            // ⚡ সঙ্গে সঙ্গে পাঠাই; পাঠানোর সময় ফোন ঘুমাবে না
            new Thread(() -> {
                PowerManager.WakeLock wl = Sender.wakeLock(app);
                try {
                    Sender.handleSms(app, r, from, raw);
                } finally {
                    if (wl != null && wl.isHeld()) wl.release();
                    pending.finish();
                }
            }).start();
        }
    }
}
