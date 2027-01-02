package de.cepuk.phone;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.graphics.Path;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Reads the screen as text and does one step at a time, only while a task of the person is running. */
public class Helper extends AccessibilityService {
    static volatile Helper here;
    private static final int MOST = 160;
    private final Handler screen = new Handler(Looper.getMainLooper());
    private Handler work;
    private HandlerThread thread;
    private volatile boolean running;
    private volatile int turn;  // a step that belongs to an earlier task is not done any more
    private String id = "", task = "", trouble = "";
    private boolean chat;  // the wish was said in the talk, so its end belongs there
    private volatile boolean waiting;  // the task waits for words of the person
    private Line line; private Voice voice; private Ear ear; private Card card; private Talk talk; Around around;
    private final List<AccessibilityNodeInfo> nodes = new ArrayList<>();

    @Override protected void onServiceConnected() {
        thread = new HandlerThread("cepuk"); thread.start(); work = new Handler(thread.getLooper());
        line = new Line(this); voice = new Voice(this, line); ear = new Ear(this); card = new Card(this, touched);
        voice.reads = new Voice.Reads() { public void reads(final String words, final int from, final int to, final int ms) { screen.post(new Runnable() { public void run() { card.reads(words, from, to, ms); } }); } };
        around = new Around(this, voice, screen, new Around.Told() {
            public boolean busy() { return running || card != null && card.open(); }
            public void changed(int before, int now) {
                if (now != Around.NOTHING) { talk.holds(); if (now == Around.CALL && !begunInACall) card.show(tell(R.string.pause_call), Card.BUSY); return; }
                if (before == Around.CALL && !begunInACall) { if (!running) card.show(tell(R.string.pause_over), Card.WRITE); else if (waiting) card.show(question, kind); }
                begunInACall = false; talk.goesAgain();
            }
        });
        talk = new Talk(this, line, voice, ear, card, screen);
        far = new Far(this, new Far.Told() { public void closed() { leavesThere(); } public void net() { Helper.this.net(); } });
        here = this; if (getSharedPreferences("cepuk", MODE_PRIVATE).getBoolean("russian", false)) speaks(true);
        if (getSharedPreferences("cepuk", MODE_PRIVATE).getBoolean("circle", true) && line.home().length() > 9) {
            card.showCircle(); looksForNews();
            work.post(new Runnable() { public void run() { if (!line.helperAllowed()) quietly(); } });
        }
    }

    @Override public boolean onUnbind(Intent intent) { end(); if (net != null) net.close(); if (far != null) far.close(false); if (card != null) { talk.closed(); card.close(); card.hideCircle(); } here = null; if (thread != null) thread.quitSafely(); return super.onUnbind(intent); }
    @Override public void onAccessibilityEvent(AccessibilityEvent event) { }  // nothing is listened to
    @Override public void onInterrupt() { }
    @Override public void onConfigurationChanged(android.content.res.Configuration now) {
        super.onConfigurationChanged(now); if (card == null) return;
        for (int wait : new int[]{0, 250}) screen.postDelayed(new Runnable() { public void run() { card.turned(); if (net != null) net.from(card.circleX(), card.circleY()); } }, wait);
        screen.postDelayed(new Runnable() { public void run() { if (net != null) net.from(card.circleX(), card.circleY()); } }, 500);
    }

    // ---------------------------------------------------------------- the task

    void begin(final String code, final String what) { begin(code, what, false); }

    void join(final String code) { work.post(new Runnable() { public void run() {
        try { line.join(code); say(tell(R.string.greeting), Card.WRITE); } catch (Line.Unknown e) { say(tell(R.string.unknown), Card.WRITE); } catch (Exception e) { say(tell(R.string.away), Card.WRITE); }
    } }); }

    private volatile boolean begunInACall;  // «switch the loudspeaker on»: a wish of somebody who is on the phone

    /** Asked when the wish is given, not when the work begins: a call may come in between. */
    void wished() { begunInACall = around.call(); }
    /** While somebody is on the phone the card says so, whatever goes on behind it. */
    String shown(String words, int how) { return how == Card.BUSY && around.call() && !begunInACall ? tell(R.string.pause_call) : words; }

