package de.cepuk.phone;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;

/** The way to Cepuk at home. Its address and the key of this phone lie in the app and go nowhere else. */
class Line {
    static class Unknown extends Exception { }
    static class Off extends Exception { }  // the home has switched the helper of this phone off
    static class Refused extends Exception { }  // this file is never taken

    private final SharedPreferences kept; private final Road road;
    private final String app;
    private final String me;  // a number made up by this app, and the name the person gave the phone; both stay at home
    Line(Context of) { me = me(of); app = Setup.name(of); road = Road.of(of); kept = of.getSharedPreferences("cepuk", Context.MODE_PRIVATE); }

    private static synchronized String me(Context of) {
        SharedPreferences mine = of.getSharedPreferences("cepuk", Context.MODE_PRIVATE); String id = mine.getString("me", "");
        if (id.isEmpty()) { id = String.format("%016x", new java.security.SecureRandom().nextLong()); mine.edit().putString("me", id).apply(); }
        String name = android.provider.Settings.Global.getString(of.getContentResolver(), "device_name"); if (name == null || name.isEmpty()) name = android.os.Build.MODEL;
        try { return id + ";" + URLEncoder.encode(name, "UTF-8"); } catch (java.io.UnsupportedEncodingException e) { return id; }
    }
    /** Whether the home lets the helper work on this phone. An older home, or none in reach, says nothing against it. */
    boolean helperAllowed() { try { return get("/phone/app/hello").optBoolean("helper", true); } catch (Exception e) { return true; } }

    String home() { return kept.getString("home", ""); }

    /** Who writes: the same name as on the chat page, or nothing, then it is the owner. */
    JSONObject from(JSONObject what, String as) throws Exception { String who = kept.getString("who", ""); return who.isEmpty() ? what : what.put(as, who); }

    void join(String code) throws Exception { send("/phone/join", "application/x-www-form-urlencoded; charset=utf-8", ("code=" + URLEncoder.encode(code, "UTF-8")).getBytes("UTF-8"), 20000); }

    /** Shows the code to a home that is not kept yet and gives back the key of this phone. */
    static String keyOf(String home, String code) throws Exception {
        HttpURLConnection line = (HttpURLConnection) new URL(home + "/phone/join").openConnection();
        try {
            line.setConnectTimeout(8000); line.setReadTimeout(20000); line.setInstanceFollowRedirects(false); line.setRequestMethod("POST"); line.setDoOutput(true);
            line.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=utf-8"); line.getOutputStream().write(("code=" + URLEncoder.encode(code, "UTF-8")).getBytes("UTF-8"));
            int said = line.getResponseCode(); String given = line.getHeaderField("Set-Cookie");
            if (said == 401 || said == 403) throw new Unknown();
            if (said >= 400 || given == null || !given.startsWith("cepuk_device=")) throw new Exception("" + said);
            return given.split(";")[0];
        } finally { line.disconnect(); }
    }

    /** The devices of the home. The page of the devices keeps the key to their screens among the cookies, so they go along here. */
    JSONObject devices() throws Exception { return new JSONObject(new String(send("/computers/list", null, null, 9000), "UTF-8")); }
    /** One step on another computer of the home; the key to its screen lies among the cookies. */
    JSONObject work(String id, JSONObject what) throws Exception { return new JSONObject(new String(send("/computers/" + id + "/work", "application/json; charset=utf-8", what.toString().getBytes("UTF-8"), 40000), "UTF-8")); }
    JSONObject post(String path, JSONObject body) throws Exception { return new JSONObject(new String(send(path, "application/json; charset=utf-8", body.toString().getBytes("UTF-8"), 180000), "UTF-8")); }
    byte[] sound(JSONObject body) throws Exception { return send("/v1/tts", "application/json; charset=utf-8", body.toString().getBytes("UTF-8"), 60000); }
    JSONObject get(String path) throws Exception { return new JSONObject(new String(send(path, null, null, 20000), "UTF-8")); }

