package de.cepuk.phone;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

/** The screen of another device over the whole phone, in a frame of light, without a window of the app. The round sign stays above it. */
class Far {
    interface Told { void closed(); void net(); }

    private final Context of; private final SharedPreferences kept; private final WindowManager on; private final Told tell;
    private final Handler screen = new Handler(Looper.getMainLooper());
    private FrameLayout all; private WebView page; private TextView waits; private String id = "", name = ""; private int turn;

    Far(Context of, Told tell) { this.of = of; this.tell = tell; on = (WindowManager) of.getSystemService(Context.WINDOW_SERVICE); kept = of.getSharedPreferences("cepuk", Context.MODE_PRIVATE); }

    String id() { return id; }
    String name() { return name; }
    boolean open() { return all != null; }

    @SuppressLint("SetJavaScriptEnabled")
    void open(String which, String called, String waiting, final String lost) {
        close(false); id = which; name = called; final int mine = ++turn; float d = of.getResources().getDisplayMetrics().density;
        all = new FrameLayout(of) { @Override public boolean dispatchKeyEvent(KeyEvent e) { if (e.getKeyCode() == KeyEvent.KEYCODE_BACK) { if (e.getAction() == KeyEvent.ACTION_UP) close(true); return true; } return super.dispatchKeyEvent(e); } };
        GradientDrawable frame = new GradientDrawable(); frame.setColor(Color.rgb(5, 10, 13)); frame.setCornerRadius(20 * d); frame.setStroke((int) (2 * d), Color.rgb(95, 220, 245)); all.setBackground(frame);
        waits = new TextView(of); waits.setText(waiting); waits.setTextColor(Color.rgb(216, 248, 255)); waits.setTextSize(17); waits.setGravity(Gravity.CENTER); waits.setPadding((int) (30 * d), 0, (int) (30 * d), 0); all.addView(waits, new FrameLayout.LayoutParams(-1, -1));
        page = new WebView(of); page.setBackgroundColor(Color.TRANSPARENT); page.setVisibility(View.INVISIBLE); page.getSettings().setJavaScriptEnabled(true); page.getSettings().setDomStorageEnabled(true); page.getSettings().setAllowFileAccess(false); page.getSettings().setTextZoom(100);
        page.getSettings().setUserAgentString(page.getSettings().getUserAgentString() + " CepukApp/" + Setup.name(of));
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest one) {
                String to = String.valueOf(one.getUrl()); if (to.equals("cepuk://net")) tell.net(); else if (to.equals("cepuk://near")) close(true); else if (to.equals("cepuk://lock") && mine == turn) asks();
                return true;  // this window shows one page and leads nowhere else
            }
            @Override public void onPageFinished(WebView v, String to) { if (mine == turn && page != null && !broken) { page.setVisibility(View.VISIBLE); waits.setText(""); all.setBackgroundColor(Color.BLACK); } }
            private boolean broken;
            @Override public void onReceivedError(WebView v, WebResourceRequest one, WebResourceError e) { if (one.isForMainFrame()) { broken = true; if (mine == turn && waits != null) { page.setVisibility(View.INVISIBLE); waits.setText(lost); } } }
        });
        all.addView(page, new FrameLayout.LayoutParams(-1, -1));
        // the keyboard pushes the picture up instead of lying on it
        all.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() { public WindowInsets onApplyWindowInsets(View v, WindowInsets in) { v.setPadding(in.getSystemWindowInsetLeft(), in.getSystemWindowInsetTop(), in.getSystemWindowInsetRight(), in.getSystemWindowInsetBottom()); return in.consumeSystemWindowInsets(); } });
        all.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        WindowManager.LayoutParams at = new WindowManager.LayoutParams(-1, -1, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_INSET_DECOR | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON, PixelFormat.TRANSLUCENT);
        at.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE; on.addView(all, at);
        final Road road = Road.of(of); road.hold(true);
        new Thread(new Runnable() { public void run() {
            final boolean there = road.open();
            screen.post(new Runnable() { public void run() {
                if (mine != turn || page == null) return;
                if (!there) { waits.setText(lost); return; }
                String home = kept.getString("home", ""), key = kept.getString("key", ""); if (!key.isEmpty()) CookieManager.getInstance().setCookie(home, key + "; Path=/; Max-Age=34560000; HttpOnly; SameSite=Lax");
                page.loadUrl(home + "/computers?screen=" + id);
            } });
        } }).start();
    }

    /** Android's question for the finger lies below this window, so the window steps aside for it. */
    private void asks() {
        final int mine = turn; all.setVisibility(View.GONE);
        Lock.tell = new Lock.Told() { public void lock(String how) {
            if (mine != turn || all == null) return;
            all.setVisibility(View.VISIBLE); page.evaluateJavascript("window.cepukLock && cepukLock('" + how.replaceAll("[^a-z]", "") + "')", null);
        } };
        of.startActivity(new android.content.Intent(of, Lock.class).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    void close(boolean tells) {
        if (all == null) return; turn++;
        try { on.removeView(all); } catch (IllegalArgumentException e) { /* gone already */ }
        // The page says goodbye by itself when it goes: the strip on the other computer disappears at once.
        final WebView old = page; old.evaluateJavascript("typeof stop === 'function' && stop(true)", null); screen.postDelayed(new Runnable() { public void run() { old.destroy(); } }, 700);
        all = null; page = null; waits = null; id = name = ""; Road.of(of).hold(false);
        if (tells) tell.closed();
    }
}
