package de.cepuk.phone;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/** The app: the pages of Cepuk at home (chat, overview, lab) in one window. The round helper is switched on and off from there. */
public class Start extends Activity {
    private static final int EAR = 1, FILES = 2, PAGE_EAR = 3;
    private SharedPreferences kept;
    private WebView page; private LinearLayout away; private TextView awaySaid; private Button again, where;
    private ValueCallback<Uri[]> files; private PermissionRequest wish;
    private boolean broken; private String shown = "";

    @Override protected void onCreate(Bundle old) {
        super.onCreate(old);
        kept = getSharedPreferences("cepuk", MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.rgb(11, 11, 11)); getWindow().setNavigationBarColor(Color.rgb(13, 19, 22));
        FrameLayout all = new FrameLayout(this); all.setBackgroundColor(Color.rgb(11, 11, 11));
        page = new WebView(this); page.setBackgroundColor(Color.rgb(11, 11, 11)); all.addView(page);
        away = nobodyThere(); all.addView(away); setContentView(all);
        WebSettings how = page.getSettings();
        how.setJavaScriptEnabled(true); how.setDomStorageEnabled(true); how.setMediaPlaybackRequiresUserGesture(false);
        how.setAllowFileAccess(false); how.setAllowContentAccess(false); how.setTextZoom(100);
        how.setUserAgentString(how.getUserAgentString() + " CepukApp/" + Setup.name(this));
        CookieManager.getInstance().setAcceptThirdPartyCookies(page, false);
        page.setWebViewClient(new Pages()); page.setWebChromeClient(new Wishes()); page.setDownloadListener(saves);
        if (home().length() < 10 && !House.isLink(getIntent())) startActivity(new Intent(this, Setup.class));
    }

    private String home() { return kept.getString("home", ""); }

    /** Only a page of the house itself: the same scheme, the same name, the same port. */
    private boolean ours(String address) {
        if (address == null || home().length() < 10) return false;
        Uri one = Uri.parse(address), house = Uri.parse(home());
        return house.getScheme() != null && house.getAuthority() != null && house.getScheme().equalsIgnoreCase(one.getScheme()) && house.getAuthority().equalsIgnoreCase(one.getAuthority());
    }

    private void opens() {
        if (home().length() < 10) return;
        shown = home(); broken = false; String key = kept.getString("key", "");
        if (!key.isEmpty()) CookieManager.getInstance().setCookie(home(), key + "; Path=/; Max-Age=34560000; HttpOnly; SameSite=Lax");  // one key for the pages and for the helper
        final Road road = Road.of(this);
        if (!road.kept()) { page.loadUrl(first()); return; }
        looks(true); final int mine = ++look;
        new Thread(new Runnable() { public void run() { road.open(); runOnUiThread(new Runnable() { public void run() { if (!isDestroyed() && mine == look) page.loadUrl(first()); } }); } }).start();
    }

    /** Which page the net wants to see. */
    private String to = "";
    private String first() { String where = to.isEmpty() ? kept.getString("page", "/") : to; to = ""; return home() + where; }
    private void goes() { String at = String.valueOf(page.getUrl()), where = first(); if (!at.equals(where)) page.loadUrl(where); }

    private int look;
    /** While the way home is looked for the window says so. */
    private void looks(boolean on) { awaySaid.setText(on ? R.string.looks : R.string.away); again.setVisibility(on ? View.GONE : View.VISIBLE); where.setVisibility(on ? View.GONE : View.VISIBLE); away.setVisibility(View.VISIBLE); page.setVisibility(View.INVISIBLE); }