    JSONObject upload(File clip, String path, double seconds) throws Exception {
        String edge = "cepuk" + System.nanoTime(); ByteArrayOutputStream all = new ByteArrayOutputStream();
        String[][] said = {{"project", "agent_core"}, {"path", path}, {"session_id", "chat"}, {"phone", "true"}, {"duration", "" + seconds}, {"user_id", kept.getString("who", "")}};
        for (String[] one : said) if (!one[1].isEmpty()) all.write(("--" + edge + "\r\nContent-Disposition: form-data; name=\"" + one[0] + "\"\r\n\r\n" + one[1] + "\r\n").getBytes("UTF-8"));
        all.write(("--" + edge + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"" + clip.getName() + "\"\r\nContent-Type: audio/mp4\r\n\r\n").getBytes("UTF-8"));
        try (InputStream in = new FileInputStream(clip)) { copy(in, all); }
        all.write(("\r\n--" + edge + "--\r\n").getBytes("UTF-8"));
        return new JSONObject(new String(send("/v1/upload", "multipart/form-data; boundary=" + edge, all.toByteArray(), 120000), "UTF-8"));
    }

    /** How much of a big file is at home already. */
    long carried(String mark, long whole) throws Exception { return get("/v1/phone_files?id=" + mark + "&all=" + whole).getLong("have"); }
    String lies = "";  // where the last whole file lies at home
    long carry(String mark, String name, long at, long whole, byte[] piece) throws Exception {
        String who = kept.getString("who", ""), way = "/v1/phone_files?id=" + mark + "&name=" + URLEncoder.encode(name, "UTF-8") + "&at=" + at + "&all=" + whole + (who.isEmpty() ? "" : "&user=" + URLEncoder.encode(who, "UTF-8"));
        JSONObject said = new JSONObject(new String(send(way, "application/octet-stream", piece, 120000), "UTF-8")); lies = said.optString("path", lies); return said.getLong("have");
    }

    private static void copy(InputStream in, OutputStream out) throws Exception { byte[] some = new byte[8192]; for (int n; (n = in.read(some)) > 0; ) out.write(some, 0, n); }

    private byte[] send(String path, String kind, byte[] body, int patience) throws Exception {
        try { return once(path, kind, body, patience); }
        catch (Away e) {  // nobody was reached, so nothing was sent yet: perhaps the phone is not at home
            if (!road.kept() || !road.open()) throw e;
            return once(path, kind, body, patience);
        } finally { road.used(); }
    }

    static class Away extends java.io.IOException { Away(Exception why) { super(why); } }

    private byte[] once(String path, String kind, byte[] body, int patience) throws Exception {
        HttpURLConnection line = (HttpURLConnection) new URL(home() + path).openConnection();
        try {
            line.setConnectTimeout(road.kept() && !road.isUp() ? 3000 : 8000); line.setReadTimeout(patience); line.setInstanceFollowRedirects(false);
            String key = kept.getString("key", "");
            if (!key.isEmpty()) line.setRequestProperty("Cookie", key);
            if (path.startsWith("/computers")) {
                String all = android.webkit.CookieManager.getInstance().getCookie(home() + path); if (all != null && !all.isEmpty()) line.setRequestProperty("Cookie", all);
                line.setRequestProperty("User-Agent", "Android Mobile " + android.os.Build.MODEL + " CepukApp/" + app);
            }
            line.setRequestProperty("X-Cepuk-App", me);
            if (body != null) { line.setRequestMethod("POST"); line.setDoOutput(true); line.setRequestProperty("Content-Type", kind); }
            try { line.connect(); } catch (java.io.IOException e) { throw new Away(e); }
            if (body != null) { line.getOutputStream().write(body); }
            int code = line.getResponseCode();
            String given = line.getHeaderField("Set-Cookie");
            if (path.equals("/phone/join") && given != null) kept.edit().putString("key", given.split(";")[0]).apply();
            if (code == 401 || code == 403) throw new Unknown();
            if (code == 423) throw new Off();
            if (code == 413) throw new Refused();
            if (code >= 400) throw new Exception("" + code);
            ByteArrayOutputStream all = new ByteArrayOutputStream(); copy(line.getInputStream(), all);
            return all.toByteArray();
        } finally { line.disconnect(); }
    }
}
