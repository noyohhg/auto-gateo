package com.autopay.sms;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** সব মোবাইল ব্যাংকিং-এর টাকা-আসা SMS থেকে TrxID + amount বের করে। */
public final class SmsParser {

    public static final class Result {
        public final String method;
        public final String trxId;
        public final double amount;
        Result(String method, String trxId, double amount) {
            this.method = method; this.trxId = trxId; this.amount = amount;
        }
    }

    private static final Pattern TRX = Pattern.compile(
            "(?i)(?:trx\\s?id|txn\\s?id|transaction\\s?id|trans\\s?id|ref(?:erence)?\\s?(?:no|id)?)"
            + "\\s*[:#.-]?\\s*([A-Z0-9]{6,24})");

    private static final Pattern[] AMOUNTS = {
            Pattern.compile("(?i)received\\s+(?:tk|bdt|৳)?\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)amount\\s*[:=]?\\s*(?:tk|bdt|৳)?\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)cash[\\s-]?in\\s+(?:of\\s+)?(?:tk|bdt|৳)?\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
            Pattern.compile("(?i)(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)\\s+(?:received|credited|জমা)"),
            Pattern.compile("(?i)(?:tk|bdt|৳)\\s*([0-9,]+(?:\\.[0-9]{1,2})?)"),
    };

    private SmsParser() {}

    private static String norm(String s) {
        if (s == null) return "";
        StringBuilder b = new StringBuilder(s.length());
        for (char c : s.toCharArray()) {
            if (c >= '০' && c <= '৯') b.append((char) ('0' + (c - '০')));
            else b.append(c);
        }
        return b.toString();
    }

    public static Result parse(String sender, String body) {
        if (body == null) return null;
        String clean = norm(body);
        String from = norm(sender).toLowerCase(Locale.ROOT);
        String text = clean.toLowerCase(Locale.ROOT);
        String all = from + " " + text;

        String method;
        if (all.contains("bkash")) method = "bkash";
        else if (all.contains("nagad")) method = "nagad";
        else if (all.contains("rocket") || all.contains("dbbl")) method = "rocket";
        else if (all.contains("upay")) method = "upay";
        else if (all.contains("cellfin")) method = "cellfin";
        else if (all.contains("surecash") || all.contains("sure cash")) method = "surecash";
        else if (all.contains("mcash") || all.contains("m-cash")) method = "mcash";
        else if (all.contains("ok wallet") || all.contains("okwallet")) method = "okwallet";
        else if (all.contains("tap") || all.contains("trust axiata")) method = "tap";
        else return null;

        boolean received = text.contains("received") || text.contains("cash in")
                || text.contains("cash-in") || text.contains("cashin")
                || text.contains("credited") || text.contains("জমা")
                || text.contains("পেয়েছেন") || text.contains("money received")
                || text.contains("deposit") || text.contains("added to your");
        if (!received) return null;
        // টাকা পাঠানো/তোলা বাদ — তবে "received ... send money" জাতীয়
        // টাকা-আসা SMS-এ send money থাকলেও received থাকলে নেব (miss বন্ধ)
        if (!text.contains("received") && !text.contains("cash")
                && (text.contains("cash out") || text.contains("cash-out")
                || text.contains("you have sent") || text.contains("payment of")
                || text.contains("পাঠিয়েছেন") || text.contains("ক্যাশ আউট"))) {
            return null;
        }
        if ((text.contains("cash out") || text.contains("cash-out"))
                && !text.contains("received") && !text.contains("cash in")
                && !text.contains("cash-in")) return null;

        Matcher tm = TRX.matcher(clean);
        if (!tm.find()) return null;
        String trx = tm.group(1).toUpperCase(Locale.ROOT);

        double amount = 0;
        for (Pattern p : AMOUNTS) {
            Matcher am = p.matcher(clean);
            if (am.find()) {
                try { amount = Double.parseDouble(am.group(1).replace(",", "")); }
                catch (NumberFormatException ignored) { amount = 0; }
                if (amount > 0) break;
            }
        }
        if (amount <= 0) return null;
        return new Result(method, trx, amount);
    }

    public static String methodBn(String method) {
        if ("bkash".equals(method)) return "বিকাশ";
        if ("nagad".equals(method)) return "নগদ";
        if ("rocket".equals(method)) return "রকেট";
        if ("upay".equals(method)) return "উপায়";
        if ("cellfin".equals(method)) return "সেলফিন";
        if ("tap".equals(method)) return "ট্যাপ";
        if ("surecash".equals(method)) return "শিওরক্যাশ";
        if ("mcash".equals(method)) return "এমক্যাশ";
        if ("okwallet".equals(method)) return "ওকে ওয়ালেট";
        if ("binance".equals(method)) return "Binance ($)";
        return method;
    }
}
