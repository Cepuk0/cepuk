package de.cepuk.phone;

import android.content.Intent;
import android.net.Uri;

/** Which addresses can be a Cepuk at home: with http only one of a home network, else the talk would go through the internet open for everybody. */
class House {
    static boolean isLink(Intent one) { return one != null && Intent.ACTION_VIEW.equals(one.getAction()) && one.getData() != null && "cepuk".equals(one.getData().getScheme()); }

    /** The address as it is kept, or "" when it is none. */
    static String of(String said) {
        String one = said == null ? "" : said.trim().replaceAll("/+$", "");
        if (!one.isEmpty() && !one.contains("://")) one = "http://" + one;
        if (one.length() > 200 || !one.matches("(?i)https?://[a-z0-9.-]+(:\\d{1,5})?")) return "";
        Uri at = Uri.parse(one); String host = String.valueOf(at.getHost()).toLowerCase(java.util.Locale.ROOT);
        return "https".equalsIgnoreCase(at.getScheme()) || near(host) ? one : "";
    }

    static boolean near(String host) {
        String[] four = host.split("\\.");
        if (four.length == 4 && host.matches("[0-9.]+")) try {
            int a = Integer.parseInt(four[0]), b = Integer.parseInt(four[1]); for (String part : four) if (Integer.parseInt(part) > 255) return false;
            return a == 10 || a == 127 || a == 192 && b == 168 || a == 172 && b >= 16 && b < 32 || a == 100 && b >= 64 && b < 128 || a == 169 && b == 254;
        } catch (NumberFormatException e) { return false; }
        return host.indexOf('.') < 0 && !host.isEmpty() || host.matches(".*\\.(local|lan|home|internal|home\\.arpa|fritz\\.box|ts\\.net)");
    }
}
