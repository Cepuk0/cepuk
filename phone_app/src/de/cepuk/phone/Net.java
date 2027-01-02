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
    interface Chosen { void device(String id, String name); void here(); void home(); void news(); void adds(String id); void gone(); }

    private static class Knot { boolean tv, hand, slate, first, own, safe; String id = "", name, word; int kind; boolean on, touch; float x, y, r; Knot(int kind, String name, String word) { this.kind = kind; this.name = name; this.word = word; } }
    private static final int PHONE = 0, HOME = 1, COMPUTER = 2;
    private static final int GLOW = Color.rgb(95, 220, 245), DIM = Color.rgb(74, 116, 128), OPEN = Color.rgb(255, 184, 92), SOFT = Color.rgb(154, 170, 177);
    private static final long GROWS = 620;

    private final WindowManager on; private final Context words; private final Chosen tell; private final float d; private final Drawable sign;
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG), fill = new Paint(Paint.ANTI_ALIAS_FLAG), text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private int fromX, fromY; private final String target;
    private final List<Knot> knots = new ArrayList<>(); private Boolean safe; private String way = "", news = ""; private final RectF newsAt = new RectF();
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
        JSONObject me = all.optJSONObject("me"); way = me == null ? "" : me.optString("way"); safe = me != null && me.has("safe") ? me.optBoolean("safe") || way.equals("tunnel") : null; away = false; knots.clear();
        Knot here = new Knot(PHONE, me == null || me.optString("name").isEmpty() ? android.os.Build.MODEL : me.optString("name"), words.getString(target.isEmpty() ? R.string.net_works : R.string.net_this)); here.on = here.touch = true; knots.add(here);
        Knot home = new Knot(HOME, "Cepuk", words.getString(R.string.net_home)); home.on = home.touch = true; knots.add(home);
        JSONArray some = all.optJSONArray("computers");
        for (int i = 0; some != null && i < some.length() && knots.size() < 7; i++) {
            JSONObject one = some.optJSONObject(i); boolean on = one.optBoolean("here"), it = one.optString("id").equals(target);
            Knot k = new Knot(COMPUTER, one.optString("name"), words.getString(it ? R.string.net_you : on ? R.string.net_on : R.string.net_off)); k.id = one.optString("id"); k.on = on; k.touch = on && fresh; k.tv = one.optString("kind").equals("tv"); k.hand = one.optString("kind").matches("tablet|phone"); k.slate = one.optString("kind").equals("tablet"); k.own = own() == null && one.optString("kind").equals("server"); k.safe = one.optBoolean("safe"); knots.add(k);
        }
        some = all.optJSONArray("offers");
        for (int i = 0; some != null && i < some.length() && knots.size() < 7; i++) {
            JSONObject one = some.optJSONObject(i); boolean on = one.optBoolean("here"); String kind = one.optString("kind");
            Knot k = new Knot(COMPUTER, one.optString("name"), words.getString(on ? R.string.net_first : R.string.net_off)); k.id = one.optString("id"); k.first = true; k.touch = on && fresh; k.hand = kind.equals("tablet") || kind.equals("phone"); k.slate = kind.equals("tablet"); k.own = own() == null && kind.equals("server"); k.safe = one.optBoolean("safe"); knots.add(k);
        }
        some = all.optJSONArray("phones");
        for (int i = 0; some != null && i < some.length() && knots.size() < 7; i++) {
            JSONObject one = some.optJSONObject(i); knots.add(new Knot(PHONE, one.optString("name"), words.getString(R.string.net_seen, new java.text.SimpleDateFormat("d.M.").format(one.optLong("seen") * 1000))));
        }
        lays(); invalidate();
    }
    void lost() { away = true; if (knots.isEmpty()) tells(new JSONObject(), false); away = true; for (Knot k : knots) if (k.kind != PHONE || k.id.length() > 0) k.touch = false; invalidate(); }

    /** This device near the round sign's end of the screen, the home in the middle, the others at the far end. The computer
     *  Cepuk lives on stands right beside Cepuk: the two are one place. */
    private void lays() {
        float w = getWidth(), h = getHeight(); if (w == 0 || knots.size() < 2) return;
        boolean flat = w > h, down = fromY < h / 2, right = fromX < w / 2; Knot own = own(); List<Knot> rest = new ArrayList<>();
        for (int i = 2; i < knots.size(); i++) if (knots.get(i) != own) rest.add(knots.get(i));
        for (int i = 0; i < 2; i++) { Knot k = knots.get(i); k.r = dp(k.kind == HOME ? 40 : 29); puts(k, i == 0 ? 0.18f : 0.44f, flat ? 0.46f : 0.5f, flat, right, down); }
        if (own != null) { own.r = dp(29); Knot home = knots.get(1); if (flat) { home.y = h * 0.3f; own.x = home.x; own.y = home.y + dp(132); } else { home.x = w * 0.5f - dp(58); own.x = w * 0.5f + dp(62); own.y = home.y; } }
        int n = rest.size();
        for (int i = 0; i < n; i++) {
            Knot k = rest.get(i); k.r = dp(29); int first = Math.min(n, 3); float far, side;
            if (i < 3) { far = first == 3 && i == 1 ? 0.74f : 0.70f; side = (i + 0.5f) / first; }
            else { far = 0.90f; side = (i - 2) / 3f; }  // between the columns of the first row, so that no line runs through a sign
            puts(k, far, flat ? 0.12f + 0.72f * side : side, flat, right, down);
        }
    }
    private void puts(Knot k, float far, float side, boolean flat, boolean right, boolean down) {
        if (flat) { k.x = getWidth() * (right ? far : 1 - far); k.y = getHeight() * side; } else { k.x = getWidth() * side; k.y = getHeight() * (down ? far : 1 - far); }
    }
    private Knot own() { for (Knot k : knots) if (k.own) return k; return null; }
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
            Knot own = own();
            if (own != null) {  // one place, one frame around both
                float e = dp(14), g = part(t, 0.5f, 0.8f); RectF both = new RectF(Math.min(home.x - home.r, own.x - own.r) - e, home.y - home.r - e, Math.max(home.x + home.r, own.x + own.r) + e, own.y + home.r + dp(48));
                fill.setColor(GLOW); fill.setAlpha((int) (20 * g)); c.drawRoundRect(both, dp(34), dp(34), fill); line.setPathEffect(null); line.setColor(GLOW); line.setAlpha((int) (90 * g)); line.setStrokeWidth(dp(1.2f)); c.drawRoundRect(both, dp(34), dp(34), line);
            }
            int first = away ? DIM : Boolean.FALSE.equals(safe) ? OPEN : GLOW;
            draws(c, thread(here.x, here.y, home.x, home.y, own != null), part(t, 0.3f, 0.6f), first, far ? 2.6f : 1.6f, away, far && !away, now);
            for (int i = 2; i < knots.size(); i++) {
                Knot k = knots.get(i); boolean it = far && k.id.equals(target); int colour = away || !k.on && !k.first || k.first && !k.touch ? DIM : k.safe || !knows() ? GLOW : OPEN;
                draws(c, thread(home.x, home.y, k.x, k.y, k != own), part(t, 0.55f, 0.95f), colour, it ? 2.6f : 1.4f, colour == DIM || k.first, it && !away, now);
            }
            float[] when = {0.25f, 0.5f, 0.8f};
            for (int i = 0; i < knots.size(); i++) knot(c, knots.get(i), part(t, when[Math.min(i, 2)], Math.min(1, when[Math.min(i, 2)] + 0.25f)), i == 0 && !far || far && knots.get(i).id.equals(target));
            if (t >= 1 && !flat()) {
                String said = away ? words.getString(R.string.net_lost) : way.equals("tunnel") ? words.getString(R.string.net_tunnel) : way.equals("home") ? words.getString(Boolean.TRUE.equals(safe) ? R.string.net_house_safe : R.string.net_house) : "";
                int tint = away ? Color.rgb(255, 179, 179) : Color.rgb(191, 238, 250); float middle = (here.y + home.y) / 2;
                if (own() == null) { text.setTextAlign(Paint.Align.LEFT); write(c, said, here.x + dp(18), middle + dp(5), 13, tint, false); }
                else {  // the line leans to the left: the words stand beside its lock, one under the other
                    text.setTextAlign(Paint.Align.RIGHT); String[] said2 = said.split(", "); float x = (here.x + home.x) / 2 - dp(26);
                    for (int n = 0; n < said2.length; n++) write(c, said2[n], x, middle + dp(said2.length == 1 ? 5 : -3 + 17 * n), 13, tint, false);
                }
                text.setTextAlign(Paint.Align.CENTER);
            }
        }
        if (t >= 1 && !away && knows()) {
            boolean all = !Boolean.FALSE.equals(safe);
            if (!flat()) { Knot a = knots.get(0), b = knots.get(1); lock(c, (a.x + b.x) / 2 - dp(own() == null ? 0 : 6), (a.y + b.y) / 2, !Boolean.FALSE.equals(safe)); }
            for (int i = 2; i < knots.size(); i++) { Knot k2 = knots.get(i); if (!k2.on && !(k2.first && k2.touch)) continue; all &= k2.safe; lock(c, k2.x + k2.r * 0.92f, k2.y - k2.r * 0.92f, k2.safe); }
            write(c, words.getString(all ? R.string.net_all_safe : R.string.net_some_open), getWidth() / 2f, dp(58), 13, all ? GLOW : OPEN, false);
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
            if (k.kind == PHONE || k.hand) { float half = k.slate ? 12 : 8; c.drawRoundRect(new RectF(k.x - half * u, k.y - 14 * u, k.x + half * u, k.y + 14 * u), 3 * u, 3 * u, line); c.drawLine(k.x - 2 * u, k.y + 10 * u, k.x + 2 * u, k.y + 10 * u, line); }
            else if (k.own) {  // a screen and beside it the cabinet with its lamps: a server, not just a computer
                c.drawRoundRect(new RectF(k.x - 18 * u, k.y - 9 * u, k.x + 2 * u, k.y + 5 * u), 2 * u, 2 * u, line); c.drawLine(k.x - 12 * u, k.y + 11 * u, k.x - 4 * u, k.y + 11 * u, line); c.drawLine(k.x - 8 * u, k.y + 5 * u, k.x - 8 * u, k.y + 11 * u, line);
                fill.setColor(line.getColor()); fill.setAlpha(line.getAlpha());
                for (int n = 0; n < 3; n++) { float top = k.y + (-13 + 9 * n) * u; c.drawRoundRect(new RectF(k.x + 6 * u, top, k.x + 18 * u, top + 7 * u), 1.5f * u, 1.5f * u, line); c.drawCircle(k.x + 9.5f * u, top + 3.5f * u, 1.3f * u, fill); }
            }
            else if (k.tv) { c.drawRoundRect(new RectF(k.x - 16 * u, k.y - 12 * u, k.x + 16 * u, k.y + 7 * u), 2 * u, 2 * u, line); c.drawLine(k.x - 6 * u, k.y + 12 * u, k.x + 6 * u, k.y + 12 * u, line); c.drawLine(k.x, k.y + 7 * u, k.x, k.y + 12 * u, line); }
            else { c.drawRoundRect(new RectF(k.x - 12 * u, k.y - 11 * u, k.x + 12 * u, k.y + 6 * u), 2 * u, 2 * u, line); c.drawLine(k.x - 16 * u, k.y + 11 * u, k.x + 16 * u, k.y + 11 * u, line); }
        }
        if (grown >= 1) { write(c, shorter(k.name, k.kind == HOME ? 40 : 15), k.x, k.y + k.r + dp(20), 14, Color.WHITE, true); write(c, k.word, k.x, k.y + k.r + dp(37), 12.5f, lit ? GLOW : SOFT, false); }
    }
    /** An older home does not say which way is encrypted; then nothing is claimed. */
    private boolean knows() { return safe != null; }
    private void lock(Canvas c, float x, float y, boolean shut) {
        int colour = shut ? GLOW : OPEN; float u = dp(1); line.setPathEffect(null); fill.setColor(Color.rgb(8, 18, 23)); c.drawCircle(x, y, 11 * u, fill);
        line.setColor(colour); line.setAlpha(255); line.setStrokeWidth(1.3f * u); c.drawCircle(x, y, 11 * u, line); fill.setColor(colour); c.drawRoundRect(new RectF(x - 4.5f * u, y - 0.5f * u, x + 4.5f * u, y + 6 * u), 1.4f * u, 1.4f * u, fill);
        line.setStrokeWidth(1.5f * u); float turn = shut ? 0 : 3.4f * u; c.drawArc(new RectF(x - 3 * u + turn, y - 6 * u, x + 3 * u + turn, y + 1 * u), 180, 180, false, line);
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
        if (near.first) tell.adds(near.id); else if (near.kind == COMPUTER) tell.device(near.id, near.name); else if (near.kind == HOME) tell.home(); else tell.here();
        return true;
    }
    @Override public boolean dispatchKeyEvent(KeyEvent e) { if (e.getKeyCode() == KeyEvent.KEYCODE_BACK) { if (e.getAction() == KeyEvent.ACTION_UP) close(); return true; } return super.dispatchKeyEvent(e); }
}