    /** Somebody is on the phone: nothing is pressed until they have finished. Their call, in seconds; 0: there was none. */
    private int waitsForTheCall(int mine) {
        if (around.now() != Around.CALL || begunInACall) return 0;
        long since = System.currentTimeMillis();
        while (running && mine == turn && around.call()) { say(tell(R.string.pause_call), Card.BUSY); android.os.SystemClock.sleep(700); }
        if (running && mine == turn) { android.os.SystemClock.sleep(1500); say(tell(R.string.thinking), Card.BUSY); }
        return Math.max(1, (int) ((System.currentTimeMillis() - since) / 1000));
    }

    private void begin(final String code, final String what, final boolean fromTalk) {
        if (!fromTalk) wished();
        end(); if (!fromTalk) speaks(what);
        running = true; id = ""; task = what; trouble = ""; chat = fromTalk; there = far.id(); called = far.name();  // the screen that is open is the one the wish is about
        final int mine = ++turn;
        say(tell(R.string.thinking), Card.BUSY);
        AccessibilityNodeInfo now = root();
        boolean own = now == null || getPackageName().contentEquals(String.valueOf(now.getPackageName()));
        if (!there.isEmpty()) own = false; else if (own) goHome();  // else the wish may be about what is open now
        work.postDelayed(new Runnable() { public void run() {
            if (!code.isEmpty()) try { line.join(code); } catch (Exception e) { finish(tell(R.string.away), mine); return; }
            next("", mine);
        } }, own ? 900 : 50);
    }

    private void end() {
        boolean was = running; running = false; turn++;
        final String old = id; id = "";
        if (was && !old.isEmpty() && work != null) work.post(new Runnable() { public void run() { try { line.post("/v1/phone_help/stop", new JSONObject().put("id", old)); } catch (Exception e) { /* it forgets by itself */ } } });
    }

    private void finish(final String words, final int mine) {
        if (mine != turn) return;
        running = false; id = ""; nodes.clear();
        if (chat) told(words); else say(words, Card.WRITE);
    }

    private void next(String answer, final int mine) {
        if (!running || mine != turn) return;
        try {
            int called = waitsForTheCall(mine); if (!running || mine != turn) return;
            AccessibilityNodeInfo front = there.isEmpty() ? root() : null;
            if (front != null && getPackageName().contentEquals(String.valueOf(front.getPackageName()))) { goHome(); android.os.SystemClock.sleep(900); }  // going back may end in its own window, where nothing is to do
            JSONObject seen = there.isEmpty() ? look() : looksThere(mine); if (seen == null) return;
            JSONObject ask = new JSONObject().put("screen", seen).put("answer", answer).put("trouble", trouble).put("language", Locale.getDefault().getLanguage());
            if (called > 0) ask.put("call", called);
            if (id.isEmpty()) line.from(ask, "user").put("task", task).put("apps", there.isEmpty() ? apps() : join(seen.optJSONArray("apps"))).put("computer", this.called).put("chat", chat); else ask.put("id", id);
            trouble = "";
            asking = true; JSONObject step;
            try { step = line.post("/v1/phone_help/step", ask); } finally { if (mine == turn) asking = false; }
            if (id.isEmpty() && mine != turn && running) id = step.optString("id");  // the person speaks already: the work keeps its name
            if (!running || mine != turn) return;
            id = step.optString("id");
            int came = waitsForTheCall(mine); if (!running || mine != turn) return;  // a call came while it was thinking: the screen may be another one now
            String deed = step.optString("do"), text = step.optString("text"); int part = step.optInt("part", -1);
            if (deed.equals("done") && step.has("talk")) { running = false; id = ""; nodes.clear(); quiet(text, step.optString("talk")); return; }
            if (deed.equals("done")) { finish(text, mine); return; }
            if (deed.equals("confirm")) { mark(part); asks(text, Card.YES_NO); return; }
            if (deed.equals("hand_over")) { asks(text, Card.BY_HAND, step.optBoolean("stuck")); return; }
            if (deed.equals("ask") && step.has("write")) { asksInWriting(text, step.optString("write")); return; }
            if (deed.equals("ask")) { asks(text, Card.WRITE); return; }
            if (came > 0) { trouble = deed + " " + text + ": not done, a call came in between"; next("", mine); return; }
            if (!step.optString("does").isEmpty()) say(step.optString("does"), Card.BUSY);
            finger = step.optBoolean("touch");
            if (!there.isEmpty()) {
                JSONObject did = line.work(there, new JSONObject().put("do", deed).put("part", part).put("text", text));
                if (!did.optBoolean("done")) { if (!did.optString("trouble").equals("slow") && stopsThere(did.optString("trouble"), mine)) return; trouble = deed + " " + text + ": " + did.optString("why", did.optString("trouble")); }
            } else if (!act(deed, part, text)) trouble = deed + " " + text + (deed.equals("open_app") ? ": this app did not open" : "");
            work.postDelayed(new Runnable() { public void run() { next("", mine); } }, deed.equals("open_site") ? 3000 : 1300);
        } catch (Line.Off e) { finish(tell(R.string.helper_off), mine); quietly();
        } catch (Line.Unknown e) { finish(tell(R.string.unknown), mine);
        } catch (Exception e) { finish(tell(R.string.away), mine); }
    }

