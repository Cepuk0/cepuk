package de.cepuk.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.net.Uri;
import android.os.IBinder;
import android.provider.Settings;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** The lid over the film on the tablet of a child: a page of the house one can see through, and no press goes through it. */
public class Lid extends Service {
    private WindowManager on; private WindowManager.LayoutParams at; private WebView page;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent what, int flags, int number) {
        NotificationManager bar = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        bar.createNotificationChannel(new NotificationChannel("lid", getString(R.string.lid), NotificationManager.IMPORTANCE_LOW));
        PendingIntent off = PendingIntent.getService(this, 7, new Intent(this, Lid.class).setAction("off"), PendingIntent.FLAG_IMMUTABLE);
        startForeground(7, new Notification.Builder(this, "lid").setSmallIcon(R.drawable.sign).setContentTitle(getString(R.string.lid))
            .addAction(new Notification.Action.Builder(null, getString(R.string.lid_off), off).build()).build());
        String home = getSharedPreferences("cepuk", MODE_PRIVATE).getString("home", "");
        if (what == null || "off".equals(what.getAction()) || home.length() < 10 || !Settings.canDrawOverlays(this)) { stopSelf(); return START_NOT_STICKY; }
        if (page == null) covers(home);
        return START_NOT_STICKY;
    }

    private void covers(final String home) {
        on = (WindowManager) getSystemService(WINDOW_SERVICE);
        page = new WebView(this); page.setBackgroundColor(Color.TRANSPARENT);
        page.getSettings().setJavaScriptEnabled(true); page.getSettings().setDomStorageEnabled(true); page.getSettings().setMediaPlaybackRequiresUserGesture(false);
        page.getSettings().setAllowFileAccess(false); page.getSettings().setAllowContentAccess(false); page.getSettings().setTextZoom(100);
        page.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest one) {
                Uri to = one.getUrl();
                if ("cepuk".equals(to.getScheme()) && "lid".equals(to.getHost())) asks(String.valueOf(to.getPath()));
                return true;  // this window shows nothing but its one page
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest one, WebResourceError why) { if (one.isForMainFrame()) stopSelf(); }
        });
        at = new WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        on.addView(page, at); page.loadUrl(home + "/tvbox/kids/lid");
    }

    private void asks(String what) {
        if (what.equals("/off")) { stopSelf(); return; }
        if (page == null || !what.equals("/through") && !what.equals("/closed")) return;
        int no = WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, flags = what.equals("/through") ? at.flags | no : at.flags & ~no;
        if (flags != at.flags) { at.flags = flags; on.updateViewLayout(page, at); }
    }

    @Override public void onDestroy() { if (page != null) { on.removeView(page); page.destroy(); page = null; } stopForeground(true); }
}
