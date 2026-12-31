package de.cepuk.phone;

import android.app.Activity;
import android.content.ContentValues;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.CookieManager;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Saves a file from home into the downloads by the way of this app itself. */
class Save {
    static void of(final Activity on, final String from, final String name, final String kind) {
        final String keys = CookieManager.getInstance().getCookie(from);
        Toast.makeText(on, on.getString(R.string.saves, name), Toast.LENGTH_LONG).show();
        new Thread(new Runnable() { public void run() {
            boolean well = false; HttpURLConnection line = null; Uri at = null;
            try {
                line = (HttpURLConnection) new URL(from).openConnection(); line.setInstanceFollowRedirects(false); line.setConnectTimeout(8000); line.setReadTimeout(60000); if (keys != null) line.setRequestProperty("Cookie", keys);
                if (line.getResponseCode() != 200) throw new Exception("" + line.getResponseCode());
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues about = new ContentValues(); about.put(MediaStore.Downloads.DISPLAY_NAME, name); about.put(MediaStore.Downloads.MIME_TYPE, kind); about.put(MediaStore.Downloads.IS_PENDING, 1);
                    at = on.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, about);
                    try (InputStream in = line.getInputStream(); OutputStream out = on.getContentResolver().openOutputStream(at)) { copy(in, out); }
                    ContentValues ready = new ContentValues(); ready.put(MediaStore.Downloads.IS_PENDING, 0); on.getContentResolver().update(at, ready, null, null);
                } else try (InputStream in = line.getInputStream(); OutputStream out = new FileOutputStream(new File(on.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), new File(name).getName()))) { copy(in, out); }
                well = true;
            } catch (Exception e) { if (at != null) try { on.getContentResolver().delete(at, null, null); } catch (RuntimeException gone) { /* nothing is left of it */ } } finally { if (line != null) line.disconnect(); }
            final int said = well ? R.string.saved : R.string.saves_not;
            on.runOnUiThread(new Runnable() { public void run() { Toast.makeText(on, on.getString(said, name), Toast.LENGTH_LONG).show(); } });
        } }).start();
    }
    private static void copy(InputStream in, OutputStream out) throws Exception { byte[] some = new byte[65536]; for (int n; (n = in.read(some)) > 0; ) out.write(some, 0, n); }
}