    @Override protected void onResume() {
        super.onResume();
        if (!Renew.waits.isEmpty() && getPackageManager().canRequestPackageInstalls()) Renew.of(this, Renew.waits);  // allowed a moment ago: it goes on by itself
        page.onResume();
        Intent now = getIntent();
        if (House.isLink(now)) { setIntent(new Intent(this, Start.class)); joins(now.getData()); return; }
        if (joining) return;
        Renew.welcome(this, kept, home());
        if (now.getBooleanExtra("ear", false)) { now.removeExtra("ear"); requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, EAR); }
        boolean anew = now.getBooleanExtra("anew", false); now.removeExtra("anew");
        if (now.hasExtra("to")) { to = now.getStringExtra("to"); now.removeExtra("to"); }
        if (anew || broken || !shown.equals(home())) opens(); else { if (!to.isEmpty()) goes(); tells(); comesBack(); }
        if (kept.getBoolean("wanted", false) && Helper.here != null) { kept.edit().remove("wanted").apply(); circle(true); }  // back from the settings of the phone
    }
    /** The phone may have left the house, or come home, since the window was last seen. */
    private void comesBack() { final Road road = Road.of(this); if (road.kept()) new Thread(new Runnable() { public void run() { road.open(); } }).start(); }
    @Override protected void onStart() { super.onStart(); Road.of(this).hold(true); }
    @Override protected void onStop() { super.onStop(); Road.of(this).hold(false); }
    @Override protected void onPause() { super.onPause(); CookieManager.getInstance().flush(); }
    @Override protected void onDestroy() { page.destroy(); super.onDestroy(); }
    @Override protected void onNewIntent(Intent now) { super.onNewIntent(now); setIntent(now); }
    @Override public void onBackPressed() { if (away.getVisibility() != View.VISIBLE && page.canGoBack()) page.goBack(); else moveTaskToBack(true); }

    /** A link of a page wants to connect the app: the person sees the address and decides. */
    private boolean joining;
    private void joins(Uri link) {
        final String to = House.of(link.getQueryParameter("home")), given = link.getQueryParameter("code"), said = given == null ? "" : given, wish = String.valueOf(link.getQueryParameter("page"));
        final String begins = wish.matches("(/[a-z0-9_-]+)+") ? wish : "/";  // the tablet of a child begins with its pictures, not with the chat
        final String code = said.matches("[A-Za-z0-9-]{4,12}") ? said : "";
        joining = true;
        if (to.isEmpty()) { notJoined(getString(R.string.home_wrong) + "\n\n" + link.getQueryParameter("home")); return; }
         look++; looks(true);
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(R.string.join_title).setMessage(getString(R.string.join_ask, to)).setCancelable(false)
            .setNegativeButton(R.string.no, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { joining = false; if (home().isEmpty()) finish(); else opens(); } })
            .setPositiveButton(R.string.yes, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) {
                new Thread(new Runnable() { public void run() {
                    int wrong = 0; String key = "";
                    // Only when the new home has let the phone in, the old one is given up.
                    Road.of(Start.this).straight();
                    if (!code.isEmpty()) try { key = Line.keyOf(to, code); } catch (Line.Unknown e) { wrong = R.string.code_old; } catch (Exception e) { wrong = R.string.away; }
                    final int trouble = wrong; final String got = key;
                    runOnUiThread(new Runnable() { public void run() {
                        if (trouble != 0) { notJoined(getString(trouble)); return; }
                        joining = false;
                        SharedPreferences.Editor now = kept.edit(); if (!got.isEmpty()) now.putString("key", got); else if (!to.equals(home())) now.remove("key");
                        now.putString("home", to).putString("page", begins).apply(); opens();
                    } });
                } }).start();
            } }).show();
    }

    /** The person asked for another home and did not get it: said aloud, before the old one opens as if nothing had been. */
    private void notJoined(String why) {
        if (isDestroyed()) return;
        look++; looks(true);
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(R.string.join_not).setMessage(why + (home().isEmpty() ? "" : "\n\n" + getString(R.string.join_still, home()))).setCancelable(false)
            .setNeutralButton(R.string.where, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { joining = false; broken = true; startActivity(new Intent(Start.this, Setup.class)); } })
            .setPositiveButton(R.string.close, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { joining = false; if (home().isEmpty()) startActivity(new Intent(Start.this, Setup.class)); else opens(); } }).show();
    }

    // ---------------------------------------------------------------- the round helper

    private boolean circleOn() { return Helper.here != null && kept.getBoolean("circle", true) && Helper.here.circleShown(); }

    private void circle(boolean on) {
        if (on && Helper.here == null) { kept.edit().putBoolean("wanted", true).apply(); startActivity(new Intent(this, Setup.class)); return; }
        if (on) { final Line line = new Line(this); new Thread(new Runnable() { public void run() { final boolean may = line.helperAllowed(); runOnUiThread(new Runnable() { public void run() {
            if (may) switches(true); else { switches(false); Toast.makeText(Start.this, R.string.helper_off, Toast.LENGTH_LONG).show(); }
        } }); } }).start(); return; }
        switches(false);
    }
    private void switches(boolean on) {
        kept.edit().putBoolean("circle", on).apply();
        if (Helper.here != null) Helper.here.circle(on);
        page.postDelayed(new Runnable() { public void run() { tells(); } }, 250);
    }

    /** The page shows whether the helper is on. It answers with the name of the person, so that the helper writes as the same one. */
    private void tells() {
        if (!ours(page.getUrl())) return;
        page.evaluateJavascript("window.cepukApp ? String(window.cepukApp({assistant: " + circleOn() + ", version: " + Setup.version(this) + "}) || '') : ''", new ValueCallback<String>() { public void onReceiveValue(String said) {
            try { String who = new org.json.JSONArray("[" + said + "]").optString(0, ""); if (!who.isEmpty() && who.length() < 60) kept.edit().putString("who", who).apply(); } catch (org.json.JSONException e) { /* another page */ }
        } });
    }

    /** What a page of the house may ask of the app, and only after a touch. */
    private void asks(Uri what) {
        String all = what.getHost() + (what.getPath() == null ? "" : what.getPath());
        if (all.equals("assistant/on")) circle(true);
        else if (all.startsWith("far/")) {  // chosen on the map: with the round sign there, the net has to know which screen is open
            String id = what.getLastPathSegment(), name = String.valueOf(what.getQueryParameter("name"));
            if (id != null && id.matches("[0-9a-f]{6,40}") && circleOn()) { Helper.here.shows(id, name.length() > 40 ? name.substring(0, 40) : name); page.evaluateJavascript("window.cepukFar && cepukFar()", null); }
        }
        else if (all.equals("lock")) {
            CookieManager.getInstance().flush();
            Lock.tell = new Lock.Told() { public void lock(String how) { if (!isDestroyed()) page.evaluateJavascript("window.cepukLock && cepukLock('" + how.replaceAll("[^a-z]", "") + "')", null); } };
            startActivity(new Intent(this, Lock.class));
        }
        else if (all.equals("assistant/off")) circle(false);
        else if (all.equals("assistant/talk")) { if (Helper.here == null) circle(true); else { final Line line = new Line(this); new Thread(new Runnable() { public void run() { final boolean may = line.helperAllowed(); runOnUiThread(new Runnable() { public void run() {
            if (may) { switches(true); if (Helper.here != null) Helper.here.talks(); } else { switches(false); Toast.makeText(Start.this, R.string.helper_off, Toast.LENGTH_LONG).show(); }
        } }); } }).start(); } }
        else if (all.equals("assistant/here")) { if (!circleOn()) circle(true); else { moveTaskToBack(true); Helper.here.here(); } }  // chosen on the map: this phone itself
        else if (all.equals("paste")) page.evaluateJavascript("window.cepukPastes && cepukPastes(" + org.json.JSONObject.quote(Card.copied(this)) + ")", null);  // only after a touch on its own button
        else if (all.equals("lid/on")) { if (android.provider.Settings.canDrawOverlays(this)) startForegroundService(new Intent(this, Lid.class)); else Toast.makeText(this, R.string.lid_not, Toast.LENGTH_LONG).show(); }
        else if (all.startsWith("settings")) startActivity(new Intent(this, Setup.class));
    }

    // ---------------------------------------------------------------- the window

    private class Pages extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest one) {
            Uri to = one.getUrl();
            if ("cepuk".equals(to.getScheme())) { if (one.isForMainFrame() && one.hasGesture() && ours(view.getUrl())) asks(to); return true; }
            if (!one.isForMainFrame() || ours(to.toString())) return false;
            // Everything that is not at home opens in the browser of the phone, never in here.
            String kind = String.valueOf(to.getScheme());
            if (one.hasGesture() && (kind.equals("http") || kind.equals("https") || kind.equals("mailto") || kind.equals("tel")))
                try { startActivity(new Intent(kind.equals("tel") ? Intent.ACTION_DIAL : Intent.ACTION_VIEW, to)); } catch (ActivityNotFoundException e) { /* nothing can open it */ }
            return true;
        }
        @Override public void onPageFinished(WebView view, String address) {
            if (broken || !ours(address)) return;
            away.setVisibility(View.GONE); page.setVisibility(View.VISIBLE);
            String all = CookieManager.getInstance().getCookie(home());  // joined on the page itself: the helper uses the same key
            if (all != null) for (String one : all.split(";")) if (one.trim().startsWith("cepuk_device=")) kept.edit().putString("key", one.trim()).apply();
            tells();
        }
        @Override public void onReceivedError(WebView view, WebResourceRequest one, WebResourceError why) {
            if (!one.isForMainFrame()) return;
            broken = true; if (!joining) looks(false);
        }
    }

    private class Wishes extends WebChromeClient {
        @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> to, FileChooserParams how) {
            if (files != null) files.onReceiveValue(null);
            files = to;
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, how.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
            try { startActivityForResult(pick, FILES); } catch (ActivityNotFoundException e) { files = null; return false; }
            return true;
        }
        @Override public void onPermissionRequest(final PermissionRequest one) {
            boolean ear = false; for (String what : one.getResources()) ear |= PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(what);
            if (!ear || !ours(String.valueOf(one.getOrigin()).replaceAll("/+$", ""))) { one.deny(); return; }
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) one.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            else { wish = one; requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, PAGE_EAR); }
        }
    }

    @Override protected void onActivityResult(int asked, int how, Intent got) {
        if (asked != FILES || files == null) return;
        Uri[] all = null;
        if (how == RESULT_OK && got != null) {
            if (got.getClipData() != null) { all = new Uri[got.getClipData().getItemCount()]; for (int i = 0; i < all.length; i++) all[i] = got.getClipData().getItemAt(i).getUri(); }
            else if (got.getData() != null) all = new Uri[]{got.getData()};
            if (all != null) for (Uri one : all) if (!"content".equals(one.getScheme())) { all = null; break; }  // never a path into the app itself
        }
        files.onReceiveValue(all); files = null;
    }

    @Override public void onRequestPermissionsResult(int asked, String[] what, int[] given) {
        if (asked == EAR) { moveTaskToBack(true); return; }
        if (asked != PAGE_EAR || wish == null) return;
        if (given.length > 0 && given[0] == PackageManager.PERMISSION_GRANTED) wish.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE}); else wish.deny();
        wish = null;
    }

    private final DownloadListener saves = new DownloadListener() { public void onDownloadStart(String from, String agent, String about, String kind, long size) {
        if (!ours(from)) return;
        if ("/phone/app.apk".equals(Uri.parse(from).getPath()) || "/phone/app_before.apk".equals(Uri.parse(from).getPath())) { Renew.of(Start.this, from); return; }
        String name = URLUtil.guessFileName(from, about, kind);
        if (Road.of(Start.this).isUp()) { Save.of(Start.this, from, name, kind); return; }  // the downloads of the phone do not go through the tunnel
        try {
            DownloadManager.Request one = new DownloadManager.Request(Uri.parse(from)).setTitle(name).setMimeType(kind).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            String keys = CookieManager.getInstance().getCookie(from); if (keys != null) one.addRequestHeader("Cookie", keys);
            if (Build.VERSION.SDK_INT >= 29) one.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name); else one.setDestinationInExternalFilesDir(Start.this, Environment.DIRECTORY_DOWNLOADS, name);
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(one); Toast.makeText(Start.this, getString(R.string.saves, name), Toast.LENGTH_LONG).show();
        } catch (RuntimeException e) { Toast.makeText(Start.this, R.string.saves_not, Toast.LENGTH_LONG).show(); }
    } };

    // ---------------------------------------------------------------- nobody answers at home

    private LinearLayout nobodyThere() {
        int edge = (int) (28 * getResources().getDisplayMetrics().density);
        LinearLayout one = new LinearLayout(this); one.setOrientation(LinearLayout.VERTICAL); one.setGravity(Gravity.CENTER); one.setPadding(edge, edge, edge, edge); one.setVisibility(View.GONE);
        awaySaid = new TextView(this); TextView said = awaySaid; said.setText(R.string.away); said.setTextSize(18); said.setTextColor(Color.rgb(238, 238, 238)); said.setGravity(Gravity.CENTER); said.setPadding(0, 0, 0, edge); one.addView(said);
        again = new Button(this); again.setText(R.string.again); again.setAllCaps(false); one.addView(again);
        again.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { opens(); } });
        where = new Button(this); where.setText(R.string.where); where.setAllCaps(false); one.addView(where);
        where.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { startActivity(new Intent(Start.this, Setup.class)); } });
        return one;
    }
}
