package de.cepuk.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.text.method.ScrollingMovementMethod;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The circle over every app and the slightly see-through card beside it. It only shows and tells what was touched. */
class Card {
    private long twice = -1000;  // when the last two quick touches ended; kept here, for the round sign is made anew over the net
    interface Touched { void writes(); void pen(); void wrote(String words); void answer(String words); void stop(); void microphone(); void voice(); void adds(); void opened(); void closed(); void map(); void chat(); }

    static final int BUSY = 0, YES_NO = 1, BY_HAND = 2, WRITE = 3, END = 4;
    private static final int LETTERS_A_TICK = 3, TICK = 28;

    private final Context of; private final WindowManager on; private final Touched tell; private final SharedPreferences kept;
    private final Handler screen = new Handler(Looper.getMainLooper());
    private final float d;
    private ImageView circle; private WindowManager.LayoutParams circleAt;
    private LinearLayout card, row; private WindowManager.LayoutParams cardAt; private TextView said; private EditText line; private ImageView ear, mouth;
    private String whole = ""; private int shown, how = -1; private boolean top;
    private Context words; private ImageView lines; private LinearLayout box;

    // How the words are read: by the voice, or at the pace of quiet reading. A finger on them stops the moving.
    private static final int A_SECOND = 15, FOR_THE_VOICE = 5000;
    private float at; private long tick, since; private boolean byHand, voiced; private int from, to, takes; private long began;

    Card(Context of, Touched tell) {
        this.of = of; this.tell = tell; words = of; on = (WindowManager) of.getSystemService(Context.WINDOW_SERVICE); d = of.getResources().getDisplayMetrics().density;
        kept = of.getSharedPreferences("cepuk", Context.MODE_PRIVATE);
    }

    private int dp(float n) { return (int) (n * d); }
    private int wide() { return of.getResources().getDisplayMetrics().widthPixels; }
    private int high() { return of.getResources().getDisplayMetrics().heightPixels; }
    boolean open() { return card != null; }
    boolean circleShown() { return circle != null; }

    // ---------------------------------------------------------------- the circle