    // ---------------------------------------------------------------- on the computer whose screen is open

    private volatile String there = "", called = "";  // its number and its name; "" is this phone

    private static String join(org.json.JSONArray all) { StringBuilder one = new StringBuilder(); for (int i = 0; all != null && i < all.length(); i++) one.append(i > 0 ? ", " : "").append(all.optString(i)); return one.toString(); }

    /** The screen over there as text. Null: it cannot be, and that was said. */
    private JSONObject looksThere(int mine) throws Exception {
        for (int i = 0; ; i++) {
            JSONObject seen = line.work(there, new JSONObject().put("do", "read"));
            if (!running || mine != turn) return null;
            if (seen.has("parts")) return seen;
            String why = seen.optString("trouble", "slow");
            if (!why.equals("slow") && stopsThere(why, mine)) return null;
            if (i > 1) { stopsThere("slow", mine); return null; }
            android.os.SystemClock.sleep(1500);  // a program may be starting just now
        }
    }

    private boolean stopsThere(String why, int mine) {
        int words = why.equals("control") ? R.string.far_control : why.equals("locked") ? R.string.far_locked : why.equals("paused") ? R.string.far_paused : why.equals("away") ? R.string.far_away : why.equals("slow") ? R.string.far_slow : why.equals("asks") ? R.string.far_asks : 0;
        if (words == 0) return false;
        String said = getTongue().getString(words, called);  // home has to know that nothing came of it, or it takes the wish for done
        try { line.post("/v1/phone_help/stop", line.from(new JSONObject().put("id", id).put("task", task).put("computer", called).put("why", said), "user")); } catch (Exception e) { /* it forgets by itself */ }
        finish(said, mine); return true;
    }

    private volatile boolean asking;  // a step is being thought about at home
    /** The person wanted to add something and said nothing: the work goes on. */
    void goesOn() { if (running && waiting) answered(""); }

    private void answered(final String words) {
        waiting = false; voice.quiet(); screen.post(new Runnable() { public void run() { talk.hush(); } }); say(tell(R.string.thinking), Card.BUSY);
        final int mine = turn;
        work.postDelayed(new Runnable() { public void run() { next(words, mine); } }, 300);
    }

    // ---------------------------------------------------------------- seeing

    private AccessibilityNodeInfo root() {
        AccessibilityNodeInfo best = null;
        for (AccessibilityWindowInfo one : getWindows()) {
            if (one.getType() != AccessibilityWindowInfo.TYPE_APPLICATION && one.getType() != AccessibilityWindowInfo.TYPE_SYSTEM) continue;
            AccessibilityNodeInfo top = one.getRoot();
            if (top == null || one.getType() == AccessibilityWindowInfo.TYPE_SYSTEM) continue;
            if (best == null || one.isActive()) best = top;
        }
        return best;
    }

