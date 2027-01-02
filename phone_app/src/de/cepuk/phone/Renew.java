package de.cepuk.phone;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.provider.Settings;
import android.webkit.CookieManager;
import android.widget.ProgressBar;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** A newer version of this app, put on by the app itself: fetched from home, looked through, handed to Android. Nothing has to be searched for
    in the downloads. Android takes it only with the signature of the one that is here, and when anything goes wrong the one that is here stays. The person sees it
    come, may stop it at every step, and may have the version before back: Android takes no lower number over a higher one, so home keeps that
    version with a number of its own (app_before.apk). */
public class Renew extends BroadcastReceiver {
    private static final String DONE = "de.cepuk.phone.RENEWED";
    private static boolean busy; static String waits = "";  // the address, while the person allows the installing
    private static java.lang.ref.WeakReference<Activity> window = new java.lang.ref.WeakReference<>(null);

    static void of(final Activity on, final String from) {
        window = new java.lang.ref.WeakReference<>(on);
        if (!on.getPackageManager().canRequestPackageInstalls()) {
            waits = from;
            new AlertDialog.Builder(on, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(isBefore(from) ? R.string.renew_back : R.string.renew).setMessage(R.string.renew_may).setNegativeButton(R.string.close, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { waits = ""; } })
                .setOnCancelListener(new DialogInterface.OnCancelListener() { public void onCancel(DialogInterface d) { waits = ""; } })
                .setPositiveButton(R.string.renew_allow, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { try { on.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + on.getPackageName()))); } catch (RuntimeException e) { waits = ""; says(on, R.string.renew_not); } } }).show();
            return;
        }
        waits = "";
        if (busy) return;
        busy = true;
        final boolean before = isBefore(from); final String keys = CookieManager.getInstance().getCookie(from); final boolean[] left = {false};
        final ProgressBar bar = new ProgressBar(on, null, android.R.attr.progressBarStyleHorizontal); bar.setMax(100); bar.setIndeterminate(true); int edge = (int) (24 * on.getResources().getDisplayMetrics().density); bar.setPadding(edge, edge, edge, 0);
        final AlertDialog gets = asks(on).setTitle(before ? R.string.renew_back : R.string.renew).setMessage(R.string.renew_gets).setView(bar).setCancelable(false).setNegativeButton(R.string.renew_stop, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { left[0] = true; } }).show();
        new Thread(new Runnable() { public void run() {
            int wrong = R.string.renew_not; String name = ""; final File file = kept(on); HttpURLConnection line = null;
            try {
                line = (HttpURLConnection) new URL(from).openConnection(); line.setInstanceFollowRedirects(false); line.setConnectTimeout(8000); line.setReadTimeout(20000); if (keys != null) line.setRequestProperty("Cookie", keys);
                if (line.getResponseCode() != 200) throw new Exception("" + line.getResponseCode());
                final int whole = line.getContentLength(); int got = 0, told = -1; byte[] some = new byte[65536];
                try (InputStream in = line.getInputStream(); OutputStream out = new FileOutputStream(file)) {
                    for (int n; !left[0] && (n = in.read(some)) > 0; ) { out.write(some, 0, n); got += n; final int part = whole > 0 ? (int) (100L * got / whole) : -1; if (part > told) { told = part; on.runOnUiThread(new Runnable() { public void run() { bar.setIndeterminate(false); bar.setProgress(part); } }); } }
                }
                if (left[0]) wrong = R.string.renew_left;
                else {
                    PackageInfo new_ = on.getPackageManager().getPackageArchiveInfo(file.getPath(), 0);
                    if (new_ == null || !on.getPackageName().equals(new_.packageName)) throw new Exception("another app");
                    name = new_.versionName; wrong = new_.versionCode <= Setup.version(on) ? R.string.renew_same : 0;
                }
            } catch (Exception e) { android.util.Log.w("Cepuk", "renew: " + e); if (left[0]) wrong = R.string.renew_left; } finally { if (line != null) line.disconnect(); }
            final int said = wrong; final String its = name;
            on.runOnUiThread(new Runnable() { public void run() {
                if (!on.isDestroyed()) gets.dismiss();
                int now = left[0] ? R.string.renew_left : said;
                if (now != 0 || on.isDestroyed()) { file.delete(); busy = false; if (now != 0) says(on, now); return; }
                ready(on, file, its, before);
            } });
        } }, "renew").start();
    }

    private static boolean isBefore(String from) { return String.valueOf(Uri.parse(from).getPath()).endsWith("/app_before.apk"); }
    private static File kept(Context on) { return new File(on.getCacheDir(), "renew.apk"); }
    private static AlertDialog.Builder asks(Activity on) { return new AlertDialog.Builder(on, android.R.style.Theme_DeviceDefault_Dialog_Alert); }

    /** It lies here, and nothing is changed yet: the person says yes, or the file goes away and all stays as it was. */
    private static void ready(final Activity on, final File file, String name, final boolean before) {
        final DialogInterface.OnClickListener no = new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { file.delete(); busy = false; says(on, R.string.renew_left); } };
        asks(on).setTitle(on.getString(before ? R.string.renew_back_ready : R.string.renew_ready, name)).setMessage(on.getString(before ? R.string.renew_back_ask : R.string.renew_ask, Setup.name(on))).setCancelable(false).setNegativeButton(R.string.renew_stop, no)
            .setPositiveButton(before ? R.string.renew_back_yes : R.string.renew_yes, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) {
                on.getSharedPreferences("cepuk", Context.MODE_PRIVATE).edit().putBoolean("went_back", before).apply();
                new Thread(new Runnable() { public void run() {
                    try { puts(on, file); } catch (Exception e) { android.util.Log.w("Cepuk", "renew: " + e); busy = false; on.runOnUiThread(new Runnable() { public void run() { says(on, R.string.renew_not); } }); } finally { file.delete(); }
                } }, "renew").start();
            } }).show();
    }

    /** The first look after an update: it is in place, and the one before can be had back with one touch. */
    static void welcome(final Activity on, final SharedPreferences kept, final String home) {
        final int now = Setup.version(on), last = kept.getInt("ran", 0);
        if (now == last) return;
        boolean back = kept.getBoolean("went_back", false); kept.edit().putInt("ran", now).remove("went_back").apply();
        ((android.app.NotificationManager) on.getSystemService(Context.NOTIFICATION_SERVICE)).cancel(7);
        try { android.content.pm.PackageInfo me = on.getPackageManager().getPackageInfo(on.getPackageName(), 0); if (me.firstInstallTime == me.lastUpdateTime) return; }  // new on this phone, nothing was updated
        catch (android.content.pm.PackageManager.NameNotFoundException e) { return; }
        if (home.length() < 10 || !kept.getString("page", "/").equals("/")) return;  // just put on; or the tablet of a child, where no question may stand in the way
        AlertDialog.Builder one = asks(on).setTitle(on.getString(back ? R.string.renew_back_title : R.string.renew_done, Setup.name(on))).setMessage(back ? R.string.renew_back_done : R.string.renew_well).setPositiveButton(R.string.renew_fine, null);
        if (!back) one.setNegativeButton(R.string.renew_back, new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { of(on, home + "/phone/app_before.apk"); } });
        one.show();
    }

    /** What was fetched for an update is not needed any more: the file of this app itself, and what older versions put into the downloads of the
        phone. Android shows an app only its own files there, so nothing of anybody else can be meant. */
    private static void tidies(Context on) {
        kept(on).delete();
        try {
            android.app.DownloadManager all = (android.app.DownloadManager) on.getSystemService(Context.DOWNLOAD_SERVICE);
            try (Cursor one = all.query(new android.app.DownloadManager.Query())) { while (one != null && one.moveToNext()) if (isOurs(one.getString(one.getColumnIndexOrThrow(android.app.DownloadManager.COLUMN_TITLE)))) all.remove(one.getLong(one.getColumnIndexOrThrow(android.app.DownloadManager.COLUMN_ID))); }
        } catch (RuntimeException e) { android.util.Log.w("Cepuk", "tidies: " + e); }
        if (Build.VERSION.SDK_INT >= 29) try {
            Uri where = MediaStore.Downloads.EXTERNAL_CONTENT_URI;
            try (Cursor one = on.getContentResolver().query(where, new String[]{MediaStore.Downloads._ID, MediaStore.Downloads.DISPLAY_NAME}, MediaStore.Downloads.OWNER_PACKAGE_NAME + "=?", new String[]{on.getPackageName()}, null)) { while (one != null && one.moveToNext()) if (isOurs(one.getString(1))) on.getContentResolver().delete(android.content.ContentUris.withAppendedId(where, one.getLong(0)), null, null); }
        } catch (RuntimeException e) { android.util.Log.w("Cepuk", "tidies: " + e); }
    }
    private static boolean isOurs(String name) { return name != null && name.matches("(?i)cepuk(_before)?([ -]?\\(?\\d+\\)?)?\\.apk"); }

    private static void puts(Context on, File file) throws Exception {
        PackageInstaller all = on.getPackageManager().getPackageInstaller();
        for (PackageInstaller.SessionInfo old : all.getMySessions()) try { all.abandonSession(old.getSessionId()); } catch (RuntimeException e) { /* it is over already */ }
        PackageInstaller.SessionParams how = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL); how.setAppPackageName(on.getPackageName()); how.setSize(file.length());
        if (Build.VERSION.SDK_INT >= 31) how.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);  // a newer Android may renew an app of its own accord; else it asks
        int number = all.createSession(how);
        try (PackageInstaller.Session one = all.openSession(number)) {
            try (InputStream in = new FileInputStream(file); OutputStream out = one.openWrite("cepuk", 0, file.length())) { copy(in, out); one.fsync(out); }
            Intent back = new Intent(DONE).setClass(on, Renew.class);
            one.commit(PendingIntent.getBroadcast(on, number, back, PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0)).getIntentSender());
        }
    }

    /** What Android says: it wants to ask the person, it did not work, or (to the new version) that it is in place. */
    @Override public void onReceive(Context on, Intent got) {
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(got.getAction())) { tidies(on); back(on); return; }
        if (!DONE.equals(got.getAction())) return;
        int how = got.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE); Activity at = window.get();
        if (how == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent ask = got.getParcelableExtra(Intent.EXTRA_INTENT);
            if (ask != null) try { if (at != null) at.startActivity(ask); else on.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return; } catch (RuntimeException e) { /* told below */ }
        }
        busy = false;
        if (how != PackageInstaller.STATUS_SUCCESS) says(on, how == PackageInstaller.STATUS_FAILURE_ABORTED ? R.string.renew_left : R.string.renew_not);
    }

    /** Android closes an app it renews. The helper may open it again, else a note says that it is ready. */
    private static void back(Context on) {
        Intent open = new Intent(on, Start.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (Build.VERSION.SDK_INT < 29) { try { on.startActivity(open); return; } catch (RuntimeException e) { /* the note then */ } }
        android.app.NotificationManager notes = (android.app.NotificationManager) on.getSystemService(Context.NOTIFICATION_SERVICE);
        notes.createNotificationChannel(new android.app.NotificationChannel("renew", on.getString(R.string.renew), android.app.NotificationManager.IMPORTANCE_HIGH));
        notes.notify(7, new android.app.Notification.Builder(on, "renew").setSmallIcon(R.drawable.sign).setContentTitle(on.getString(R.string.renew_done, Setup.name(on))).setContentText(on.getString(R.string.renew_open)).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(on, 7, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE)).build());
    }

    private static void says(Context on, int what) { Toast.makeText(on, what, Toast.LENGTH_LONG).show(); }
    private static void copy(InputStream in, OutputStream out) throws Exception { byte[] some = new byte[65536]; for (int n; (n = in.read(some)) > 0; ) out.write(some, 0, n); }
}