    void showCircle() {
        if (circle != null) return;
        circle = new ImageView(of); face(); circle.setAlpha(0.85f); circle.setContentDescription("Cepuk");
        int size = dp(54);
        circleAt = new WindowManager.LayoutParams(size, size, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS, PixelFormat.TRANSLUCENT);
        circleAt.gravity = Gravity.TOP | Gravity.LEFT;
        circleAt.x = kept.getBoolean("left", false) ? dp(4) : wide() - size - dp(4); circleAt.y = Math.max(dp(30), Math.min(kept.getInt("height", high() / 3), high() - size - dp(60)));
        final int slop = ViewConfiguration.get(of).getScaledTouchSlop();
        circle.setOnTouchListener(new View.OnTouchListener() {
            private final Runnable held = new Runnable() { public void run() { if (circle != null) { circle.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); circle.setAlpha(0.35f); circle.setScaleX(0.7f); circle.setScaleY(0.7f); } } };
            private float x, y; private int fromX, fromY; private boolean moved; private long down, last = -1000;
            private final Runnable opens = new Runnable() { public void run() { if (circle != null && !open()) { circle.performClick(); tell.opened(); } } };
            public boolean onTouch(View v, MotionEvent e) {
                if (e.getAction() == MotionEvent.ACTION_DOWN) { x = e.getRawX(); y = e.getRawY(); fromX = circleAt.x; fromY = circleAt.y; moved = false; down = e.getEventTime(); screen.postDelayed(held, 700); return true; }
                float dx = e.getRawX() - x, dy = e.getRawY() - y;
                if (e.getAction() == MotionEvent.ACTION_MOVE) {
                    if (!moved && Math.abs(dx) + Math.abs(dy) > slop && e.getEventTime() - down < 700) { moved = true; screen.removeCallbacks(held); showBin(); }
                    if (moved) { bin.setAlpha(overBin(e) ? 1f : 0.6f); bin.setScaleX(overBin(e) ? 1f : 0.78f); bin.setScaleY(overBin(e) ? 1f : 0.78f); circleAt.x = fromX + (int) dx; circleAt.y = Math.max(dp(24), Math.min(fromY + (int) dy, high() - circleAt.height)); update(circle, circleAt); }
                    return true;
                }
                if (e.getAction() == MotionEvent.ACTION_CANCEL) { screen.removeCallbacks(held); dropBin(); v.setAlpha(0.85f); v.setScaleX(1); v.setScaleY(1); }
                if (e.getAction() == MotionEvent.ACTION_UP) {
                    screen.removeCallbacks(held); boolean away = moved && overBin(e); dropBin();
                    if (away) { close(); hideCircle(); }
                    else if (moved) {
                        circleAt.y = Math.min(circleAt.y, high() - dp(100));
                        boolean left = circleAt.x + circleAt.width / 2 < wide() / 2; circleAt.x = left ? dp(4) : wide() - circleAt.width - dp(4);
                        update(circle, circleAt); kept.edit().putBoolean("left", left).putInt("height", circleAt.y).apply(); place();
                    } else if (e.getEventTime() - down > 700) { close(); hideCircle(); }  // held long: gone until the app is opened again
                    else if (down - twice < 600) { twice = -1000; tell.chat(); }  // a third touch: the whole app, over the net that has just opened, so that two touches never wait
                    else if (down - last < 330) { last = -1000; twice = e.getEventTime(); screen.removeCallbacks(opens); if (open() && (how == WRITE || how == END)) close(); tell.map(); }  // twice, quickly: the map of the devices
                    else { last = e.getEventTime(); if (open()) { if (how == WRITE || how == END) close(); } else screen.postDelayed(opens, 340); }
                }
                return true;
            }
        });
        on.addView(circle, circleAt);
    }

    /** While the circle is moved a cross stands below: let go there, it is gone until the app is opened again. */
    private ImageView bin;
    private void showBin() {
        dropBin(); bin = new ImageView(of); bin.setImageResource(R.drawable.close); bin.setPadding(dp(18), dp(18), dp(18), dp(18)); bin.setColorFilter(Color.WHITE);
        GradientDrawable back = new GradientDrawable(); back.setShape(GradientDrawable.OVAL); back.setColor(Color.rgb(226, 74, 66)); bin.setBackground(back);
        WindowManager.LayoutParams at = new WindowManager.LayoutParams(dp(76), dp(76), WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS, PixelFormat.TRANSLUCENT);
        at.gravity = Gravity.TOP | Gravity.LEFT; at.x = wide() / 2 - dp(38); at.y = high() - dp(138); on.addView(bin, at);
    }
    private void dropBin() { drop(bin); bin = null; }
    private boolean overBin(MotionEvent e) { if (bin == null) return false; WindowManager.LayoutParams at = (WindowManager.LayoutParams) bin.getLayoutParams(); return Math.hypot(e.getRawX() - at.x - dp(38), e.getRawY() - at.y - dp(38)) < dp(84); }

    /** Something new waits: a small light on the round sign. */
    private boolean news;
    void news(boolean there) { news = there; if (circle != null) face(); }
    private void face() {
        android.graphics.drawable.Drawable sign = of.getDrawable(R.drawable.sign); if (!news) { circle.setImageDrawable(sign); return; }
        GradientDrawable dot = new GradientDrawable(); dot.setShape(GradientDrawable.OVAL); dot.setColor(Color.rgb(255, 176, 66)); dot.setStroke(dp(2), Color.rgb(5, 12, 16));
        android.graphics.drawable.LayerDrawable both = new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[]{sign, dot});
        both.setLayerGravity(1, Gravity.TOP | Gravity.RIGHT); both.setLayerSize(1, dp(15), dp(15)); circle.setImageDrawable(both);
    }
    /** The phone was turned: everything takes the measure of the new screen. Words that were being written stay. */
    void turned() {
        if (circle != null) { dropBin(); circleAt.x = kept.getBoolean("left", false) ? dp(4) : wide() - circleAt.width - dp(4); circleAt.y = Math.max(dp(30), Math.min(kept.getInt("height", high() / 3), high() - circleAt.height - dp(60))); update(circle, circleAt); }
        if (card != null) { cardAt.width = span(); cardAt.x = left(); cardAt.y = under(); update(card, cardAt); fit(); screen.postDelayed(new Runnable() { public void run() { if (card != null) { fit(); place(); } } }, 350); }
    }
    /** Windows opened later lie above the older ones: the sign goes up again. */
    void raise() { if (circle != null) { hideCircle(); showCircle(); } if (card != null) { drop(card); on.addView(card, cardAt); } }
    int circleX() { return at(0); }
    int circleY() { return at(1); }
    private int at(int which) { if (circle == null) return which == 0 ? wide() / 2 : high() / 3; int[] all = new int[2]; circle.getLocationOnScreen(all); return all[which] + circleAt.width / 2; }

    void hideCircle() { drop(circle); circle = null; }
    private void update(View one, WindowManager.LayoutParams at) { if (one != null) try { on.updateViewLayout(one, at); } catch (IllegalArgumentException e) { /* gone already */ } }
    private void drop(View one) { if (one != null) try { on.removeView(one); } catch (IllegalArgumentException e) { /* gone already */ } }

    private final Runnable breathe = new Runnable() { public void run() {
        if (circle == null || how != BUSY) { if (circle != null) circle.animate().scaleX(1).scaleY(1).setDuration(200); return; }
        circle.animate().scaleX(circle.getScaleX() > 0.95f ? 0.86f : 1).scaleY(circle.getScaleY() > 0.95f ? 0.86f : 1).setDuration(550); screen.postDelayed(this, 600);
    } };

    // ---------------------------------------------------------------- the card

    /** The words are written out letter by letter; what stands there already stays when they only grow. */
    void show(String words, int kind) {
        boolean anew = card == null || kind != how;
        int before = how; how = kind;
        if (anew) build();
        if (!words.startsWith(whole) || whole.isEmpty() || shown > words.length()) { shown = kind == BUSY || words.length() < 2 ? words.length() : 0; fromTheBeginning(); }
        if (before == BUSY && kind != BUSY) since = SystemClock.uptimeMillis();
        whole = words; said.setText(whole.substring(0, Math.min(shown, whole.length()))); screen.removeCallbacks(write); screen.post(write); screen.removeCallbacks(read); screen.post(read);
        if (kind == BUSY && before != BUSY) { screen.removeCallbacks(breathe); screen.post(breathe); }
    }

    private final Runnable write = new Runnable() { public void run() {
        if (said == null || shown >= whole.length()) { fit(); return; }
        shown = Math.min(whole.length(), shown + Math.max(LETTERS_A_TICK, (whole.length() - shown) / 40));
        if (shown < whole.length() && Character.isLowSurrogate(whole.charAt(shown))) shown++;
        said.setText(whole.substring(0, shown));
        fit(); screen.postDelayed(this, TICK);
    } };

    private void fromTheBeginning() { at = 0; byHand = voiced = false; tick = since = SystemClock.uptimeMillis(); if (said != null) said.scrollTo(0, 0); }

    /** The voice says the letters first..last of the words now, and needs so long for it. */
    void reads(String words, int first, int last, int ms) { if (!words.equals(whole)) return; voiced = true; from = first; to = last; takes = Math.max(1, ms); began = SystemClock.uptimeMillis(); }
    void readsAlone() { voiced = false; since = 0; tick = SystemClock.uptimeMillis(); }

    /** The line that is being read stays in sight, what was read moves up. */
    private final Runnable read = new Runnable() { public void run() {
        if (said == null) return;
        long now = SystemClock.uptimeMillis(); float passed = Math.min(200, now - tick) / 1000f; tick = now;
        if (voiced) at = from + (to - from) * Math.min(1f, (now - began) / (float) takes);
        else if (!voiceOn() || how != BUSY && now - since > FOR_THE_VOICE) at += A_SECOND * passed;
        at = Math.min(at, Math.max(0, said.length() - 1));
        android.text.Layout all = said.getLayout();
        if (all != null && !byHand && said.length() > 0) {
            int one = all.getLineForOffset((int) at), over = Math.max(0, all.getHeight() - room());
            int goal = single() ? all.getLineTop(one) : Math.min(over, all.getLineTop(all.getLineForVertical(Math.max(0, all.getLineBottom(one) - room() * 2 / 3)))), here = said.getScrollY();
            if (goal != here) said.scrollTo(0, Math.abs(goal - here) < 3 ? goal : here + (goal - here) / 3);
        }
        screen.postDelayed(this, 40);
    } };
    private int room() { return said.getHeight() - said.getPaddingTop() - said.getPaddingBottom(); }

    /** Only one line of each: what is read and what is written. A question is always to be seen as a whole. */
    private boolean single() { return kept.getBoolean("single", false) && how != YES_NO && how != BY_HAND && !(how == WRITE && whole.equals(question)); }
    private String question = "";
    void isAsked(String words) { question = words; }

    /** Not more than half of the screen. The words of the person get their room first, one line of the answer always stays. */
    private void fit() {
        if (said == null) return;
        if (single()) { said.setLines(1); if (line != null) line.setMaxLines(1); place(); return; }
        int one = said.getLineHeight() + dp(4), left = (int) (high() * (top ? 0.42f : 0.5f)) - dp(20) - dp(46);  // while writing the keyboard needs the lower half
        if (line != null) {
            left -= dp(34);
            line.setMaxHeight(Math.max(dp(24), left - one));
            left -= Math.max(dp(24), Math.min(line.getHeight(), left - one));
        }
        said.setMinLines(1); said.setMaxHeight(Math.max(1, left / said.getLineHeight()) * said.getLineHeight()); place();
    }

    private void build() {
        String typed = line == null ? "" : line.getText().toString(); boolean hadFocus = line != null && line.hasFocus();
        drop(card); line = null; ear = null; mouth = null; recording = false;
        card = new LinearLayout(of); card.setOrientation(LinearLayout.VERTICAL); card.setPadding(dp(16), dp(how == BUSY ? 4 : 12), dp(how == BUSY ? 6 : 12), dp(how == BUSY ? 4 : 8));
        GradientDrawable look = new GradientDrawable(); look.setColor(Color.argb(236, 14, 20, 28)); look.setCornerRadius(dp(18)); look.setStroke(dp(1), Color.argb(170, 92, 200, 232)); card.setBackground(look);
        said = new TextView(of); said.setTextColor(Color.rgb(241, 245, 246)); said.setTextSize(16); said.setLineSpacing(dp(2), 1); said.setMovementMethod(new ScrollingMovementMethod());
        said.setOnTouchListener(new View.OnTouchListener() { public boolean onTouch(View v, MotionEvent e) { if (e.getAction() == MotionEvent.ACTION_MOVE) byHand = true; return false; } });
        if (how != BUSY) card.addView(said);
        if (how == WRITE) {
            line = new EditText(of); line.setTextColor(Color.WHITE); line.setHintTextColor(Color.rgb(127, 146, 154)); line.setHint(words.getString(R.string.write)); line.setTextSize(16); line.setText(typed); line.setSelection(typed.length());
            line.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES | InputType.TYPE_TEXT_FLAG_AUTO_CORRECT); line.setImeOptions(EditorInfo.IME_ACTION_SEND | EditorInfo.IME_FLAG_NO_EXTRACT_UI); line.setHorizontallyScrolling(false);
            line.setPadding(0, 0, 0, 0); line.setBackground(null); box = new LinearLayout(of); box.setPadding(dp(14), dp(4), dp(4), dp(4)); box.setGravity(Gravity.BOTTOM); box.setBaselineAligned(false); line.setIncludeFontPadding(false);
            LinearLayout.LayoutParams wide = new LinearLayout.LayoutParams(0, -2, 1); wide.setMargins(0, dp(9), dp(8), dp(9)); box.addView(line, wide); frame(false);
            ear = new ImageView(of); ear.setPadding(dp(8), dp(8), dp(8), dp(8)); ear.setClickable(true); ear.setFocusable(true); hand();
            ear.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { if (written()) send(); else tell.microphone(); } });
            box.addView(ear, new LinearLayout.LayoutParams(dp(40), dp(40)));
            line.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
                public void onTextChanged(CharSequence s, int a, int b, int c) { }
                public void afterTextChanged(Editable s) { screen.post(new Runnable() { public void run() { hand(); fit(); } }); }
            });
            line.setOnEditorActionListener(new TextView.OnEditorActionListener() { public boolean onEditorAction(TextView v, int action, KeyEvent e) { send(); return true; } });
            line.setOnFocusChangeListener(new View.OnFocusChangeListener() { public void onFocusChange(View v, boolean has) { top = has; frame(has); fit(); if (has) tell.writes(); } });
            LinearLayout.LayoutParams under = new LinearLayout.LayoutParams(-1, -2); under.setMargins(0, dp(8), dp(4), 0); card.addView(box, under);
        }
        row = new LinearLayout(of); row.setGravity(Gravity.END | Gravity.CENTER_VERTICAL); card.addView(row, new LinearLayout.LayoutParams(-1, -2));
        if (how == BUSY) row.addView(said, new LinearLayout.LayoutParams(0, -2, 1));  // at work it takes one line, what is done stays in sight
        if (how == WRITE) {
            lines = knob(lines(), words.getString(R.string.lines), new Runnable() { public void run() { kept.edit().putBoolean("single", !kept.getBoolean("single", false)).apply(); lines.setImageResource(lines()); byHand = false; fit(); } });
            mouth = knob(mouth(), words.getString(R.string.voice), new Runnable() { public void run() { kept.edit().putBoolean("voice", !voiceOn()).apply(); mouth.setImageResource(mouth()); readsAlone(); tell.voice(); } });
            knob(R.drawable.paste, words.getString(R.string.paste), new Runnable() { public void run() { pastes(); } });
            row.addView(new View(of), new LinearLayout.LayoutParams(0, 1, 1));
        }
        if (how == YES_NO) {
            ear = knob(R.drawable.ear, words.getString(R.string.speak), new Runnable() { public void run() { tell.microphone(); } });
            said(R.string.yes, "ja"); said(R.string.no, "nein");
        }
        if (how == BUSY) ear = knob(R.drawable.ear, words.getString(R.string.more), new Runnable() { public void run() { tell.adds(); } });  // not finished speaking, or something else after all
        if (how == BY_HAND) {  // done by hand, said or written: every way to answer
            knob(R.drawable.pen, words.getString(R.string.write), new Runnable() { public void run() { tell.pen(); } });
            ear = knob(R.drawable.ear, words.getString(R.string.speak), new Runnable() { public void run() { tell.microphone(); } });
        }
        if (how == BY_HAND) said(R.string.done, "I have done it");
        if (how == BUSY || how == YES_NO || how == BY_HAND) knob(words.getString(R.string.stop), words.getString(R.string.stop), new Runnable() { public void run() { tell.stop(); } });
        else knob(R.drawable.close, words.getString(R.string.close), new Runnable() { public void run() { close(); } });
        cardAt = new WindowManager.LayoutParams(span(), WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | (how == WRITE ? 0 : WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE), PixelFormat.TRANSLUCENT);
        cardAt.gravity = Gravity.TOP | Gravity.LEFT; cardAt.x = left(); cardAt.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_STATE_UNCHANGED;
        top = hadFocus && how == WRITE; cardAt.y = under(); on.addView(card, cardAt);
        if (hadFocus && line != null) line.requestFocus();
    }

    /** Beside the circle: below it in the upper half of the screen, above it in the lower one; over the keyboard while writing. */
    /** Turned to the side, another screen fills the whole phone: the card takes the lower corner beside the round sign, not the middle. */
    private boolean beside() { return low && !top && wide() > high(); }
    private int span() { return beside() ? Math.min(wide() / 2, dp(420)) : wide() - dp(24); }
    private int left() { return !beside() ? dp(12) : wide() - span() - (circleAt == null || kept.getBoolean("left", false) ? dp(12) : circleAt.width + dp(14)); }
    /** Covered for a while: the net shows its own picture. */
    void veil(boolean on) { if (card != null) card.setVisibility(on ? View.GONE : View.VISIBLE); }
    boolean low;  // another screen is open: the card leaves its picture free
    private int under() {
        if (how == YES_NO && asked >= 0) return asked > high() * 0.45f ? dp(36) : high() - dp(24) - (card.getHeight() > 0 ? card.getHeight() : dp(130));
        if (top || circleAt == null) return dp(36);
        if (beside()) return Math.max(dp(8), high() - dp(14) - (card.getHeight() > 0 ? card.getHeight() : dp(56)));
        if (low && high() > wide()) return Math.max(dp(36), high() - dp(92) - (card.getHeight() > 0 ? card.getHeight() : dp(170)));
        if (circleAt.y < high() / 2) return circleAt.y + circleAt.height + dp(6);
        return Math.max(dp(36), circleAt.y - dp(6) - (card.getHeight() > 0 ? card.getHeight() : dp(130)));
    }

    private void place() { if (card == null) return; int y = under(), x = left(), w = span(); if (y != cardAt.y || x != cardAt.x || w != cardAt.width) { cardAt.y = y; cardAt.x = x; cardAt.width = w; update(card, cardAt); } }

    private void send() { String words = line == null ? "" : line.getText().toString().trim(); if (words.isEmpty()) return; ((InputMethodManager) of.getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(line.getWindowToken(), 0); line.setText(""); tell.wrote(words); }
    private void said(int which, final String answer) { knob(words.getString(which), words.getString(which), new Runnable() { public void run() { tell.answer(answer); } }); }

    private TextView knob(String sign, String about, final Runnable does) {
        TextView one = new TextView(of); one.setText(sign); one.setContentDescription(about); one.setTextColor(Color.rgb(140, 220, 245)); one.setTextSize(16); one.setGravity(Gravity.CENTER); one.setMinWidth(dp(52)); one.setMinHeight(dp(46)); one.setPadding(dp(10), dp(4), dp(10), dp(4));
        one.setClickable(true); one.setFocusable(true); one.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { does.run(); } });
        row.addView(one); return one;
    }

    /** Where the person writes stands out from what is read, more so while they write. */
    private void frame(boolean writing) {
        GradientDrawable edge = new GradientDrawable(); edge.setColor(Color.rgb(30, 48, 62)); edge.setCornerRadius(dp(12)); edge.setStroke(dp(writing ? 2 : 1.5f), writing ? Color.rgb(120, 222, 250) : Color.rgb(88, 160, 188));
        box.setBackground(edge);
    }
    private boolean written() { return line != null && line.getText().toString().trim().length() > 0; }
    /** The one big button: it listens as long as nothing is written, then it sends. */
    private void hand() {
        if (ear == null || line == null || recording) return;
        boolean sends = written(); if (talking && !sends) { red(); return; }
        ear.setImageResource(sends ? R.drawable.send : R.drawable.ear); ear.setContentDescription(words.getString(sends ? R.string.send : R.string.speak)); ear.setColorFilter(Color.rgb(12, 26, 36)); round(Color.rgb(110, 212, 242));
    }
    private void round(int color) { GradientDrawable one = new GradientDrawable(); one.setShape(GradientDrawable.OVAL); one.setColor(color); ear.setBackground(one); }
    private void red() { ear.setImageResource(R.drawable.halt); ear.setContentDescription(words.getString(R.string.hush)); ear.setColorFilter(Color.WHITE); round(Color.rgb(226, 74, 66)); }
    private boolean recording, talking;
    void talks(boolean on) { talking = on; if (how == WRITE) hand(); }
    private int lines() { return kept.getBoolean("single", false) ? R.drawable.lines_one : R.drawable.lines_many; }
    private int mouth() { return voiceOn() ? R.drawable.mouth_on : R.drawable.mouth_off; }

    /** What was copied on this phone, as plain text. */
    static String copied(Context of) {
        android.content.ClipData kept = ((android.content.ClipboardManager) of.getSystemService(Context.CLIPBOARD_SERVICE)).getPrimaryClip();
        CharSequence text = kept == null || kept.getItemCount() == 0 ? null : kept.getItemAt(0).coerceToText(of);
        return text == null ? "" : text.toString();
    }

    private void pastes() {  // Android gives the copied text only to the window one writes in
        if (line == null) return;
        line.requestFocus();
        line.postDelayed(new Runnable() { public void run() {
            if (line == null) return;
            String text = copied(of); int from = Math.max(0, Math.min(line.getSelectionStart(), line.getSelectionEnd())), to = Math.max(from, Math.max(line.getSelectionStart(), line.getSelectionEnd()));
            line.getText().replace(from, to, text);
        } }, 250);
    }

    private ImageView knob(int sign, String about, final Runnable does) {
        ImageView one = new ImageView(of); one.setImageResource(sign); one.setContentDescription(about); one.setPadding(dp(13), dp(10), dp(13), dp(10));
        one.setClickable(true); one.setFocusable(true); one.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { does.run(); } });
        row.addView(one, new LinearLayout.LayoutParams(dp(52), dp(46))); return one;
    }

    /** While it is recorded the microphone is red and grows with the voice; below zero: it is over. */
    void hears(int loud) {
        if (ear == null) return;
        recording = loud >= 0;
        if (how == WRITE) { if (recording) red(); else hand(); }
        else if (recording) ear.setColorFilter(Color.rgb(255, 110, 100)); else ear.clearColorFilter();
        float big = loud < 0 ? 1 : 1 + Math.min(loud, 12000) / (how == WRITE ? 60000f : 24000f); ear.setScaleX(big); ear.setScaleY(big);
        if (line != null) { line.setHint(words.getString(loud < 0 ? R.string.write : R.string.listening)); line.setHintTextColor(loud < 0 ? Color.rgb(127, 146, 154) : Color.rgb(255, 150, 140)); }
    }
    boolean writing() { return line != null && top; }
    /** The keyboard opens by itself, with what was heard to be put right. */
    void wantsWriting(String heard, boolean address) {
        if (line == null) return;
        if (address) line.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI); line.setHorizontallyScrolling(false);
        line.setText(heard); line.setSelection(line.getText().length()); line.requestFocus();
        screen.postDelayed(new Runnable() { public void run() { if (line != null) ((InputMethodManager) of.getSystemService(Context.INPUT_METHOD_SERVICE)).showSoftInput(line, InputMethodManager.SHOW_IMPLICIT); } }, 350);
    }

    /** The words of the card itself, in the language the person speaks. */
    void speaks(Context words) {
        String before = this.words.getString(R.string.stop); this.words = words;
        if (card != null && !recording && !before.equals(words.getString(R.string.stop))) { build(); said.setText(whole.substring(0, Math.min(shown, whole.length()))); }
    }

    /** A question leaves free what it is about: y is the place of it on the screen, below zero: unknown. */
    void asksAbout(int y) { asked = y; }
    private int asked = -1;

    /** Cepuk's own touch goes through circle and card to the app below, or it would press itself. */
    void letThrough(boolean on) { through(circle, circleAt, on); through(card, cardAt, on); }
    private void through(View one, WindowManager.LayoutParams at, boolean on) {
        if (one == null || at == null) return;
        int flags = on ? at.flags | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE : at.flags & ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        if (flags != at.flags) { at.flags = flags; update(one, at); }
    }
    boolean voiceOn() { return kept.getBoolean("voice", false); }

    void close() { if (card == null) return; screen.removeCallbacks(write); screen.removeCallbacks(read); drop(card); card = null; lines = null; said = null; line = null; ear = null; mouth = null; whole = ""; shown = 0; how = -1; top = false; tell.closed(); }
}