    private JSONObject look() throws Exception {
        nodes.clear();
        JSONArray parts = new JSONArray();
        AccessibilityNodeInfo root = root();
        if (root != null) walk(root, parts, new Rect(0, 0, getResources().getDisplayMetrics().widthPixels, getResources().getDisplayMetrics().heightPixels + 400));
        String app = root == null ? "" : String.valueOf(root.getPackageName());
        try { app = getPackageManager().getApplicationLabel(getPackageManager().getApplicationInfo(app, 0)).toString(); } catch (Exception e) { /* then its technical name */ }
        return new JSONObject().put("app", app).put("parts", parts);
    }

    private static String words(AccessibilityNodeInfo one) {
        CharSequence text = one.getText(), about = one.getContentDescription();
        return text != null && text.length() > 0 ? text.toString().trim() : about != null ? about.toString().trim() : "";
    }

    private static String inside(AccessibilityNodeInfo one, int deep) {
        StringBuilder all = new StringBuilder();
        for (int i = 0; i < one.getChildCount() && deep < 5 && all.length() < 140; i++) {
            AccessibilityNodeInfo child = one.getChild(i);
            if (child == null || child.isPassword()) continue;
            String said = words(child); if (said.isEmpty()) said = inside(child, deep + 1);
            if (!said.isEmpty()) all.append(all.length() > 0 ? " / " : "").append(said);
        }
        return all.toString();
    }

    private static String kind(AccessibilityNodeInfo one) {
        String name = String.valueOf(one.getClassName()); name = name.substring(name.lastIndexOf('.') + 1);
        if (one.isEditable() || name.contains("EditText")) return "field";
        if (name.contains("CheckBox")) return "checkbox";
        if (name.contains("Switch") || name.contains("ToggleButton")) return "switch";
        if (name.contains("RadioButton")) return "option";
        if (name.contains("Button")) return "button";
        if (name.contains("SeekBar") || (one.getRangeInfo() != null && one.getActionList().contains(AccessibilityNodeInfo.AccessibilityAction.ACTION_SET_PROGRESS))) return "slider";
        if (name.contains("Image")) return "image";
        return one.isClickable() ? "entry" : "text";
    }

    private void walk(AccessibilityNodeInfo one, JSONArray parts, Rect whole) throws Exception {
        if (one == null || nodes.size() >= MOST || getPackageName().contentEquals(String.valueOf(one.getPackageName()))) return;
        if (!one.refresh()) return;  // Android keeps an old picture of the screen: ask anew
        Rect box = new Rect(); one.getBoundsInScreen(box);
        if (one.isVisibleToUser() && !box.isEmpty() && Rect.intersects(box, whole)) {
            String kind = kind(one), text = words(one); boolean secret = one.isPassword(), press = one.isClickable();
            boolean shown = one.getText() == null || !one.isShowingHintText();
            String label = kind.equals("field") ? label(one) : "";
            if (text.isEmpty() && press && !secret) text = inside(one, 0);
            if (kind.equals("switch") || kind.equals("checkbox") || kind.equals("option") || kind.equals("slider")) { if (text.length() < 4 || kind.equals("switch") || kind.equals("slider")) label = beside(one); }
            if (kind.equals("field")) text = shown && one.getText() != null ? one.getText().toString().trim() : "";
            if (!text.isEmpty() || press || secret || kind.equals("field") || kind.equals("slider") || one.isScrollable()) {
                nodes.add(one);
                JSONObject told = new JSONObject().put("kind", kind).put("text", secret ? "" : text).put("label", label).put("press", press || kind.equals("checkbox") || kind.equals("switch")).put("on", one.isChecked())
                    .put("secret", secret).put("full", secret && shown && one.getText() != null && one.getText().length() > 0).put("scroll", one.isScrollable()).put("off", !one.isEnabled());
                AccessibilityNodeInfo.RangeInfo range = one.getRangeInfo();
                if (kind.equals("slider") && range != null) told.put("value", (double) range.getCurrent()).put("least", (double) range.getMin()).put("most", (double) range.getMax());
                parts.put(told);
            }
        }
        for (int i = 0; i < one.getChildCount(); i++) walk(one.getChild(i), parts, whole);
    }

