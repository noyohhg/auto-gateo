package com.autopay.sms;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** bKash / Nagad / Rocket-এর টাকা-আসা SMS থেকে TrxID + amount বের করে। */
public final class SmsParser {

    public static final class Result {
        public final String method;
        public final String trxId;
        public final double amount;

        Result(String method, String trxId, double amount) {
            this.method = method;
            this.trxId = trxId;
            this.amount = amount;
        }
    }

    private static final Pattern TRX = Pattern.compile(
            "(?i)(?:trxid|txn\\s?id|transaction\\s?id|trans\\s?id)\\s*[:#]?\\s*([A-Z0-9]{6,20})");

    // টাকার পরিমাণ: "received Tk 100.00", "Amount: Tk 100", "Cash In Tk 100",
    // "Tk100.00 received" — যেটা আগে মেলে সেটাই আসল পরিমাণ (balance/fee না)।
    private static final Pattern[] AMOUNTS = {
            Pattern.compile("(?i)received\\s+(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)amount\\s*[:=]?\\s*(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)cash\\s?in\\s+(?:of\\s+)?(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)\\s+(?:received|credited|জমা)"),
            Pattern.compile("(?i)(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
    };

    private SmsParser() {
    }

    public static Result parse(String sender, String body) {
        if (body == null) {
            return null;
        }
        String from = (sender == null ? "" : sender).toLowerCase(Locale.ROOT);
        String text = body.toLowerCase(Locale.ROOT);
        String all = from + " " + text;

        String method;
        if (all.contains("bkash")) {
            method = "bkash";
        } else if (all.contains("nagad")) {
            method = "nagad";
        } else if (all.contains("rocket") || all.contains("dbbl")) {
            method = "rocket";
        } else {
            return null; // অন্য SMS ধরব না
        }

        // টাকা পাঠানো/তোলার SMS বাদ — শুধু টাকা আসলেই পাঠাব
        if (text.contains("cash out") || text.contains("send money")
                || text.contains("payment of") || text.contains("you have sent")
                || text.contains("পাঠিয়েছেন") || text.contains("ক্যাশ আউট")) {
            return null;
        }
        boolean received = text.contains("received") || text.contains("cash in")
                || text.contains("credited") || text.contains("জমা")
                || text.contains("পেয়েছেন") || text.contains("money received");
        if (!received) {
            return null;
        }

        Matcher tm = TRX.matcher(body);
        if (!tm.find()) {
            return null;
        }
        String trx = tm.group(1).toUpperCase(Locale.ROOT);

        double amount = 0;
        for (Pattern p : AMOUNTS) {
            Matcher am = p.matcher(body);
            if (am.find()) {
                try {
                    amount = Double.parseDouble(am.group(1).replace(",", ""));
                } catch (NumberFormatException ignored) {
                    amount = 0;
                }
                if (amount > 0) {
                    break;
                }
            }
        }
        if (amount <= 0) {
            return null;
        }
        return new Result(method, trx, amount);
    }

    public static String methodBn(String method) {
        if ("bkash".equals(method)) return "বিকাশ";
        if ("nagad".equals(method)) return "নগদ";
        if ("rocket".equals(method)) return "রকেট";
        return method;
    }
}
