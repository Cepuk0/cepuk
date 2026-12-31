package de.cepuk.phone;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.CornerPathEffect;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PathMeasure;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** The net over the screen: from the round sign to the device it works on, from there home, from home to every other
 *  device. A touch on one connects. No window of the app is opened for it. */
class Net extends View {
    interface Chosen { void device(String id, String name); void here(); void home(); void news(); void gone(); }

    private static class Knot { String id = "", name, word; int kind; boolean on, touch; float x, y, r; Knot(int kind, String name, String word) { this.kind = kind; this.name = name; this.word = word; } }
    private static final int PHONE = 0, HOME = 1, COMPUTER = 2;
    private static final int GLOW = Color.rgb(95, 220, 245), DIM = Color.rgb(74, 116, 128), SOFT = Color.rgb(154, 170, 177);
    private static final long GROWS = 620;

    private final WindowManager on; private final Context words; private final Chosen tell; private final float d; private final Drawable sign;
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG), fill = new Paint(Paint.ANTI_ALIAS_FLAG), text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private int fromX, fromY; private final String target;
    private final List<Knot> knots = new ArrayList<>(); private String way = "", news = ""; private final RectF newsAt = new RectF();
    private long born; private boolean shown, away;

    /** target: the computer that is on the screen now, "" when the helper works on this phone. */
    Net(Context of, Context words, int fromX, int fromY, String target, String news, Chosen tell) {
        super(of); this.words = words; this.tell = tell; this.fromX = fromX; this.fromY = fromY; this.target = target; this.news = news;
        on = (WindowManager) of.getSystemService(Context.WINDOW_SERVICE); d = of.getResources().getDisplayMetrics().density; sign = of.getDrawable(R.drawable.sign);
        line.setStyle(Paint.Style.STROKE); line.setStrokeCap(Paint.Cap.ROUND); line.setStrokeJoin(Paint.Join.ROUND); text.setTextAlign(Paint.Align.CENTER);
        setFocusableInTouchMode(true); setContentDescription(words.getString(R.string.net));
    }

    void show() {
        WindowManager.LayoutParams at = new WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        born = SystemClock.uptimeMillis(); shown = true; on.addView(this, at); requestFocus();
    }
    boolean shown() { return shown; }
    void close() { if (!shown) return; shown = false; try { on.removeView(this); } catch (IllegalArgumentException e) { /* gone already */ } tell.gone(); }

    /** What the home knows; before the first answer the last known picture stands there. */
    void tells(JSONObject all, boolean fresh) {
        JSONObject me = all.optJSONObject("me"); way = me == null ? "" : me.optString("way"); away = false; knots.clear();
        Knot here = new Knot(PHONE, me == null || me.optString("name").isEmpty() ? android.os.Build.MODEL : me.optString("name"), words.getString(target.isEmpty() ? R.string.net_works : R.string.net_this)); here.on = here.touch = true; knots.add(here);
        Knot home = new Knot(HOME, "Cepuk", words.getString(R.string.net_home)); home.on = home.touch = true; knots.add(home);
        JSONArray some = all.optJSONArray("computers");
        for (int i = 0; some != null && i < some.length() && knots.size() < 7; i++) {
            JSONObject one = some.optJSONObject(i); boolean on = one.optBoolean("here"), it = one.optString("id").equals(target);
            Knot k = new Knot(COMPUTER, one.optString("name"), words.getString(it ? R.string.net_you : on ? R.string.net_on : R.string.net_off)); k.id = one.optString("id"); k.on = on; k.touch = on && fresh; knots.add(k);
        }
        some = all.optJSONArray("phones");
        for (int i = 0; some != null && i < some.length() && knots.size() < 7; i++) {
            JSONObject one = some.optJSONObject(i); knots.add(new Knot(PHONE, one.optString("name"), words.getString(R.string.net_seen, new java.text.SimpleDateFormat("d.M.").format(one.optLong("seen") * 1000))));
        }
        lays(); invalidate();
    }
    void lost() { away = true; if (knots.isEmpty()) tells(new JSONObject(), false); away = true; for (Knot k : knots) if (k.kind != PHONE || k.id.length() > 0) k.touch = false; invalidate(); }

    /** This device near the round sign's end of the screen, the home in the middle, the others at the far end. */
    private void lays() {
        float w = getWidth(), h = getHeight(); if (w == 0 || knots.size() < 2) return;
        boolean flat = w > h, down = fromY < h / 2; int rest = knots.size() - 2;
        for (int i = 0; i < knots.size(); i++) {
            Knot k = knots.get(i); k.r = dp(k.kind == HOME ? 40 : 29); float far = i == 0 ? 0.18f : i == 1 ? 0.44f : 0.70f, side = 0.5f;
            if (i > 1) { int n = i - 2, row = rest > 3 ? (n < 3 ? 3 : rest - 3) : rest; side = (n % 3 + 0.5f) / row; if (n >= 3) far = 0.88f; else if (row == 3 && n == 1) far = 0.74f; }
            if (flat) { boolean right = fromX < w / 2; k.x = w * (right ? far : 1 - far); k.y = h * (i < 2 ? 0.46f : 0.12f + 0.72f * side); }
            else { k.x = w * side; k.y = h * (down ? far : 1 - far); }
        }
    }
    @Override protected void onSizeChanged(int w, int h, int ow, int oh) { lays(); }
    /** Where the round sign stands on the glass; its own window counts from below the clock. */
    void from(int x, int y) { int[] mine = new int[2]; getLocationOnScreen(mine); fromX = x - mine[0]; fromY = y - mine[1]; lays(); invalidate(); }

    private float dp(float n) { return n * d; }
    private Path thread(float x1, float y1, float x2, float y2, boolean bent) {
        Path p = new Path(); p.moveTo(x1, y1);
        if (!bent) p.lineTo(x2, y2); else if (getWidth() > getHeight()) p.cubicTo((x1 + x2) / 2, y1, (x1 + x2) / 2, y2, x2, y2); else p.cubicTo(x1, (y1 + y2) / 2, x2, (y1 + y2) / 2, x2, y2);
        return p;
    }
    private void draws(Canvas c, Path whole, float grown, int colour, float wide, boolean dashed, boolean runs, long now) {
        PathMeasure m = new PathMeasure(whole, false); Path some = new Path(); some.moveTo(0, 0); some.rewind(); m.getSegment(0, m.getLength() * Math.max(0, Math.min(1, grown)), some, true);
        line.setPathEffect(null);
        if (!dashed) { line.setColor(colour); line.setAlpha(50); line.setStrokeWidth(dp(wide * 4)); c.drawPath(some, line); }
        line.setPathEffect(dashed ? new DashPathEffect(new float[]{dp(3), dp(7)}, 0) : null); line.setColor(colour); line.setAlpha(255); line.setStrokeWidth(dp(wide)); c.drawPath(some, line); line.setPathEffect(null);
        if (runs && grown >= 1) { float[] at = new float[2]; fill.setColor(Color.WHITE); for (int i = 0; i < 3; i++) { m.getPosTan(m.getLength() * ((now % 1800) / 1800f + i / 3f) % m.getLength(), at, null); c.drawCircle(at[0], at[1], dp(3), fill); } }
    }
    private static float part(float t, float from, float to) { return Math.max(0, Math.min(1, (t - from) / (to - from))); }

    @Override protected void onDraw(Canvas c) {
        long now = SystemClock.uptimeMillis(); float t = Math.min(1, (now - born) / (float) GROWS);
        c.drawColor(Color.argb((int) (218 * part(t, 0, 0.4f)), 5, 12, 16));
        if (knots.size() > 1) {
            Knot here = knots.get(0), home = knots.get(1); boolean far = !target.isEmpty();
            draws(c, thread(fromX, fromY, here.x, here.y, true), part(t, 0, 0.35f), GLOW, 2.2f, false, true, now);
            draws(c, thread(here.x, here.y, home.x, home.y, false), part(t, 0.3f, 0.6f), away ? DIM : GLOW, far ? 2.6f : 1.6f, away, far && !away, now);
            for (int i = 2; i < knots.size(); i++) { Knot k = knots.get(i); boolean it = far && k.id.equals(target); draws(c, thread(home.x, home.y, k.x, k.y, true), part(t, 0.55f, 0.95f), k.on && !away ? GLOW : DIM, it ? 2.6f : 1.4f, !k.on || away, it && !away, now); }
            float[] when = {0.25f, 0.5f, 0.8f};
            for (int i = 0; i < knots.size(); i++) knot(c, knots.get(i), part(t, when[Math.min(i, 2)], Math.min(1, when[Math.min(i, 2)] + 0.25f)), i == 0 && !far || far && knots.get(i).id.equals(target));
            if (t >= 1 && !flat()) {
                String said = away ? words.getString(R.string.net_lost) : way.equals("tunnel") ? words.getString(R.string.net_tunnel) : way.equals("home") ? words.getString(R.string.net_house) : "";
                text.setTextAlign(Paint.Align.LEFT); write(c, said, here.x + dp(14), (here.y + home.y) / 2 + dp(fromY < getHeight() / 2 ? 22 : -4), 13, away ? Color.rgb(255, 179, 179) : Color.rgb(191, 238, 250), false); text.setTextAlign(Paint.Align.CENTER);
            }
        }
        // the round sign itself lies in its own window above; its glow is drawn here
        fill.setColor(GLOW); fill.setAlpha(46); c.drawCircle(fromX, fromY, dp(38), fill);
        if (!news.isEmpty() && t >= 1) {
            text.setTextSize(dp(15)); float half = text.measureText(news) / 2 + dp(20), y = getHeight() - dp(76); newsAt.set(getWidth() / 2f - half, y - dp(22), getWidth() / 2f + half, y + dp(22));
            fill.setColor(Color.rgb(17, 48, 58)); c.drawRoundRect(newsAt, dp(22), dp(22), fill); line.setColor(GLOW); line.setStrokeWidth(dp(1.6f)); c.drawRoundRect(newsAt, dp(22), dp(22), line); write(c, news, getWidth() / 2f, y + dp(5), 15, Color.rgb(216, 248, 255), true);
        }
        if (shown) postInvalidateDelayed(t < 1 || !target.isEmpty() ? 16 : 33);
    }
    private boolean flat() { return getWidth() > getHeight(); }

    private void knot(Canvas c, Knot k, float grown, boolean lit) {
        if (grown <= 0) return; float r = k.r * (grown < 1 ? grown * (1.25f - 0.25f * grown) : 1);
        if (k.kind == HOME) { fill.setColor(GLOW); fill.setAlpha(36); c.drawCircle(k.x, k.y, r * 1.22f, fill); sign.setBounds((int) (k.x - r), (int) (k.y - r), (int) (k.x + r), (int) (k.y + r)); sign.draw(c); }
        else {
            RectF box = new RectF(k.x - r, k.y - r, k.x + r, k.y + r); int edge = k.on && !(away && k.id.length() > 0) ? GLOW : DIM;
            if (lit) { line.setColor(GLOW); line.setAlpha(70); line.setStrokeWidth(dp(8)); c.drawRoundRect(box, dp(17), dp(17), line); }
            fill.setColor(lit ? Color.rgb(20, 80, 95) : Color.rgb(14, 28, 35)); c.drawRoundRect(box, dp(17), dp(17), fill); line.setColor(edge); line.setAlpha(255); line.setStrokeWidth(dp(1.7f)); c.drawRoundRect(box, dp(17), dp(17), line);
            line.setColor(edge == GLOW ? Color.rgb(216, 248, 255) : SOFT); float u = r / 29;
            if (k.kind == PHONE) { c.drawRoundRect(new RectF(k.x - 8 * u, k.y - 14 * u, k.x + 8 * u, k.y + 14 * u), 3 * u, 3 * u, line); c.drawLine(k.x - 2 * u, k.y + 10 * u, k.x + 2 * u, k.y + 10 * u, line); }
            else { c.drawRoundRect(new RectF(k.x - 12 * u, k.y - 11 * u, k.x + 12 * u, k.y + 6 * u), 2 * u, 2 * u, line); c.drawLine(k.x - 16 * u, k.y + 11 * u, k.x + 16 * u, k.y + 11 * u, line); }
        }
        if (grown >= 1) { write(c, shorter(k.name, k.kind == HOME ? 40 : 15), k.x, k.y + k.r + dp(20), 14, Color.WHITE, true); write(c, k.word, k.x, k.y + k.r + dp(37), 12.5f, lit ? GLOW : SOFT, false); }
    }
    private static String shorter(String s, int most) { return s.length() > most ? s.substring(0, most - 1) + "…" : s; }
    private void write(Canvas c, String s, float x, float y, float size, int colour, boolean fat) { text.setTextSize(dp(size)); text.setColor(colour); text.setFakeBoldText(fat); text.setShadowLayer(dp(3), 0, 0, Color.BLACK); c.drawText(s, x, y, text); }

    private float downX, downY;
    @Override public boolean onTouchEvent(MotionEvent e) {
        if (e.getAction() == MotionEvent.ACTION_DOWN) { downX = e.getX(); downY = e.getY(); }
        if (e.getAction() != MotionEvent.ACTION_UP || Math.hypot(e.getX() - downX, e.getY() - downY) > dp(24)) return true;
        if (!news.isEmpty() && newsAt.contains(downX, downY)) { close(); tell.news(); return true; }
        Knot near = null; double best = dp(58);
        for (Knot k : knots) { double far = Math.hypot(k.x - downX, k.y - downY); if (far < best) { best = far; near = k; } }
        if (near != null && !near.touch) return true;  // nothing to connect with: the net stays
        close();
        if (near == null) return true;
        if (near.kind == COMPUTER) tell.device(near.id, near.name); else if (near.kind == HOME) tell.home(); else tell.here();
        return true;
    }
    @Override public boolean dispatchKeyEvent(KeyEvent e) { if (e.getKeyCode() == KeyEvent.KEYCODE_BACK) { if (e.getAction() == KeyEvent.ACTION_UP) close(); return true; } return super.dispatchKeyEvent(e); }
}