    private static List<AccessibilityNodeInfo> texts(AccessibilityNodeInfo one, List<AccessibilityNodeInfo> all, int deep) {
        for (int i = 0; i < one.getChildCount() && deep < 5 && all.size() < 60; i++) {
            AccessibilityNodeInfo child = one.getChild(i);
            if (child == null || child.isPassword()) continue;
            if (kind(child).equals("text") && child.getText() != null && words(child).length() > 1) all.add(child);
            texts(child, all, deep + 1);
        }
        return all;
    }

    /** A switch says only «OFF»: what it switches stands beside it. */
    private static String beside(AccessibilityNodeInfo one) {
        String own = words(one);
        AccessibilityNodeInfo up = one.getParent();
        Rect here = new Rect(), there = new Rect(); one.getBoundsInScreen(here);
        if (kind(one).equals("slider") && up != null) {  // the nearest words above it or in its line
            String best = ""; int near = Integer.MAX_VALUE;
            for (int i = 0; i < 3 && up != null && best.isEmpty(); i++, up = up.getParent()) for (AccessibilityNodeInfo text : texts(up, new ArrayList<AccessibilityNodeInfo>(), 0)) {
                text.getBoundsInScreen(there); int far = here.centerY() - there.centerY();
                if (far > -here.height() / 2 && far < near) { near = far; best = words(text); }
            }
            return best.isEmpty() ? own : best;
        }
        for (int i = 0; i < 4 && up != null; i++, up = up.getParent()) {
            StringBuilder all = new StringBuilder();
            for (String said : inside(up, 0).split(" / ")) if (!said.equals(own) && !said.isEmpty()) all.append(all.length() > 0 ? " / " : "").append(said);
            if (all.length() > 0) return all.toString();
        }
        return own;
    }

    private static String label(AccessibilityNodeInfo one) {
        AccessibilityNodeInfo by = one.getLabeledBy();
        CharSequence hint = one.getHintText(), about = one.getContentDescription();
        if (by != null && !words(by).isEmpty()) return words(by);
        if (hint != null && hint.length() > 0) return hint.toString();
        if (about != null && about.length() > 0) return about.toString();
        String name = String.valueOf(one.getViewIdResourceName());
        return name.equals("null") ? "" : name.substring(name.lastIndexOf('/') + 1);
    }

    private String apps() {
        StringBuilder all = new StringBuilder();
        for (ResolveInfo one : launchable()) all.append(all.length() > 0 ? ", " : "").append(one.loadLabel(getPackageManager()));
        return all.toString();
    }

    /** All but itself: it has nothing to do in its own window. */
    private List<ResolveInfo> launchable() {
        List<ResolveInfo> all = new ArrayList<>();
        for (ResolveInfo one : getPackageManager().queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) if (!getPackageName().equals(one.activityInfo.packageName)) all.add(one);
        return all;
    }

    // ---------------------------------------------------------------- doing

    private boolean act(String deed, int part, String text) {
        AccessibilityNodeInfo one = part >= 0 && part < nodes.size() ? nodes.get(part) : null;
        switch (deed) {
            case "back": return performGlobalAction(GLOBAL_ACTION_BACK);
            case "home": return goHome();
            case "tap": return one != null && one.refresh() && press(one);
            case "slide":
                if (one == null || !one.refresh()) return false;
                Bundle far = new Bundle(); far.putFloat(AccessibilityNodeInfo.ACTION_ARGUMENT_PROGRESS_VALUE, Float.parseFloat(text));
                if (one.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SET_PROGRESS.getId(), far)) return true;
                AccessibilityNodeInfo.RangeInfo range = one.getRangeInfo(); Rect line = new Rect(); one.getBoundsInScreen(line);
                if (range == null || range.getMax() <= range.getMin()) return false;
                float share = (Float.parseFloat(text) - range.getMin()) / (range.getMax() - range.getMin()), edge = line.height() / 2f;
                return touch(line.left + edge + share * (line.width() - 2 * edge), line.exactCenterY());
            case "type":
                if (one == null || !one.refresh() || one.isPassword()) return false;
                one.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
                Bundle with = new Bundle(); with.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
                return one.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, with);
            case "scroll_down": case "scroll_up":
                int way = deed.equals("scroll_down") ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD;
                AccessibilityNodeInfo widest = null; int most = 0;
                for (AccessibilityNodeInfo n : nodes) if (n.isScrollable()) { Rect b = new Rect(); n.getBoundsInScreen(b); if (b.width() * b.height() > most) { most = b.width() * b.height(); widest = n; } }
                return widest != null && widest.performAction(way);
            case "page_next": case "page_before":
                float width = getResources().getDisplayMetrics().widthPixels, height = getResources().getDisplayMetrics().heightPixels, off = deed.equals("page_next") ? 0.88f : 0.12f;
                return stroke(width * off, height * 0.45f, width * (1 - off), height * 0.45f, 220);
            case "open_site":
                String to = text.trim(); if (!to.matches("(?i)https?://.*")) { if (to.contains("://") || to.matches("(?i)[a-z]+:[^0-9].*")) return false; to = "https://" + to; }
                return start(new Intent(Intent.ACTION_VIEW, Uri.parse(to)));
            case "open_app":
                String want = text.trim().toLowerCase(Locale.ROOT); ResolveInfo found = null;
                for (ResolveInfo app : launchable()) { String name = app.loadLabel(getPackageManager()).toString().toLowerCase(Locale.ROOT); if (name.equals(want)) { found = app; break; } if (found == null && !want.isEmpty() && name.contains(want)) found = app; }
                return found != null && start(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setClassName(found.activityInfo.packageName, found.activityInfo.name)) && inFront(found.activityInfo.packageName);
            default: return false;
        }
    }

    /** Not the home key: after that key Android holds back every start of an app for five seconds. */
    private boolean goHome() { return start(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)) || performGlobalAction(GLOBAL_ACTION_HOME); }

    /** Asked to open is not opened yet; the person may have pressed the home key a moment ago. */
    private boolean inFront(String app) {
        for (int i = 0; i < 35 && running; i++) {
            AccessibilityNodeInfo root = root();
            if (root != null && app.contentEquals(String.valueOf(root.getPackageName()))) return true;
            try { Thread.sleep(200); } catch (InterruptedException e) { return false; }
        }
        return false;
    }

    private boolean start(Intent what) { try { startActivity(what.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return true; } catch (Exception e) { return false; } }

    private boolean finger;  // some buttons say yes to a press and do nothing: those are touched
    private boolean press(AccessibilityNodeInfo one) {
        for (AccessibilityNodeInfo n = one; !finger && n != null; n = n.getParent()) if (n.isClickable()) { if (n.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true; break; }
        Rect b = new Rect(); one.getBoundsInScreen(b);
        return touch(b.centerX(), b.centerY());
    }

    private boolean touch(float x, float y) { return stroke(x, y, x, y, 60); }
    private boolean stroke(float x, float y, float toX, float toY, int ms) {
        Path at = new Path(); at.moveTo(x, y); if (toX != x || toY != y) at.lineTo(toX, toY);
        screen.post(new Runnable() { public void run() { card.letThrough(true); } });
        android.os.SystemClock.sleep(150);  // the windows need a moment to know it; this runs on the thread of the task
        boolean sent = dispatchGesture(new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(at, 0, ms)).build(), null, null);
        screen.postDelayed(new Runnable() { public void run() { card.letThrough(false); } }, 290 + ms);
        return sent;
    }

    private void mark(int part) {
        int y = -1;
        if (there.isEmpty() && part >= 0 && part < nodes.size()) {
            AccessibilityNodeInfo one = nodes.get(part); one.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SHOW_ON_SCREEN.getId());
            Rect b = new Rect(); one.getBoundsInScreen(b); y = b.centerY();
        }
        final int at = y; screen.post(new Runnable() { public void run() { card.asksAbout(at); } });
    }

    // ---------------------------------------------------------------- the card and the talk

    private void say(final String words, final int how) { screen.post(new Runnable() { public void run() { card.show(shown(words, how), how); around.now(); } }); }

    /** A question of the task: spoken too, when the voice is on. */
    private void asks(String words, int how) { asks(words, how, how != Card.BY_HAND); }
    private void asks(final String words, final int how, final boolean listens) { waiting = true; question = words; kind = how; card.isAsked(words); say(words, how); screen.post(new Runnable() { public void run() { if (listens) talk.asked(words); else talk.asksForWriting(words); } }); }
    private volatile String question = ""; private volatile int kind;
    /** Not understood: the question of the task stays on the card. */
    boolean asksAgain() { if (!running || !waiting) return false; card.show(question, kind); return true; }
    /** What the ear cannot get, such as an address: the card moves up, the keyboard opens below, what was heard stands there to be put right. */
    private void asksInWriting(final String words, final String heard) {
        waiting = true; question = words; kind = Card.WRITE; card.isAsked(words); say(words, Card.WRITE);
        screen.post(new Runnable() { public void run() { talk.asksForWriting(words); card.wantsWriting(heard, true); } });
    }

    /** Told to be quiet the ear stays shut; told to go the circle leaves too, until the app is opened again. */
    void quiet(final String words, final String way) {
        talk.ends(words);
        if (way.equals("away")) screen.postDelayed(new Runnable() { public void run() { if (!running) { card.close(); card.hideCircle(); } } }, 3500);
    }

    private void told(final String words) { talk.told(words); }

    void circle(final boolean on) { screen.post(new Runnable() { public void run() { if (on) card.showCircle(); else { card.close(); card.hideCircle(); } } }); }
    /** Switched off from home: the circle goes, a moment after the words. */
    private void quietly() { getSharedPreferences("cepuk", MODE_PRIVATE).edit().putBoolean("circle", false).apply(); screen.postDelayed(new Runnable() { public void run() { circle(false); } }, 8000); }
    /** Chosen on the map: this phone itself. The window of the app makes room and the helper is there, as always. */
    void here() { screen.postDelayed(new Runnable() { public void run() { if (!card.open()) touched.opened(); } }, 450); }
    boolean circleShown() { return card.circleShown(); }
    /** Called from the chat of the app: the card opens and listens. */
    void talks() { screen.post(new Runnable() { public void run() { card.showCircle(); touched.opened(); if (!talk.hears()) talk.microphone(); } }); }

    private final Card.Touched touched = new Card.Touched() {
        public void wrote(String words) { if (running) { speaks(words); answered(words); } else { wished(); talk.ask(words, ""); } }
        public void answer(String words) { if (running) answered(words); else { wished(); talk.ask(words.equals("ja") ? tell(R.string.yes) : tell(R.string.no), ""); } }
        public void stop() { boolean was = running; end(); talk.stop(); say(tell(was ? R.string.stopped : R.string.greeting), Card.WRITE); }
        public void writes() { talk.hush(); }
        public void pen() { kind = Card.WRITE; talk.hush(); card.show(question, Card.WRITE); card.wantsWriting("", false); }
        public void microphone() { talk.microphone(); }
        public void voice() { voice.quiet(); }
        public void adds() {
            if (running && !talk.hears()) {  // the work stands still while the person speaks; a step that was on its way is not done
                turn++; if (asking) trouble = "the person began to speak, so your last step was NOT done";
                waiting = true; question = tell(R.string.goon); kind = Card.WRITE; card.show(question, kind);
            } else card.show(tell(R.string.goon), Card.WRITE);
            talk.more(running);
        }
        public void opened() { say(far.open() && !running ? getTongue().getString(R.string.far_ask, far.name()) : talk.last(), Card.WRITE); }
        public void map() { net(); }
        public void chat() { if (net != null && net.shown()) net.close(); app("/"); }
        public void closed() { boolean was = running; if (was) end(); talk.closed(); }
    };

    /** The card speaks the language of the person, not of the phone: Cyrillic letters say Russian, otherwise it stays with the phone. */
    void speaks(String words) {
        boolean russian = words.codePoints().anyMatch(c -> c >= 0x400 && c <= 0x4FF), letters = words.codePoints().anyMatch(Character::isLetter);
        if (!letters || !russian && words.trim().indexOf(' ') < 0) return;  // an address or a name alone is no language
        getSharedPreferences("cepuk", MODE_PRIVATE).edit().putBoolean("russian", russian).apply();  // the card opens in the language that was spoken last
        speaks(russian);
    }
    private void speaks(boolean russian) {
        android.content.res.Configuration one = new android.content.res.Configuration(getResources().getConfiguration());
        if (russian) one.setLocale(new java.util.Locale("ru"));
        final Context in = russian ? createConfigurationContext(one) : this; tongue = in;
        screen.post(new Runnable() { public void run() { card.speaks(in); } });
    }
    private volatile Context tongue;
    // ---------------------------------------------------------------- the net and the screens of other devices

    private Net net; private Far far; private String newer = "";
    private Context getTongue() { return tongue == null ? this : tongue; }

    /** Two quick touches: the net grows out of the round sign, over whatever is open. Twice again and it is gone. */
    private void net() {
        if (net != null && net.shown()) { net.close(); return; }
        final Net mine = net = new Net(this, getTongue(), card.circleX(), card.circleY(), far.id(), newer.isEmpty() ? "" : getTongue().getString(R.string.net_news, newer), new Net.Chosen() {
            public void device(String id, String name) { shows(id, name); }
            public void adds(String id) { app("/computers?add=" + android.net.Uri.encode(id)); }
            public void here() { far.close(false); leavesThere(); touched.opened(); }
            public void home() { app("/computers"); }
            public void news() { app("/"); }
            public void gone() { net = null; card.veil(false); }
        });
        final SharedPreferences kept = getSharedPreferences("cepuk", MODE_PRIVATE); final Road road = Road.of(this);
        mine.show(); card.raise(); card.veil(true);
        for (int wait : new int[]{0, 60, 400}) mine.postDelayed(new Runnable() { public void run() { if (mine.shown()) mine.from(card.circleX(), card.circleY()); } }, wait);  // the sign moves a little when the clock comes or goes
        try { mine.tells(new org.json.JSONObject(kept.getString("net", "{}")), false); } catch (org.json.JSONException e) { /* nothing is known yet */ }
        road.hold(true);
        new Thread(new Runnable() { public void run() {
            try {
                while (mine.shown()) {
                    try {
                        final org.json.JSONObject all = line.devices(); kept.edit().putString("net", all.toString()).apply();
                        screen.post(new Runnable() { public void run() { if (mine.shown()) mine.tells(all, true); } });
                    } catch (Exception e) { screen.post(new Runnable() { public void run() { if (mine.shown()) mine.lost(); } }); }
                    android.os.SystemClock.sleep(3000);
                }
            } finally { road.hold(false); }
        } }).start();
        looksForNews();
    }
    /** The screen of another device, over whatever is open; the net and the next wish are then about that one. */
    void shows(String id, String name) {
        if (far.open() && far.id().equals(id)) return;
        leavesThere(); card.close(); card.low = true; far.open(id, name, getTongue().getString(R.string.far_waits, name), getTongue().getString(R.string.away)); card.raise();
    }
    /** Nobody works on a screen that is not looked at any more. */
    private void leavesThere() { card.low = far.open(); if (running && !there.isEmpty()) { end(); card.close(); } }
    /** Whose screen is open: what is said now is meant for that one. */
    String screenOf() { return far.open() ? far.name() : ""; }
    private void app(String where) { far.close(false); leavesThere(); startActivity(new android.content.Intent(this, Start.class).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK).putExtra("to", where)); }

    /** Whether the home gives out a newer app: then the round sign carries a small light. */
    private void looksForNews() {
        new Thread(new Runnable() { public void run() {
            try { org.json.JSONObject there = line.get("/phone/app/version"); newer = there.optInt("code") > Setup.version(Helper.this) ? there.optString("name") : ""; } catch (Exception e) { return; }
            screen.post(new Runnable() { public void run() { card.news(!newer.isEmpty()); } });
        } }).start();
    }

    String tell(int id) { return (tongue == null ? this : tongue).getString(id); }

    /** Words that were heard: an answer to the question of a running task, or the next thing said in the talk. */
    boolean answersTheTask(String words) { if (!running || !waiting) return false; speaks(words); answered(words); return true; }
    void doThis(String what) { begin("", what, true); }
}
