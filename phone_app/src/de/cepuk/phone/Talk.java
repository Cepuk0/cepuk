package de.cepuk.phone;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Handler;
import android.os.HandlerThread;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** The talk with Cepuk in the card: the same one as on the chat page, written or spoken. */
class Talk {
    private final Helper of; private final Line line; private final Voice voice; private final Ear ear; private final Card card; private final Handler screen;
    private final Handler work;
    private volatile int turn; private volatile String job = "";
    private String last = "";
    private boolean spoken;  // the person speaks: after each answer and each question the ear opens again, until they are silent for long
    private boolean off;  // the person switched the talk off
    private int silent, missed;  // so often in a row nothing was said, or nothing was understood
    private static final int PATIENT = 3;

    Talk(Helper of, Line line, Voice voice, Ear ear, Card card, Handler screen) {
        this.of = of; this.line = line; this.voice = voice; this.ear = ear; this.card = card; this.screen = screen;
        HandlerThread one = new HandlerThread("cepuk-talk"); one.start(); work = new Handler(one.getLooper());
    }

    String last() { return last.isEmpty() ? of.tell(R.string.greeting) : last; }

    private void show(final String words, final int how, final int mine) { screen.post(new Runnable() { public void run() { if (mine == turn) card.show(of.shown(words, how), how); } }); }

    /** Marks of a chat page have no meaning here. */
    static String plain(String said) {
        return said.replaceAll("\\[([^\\]]+)\\]\\([^)\\s]+\\)", "$1").replaceAll("(?m)^\\s*(#{1,6}\\s+|```\\w*\\s*$)", "").replaceAll("(?m)^(\\s*)[*-]\\s+", "$1\u2022 ").replaceAll("\\*\\*|__|`", "").trim();
    }

    private String before = "", asked = "";  // what was said until the person went on speaking; what is being answered now
    private int lead, alive; private boolean hearing;
    boolean hears() { return hearing; }
    private static String joined(String one, String other) { return (one + " " + other).trim(); }

    /** The person was not finished, or has thought of something: what comes now is joined to what was said already. */
    void more(boolean task) {
        voice.quiet(); hush(); silent = missed = 0; off = false; lead++;
        if (hearing) hearing = false;  // the first part is written down behind this and waits for the second
        else if (!task) {
            before = joined(before, asked); asked = ""; turn++; final String old = job; job = "";
            if (!old.isEmpty()) new Thread(new Runnable() { public void run() { try { line.post("/v1/chat_jobs/" + old + "/stop", new JSONObject()); } catch (Exception e) { /* it ends by itself */ } } }).start();
        }
        adding = true; talks(true); listen();
    }
    private boolean adding;

    /** Nothing more came: then it is what was said until now. */
    private void enough() { adding = false; final int now = alive; work.post(new Runnable() { public void run() { screen.post(new Runnable() { public void run() {
        if (now != alive) return;
        String said = before; before = "";
        if (said.isEmpty()) of.goesOn(); else understood(said, "");
    } }); } }); }

    private void understood(String said, String clip) { silent = missed = 0; talks(!off); if (!of.answersTheTask(said)) { ask(said, clip); card.show("\u00ab" + said + "\u00bb", Card.BUSY); } }

    void ask(final String words, final String clip) {
        asked = words;
        voice.quiet(); hush();
        of.speaks(words);
        final int mine = ++turn;
        show(of.tell(R.string.thinking), Card.BUSY, mine);
        work.post(new Runnable() { public void run() {
            if (mine != turn) return;
            try {
                String said = clip.isEmpty() ? words : "\n[" + of.tell(R.string.attached) + ": " + clip + "]";
                JSONObject what = line.from(new JSONObject().put("project", "agent_core").put("session_id", "chat").put("message", said).put("ui_language", Locale.getDefault().getLanguage()).put("phone", true).put("computer", of.screenOf()), "user_id");
                String name = line.post("/v1/chat_jobs", what).getString("job_id"); job = name;
                follow(name, mine);
            } catch (Line.Unknown e) { show(of.tell(R.string.unknown), Card.WRITE, mine);
            } catch (Exception e) { show(of.tell(R.string.away), Card.WRITE, mine); }
        } });
    }

    private void follow(String name, int mine) throws Exception {
        int after = 0, missed = 0; boolean writes = false;
        while (mine == turn) {
            JSONObject now;
            try { now = line.get("/v1/chat_jobs/" + name + "?after=" + after); missed = 0; }
            catch (Line.Unknown e) { throw e; }
            catch (Exception e) { if (++missed > 8) throw e; Thread.sleep(800); continue; }
            if (mine != turn) return;
            JSONArray steps = now.optJSONArray("steps");
            for (int i = 0; steps != null && i < steps.length(); i++) { after = Math.max(after, steps.getJSONObject(i).optInt("i")); if (!writes) show(steps.getJSONObject(i).optString("text"), Card.BUSY, mine); }
            String state = now.optString("status"), draft = plain(now.optString("said"));
            if (state.equals("running")) { if (!draft.isEmpty()) { writes = true; show(draft, Card.BUSY, mine); } Thread.sleep(300); continue; }
            job = ""; asked = "";
            if (!state.equals("done")) { show(now.isNull("error") ? of.tell(R.string.away) : now.optString("error"), Card.WRITE, mine); return; }
            JSONObject got = now.getJSONObject("result"), kept = got.optJSONObject("memory_writes");
            String reply = plain(got.optString("reply")), task = kept == null ? "" : kept.optString("phone_task");
            last = reply;
            if (!task.isEmpty()) { of.doThis(task); return; }
            if (kept != null && !kept.optString("phone_talk").isEmpty()) { of.quiet(reply, kept.optString("phone_talk")); return; }
            answer(reply, got.optBoolean("needs_approval"), mine);
            return;
        }
    }

    private void answer(String words, boolean question, final int mine) {
        if (question) screen.post(new Runnable() { public void run() { card.asksAbout(-1); } });
        show(words, question ? Card.YES_NO : Card.WRITE, mine);
        if (aloud()) voice.say(words, new Runnable() { public void run() { goOn(mine); } }); else goOn(mine);
    }

    /** A question of a running task is a part of the talk: it is said, and then the ear opens for the answer. */
    void asked(String words) { final int mine = ++turn; if (aloud()) voice.say(words, new Runnable() { public void run() { goOn(mine); } }); else goOn(mine); }
    /** What the person should write is only said; the talk goes on after it was sent. */
    void asksForWriting(String words) { ++turn; if (aloud()) voice.say(words, null); }
    /** The talk is on or off, and the button shows it at any moment: red as long as it goes on. */
    private void talks(boolean on) { spoken = on; screen.post(new Runnable() { public void run() { card.talks(spoken); } }); }
    private boolean aloud() { return card.voiceOn() && of.around.now() == Around.NOTHING; }

    /** The person telephones or listens to something else: not a word and no open ear until it is over. */
    void holds() { voice.quiet(); if (ear.listens() && (!byHand || of.around.call())) hush(); }
    /** It is over: whoever was talking with it goes on. */
    void goesAgain() { if (spoken && job.isEmpty() && !hearing && !ear.listens()) goOn(turn); }
    private boolean byHand;  // the person touched the microphone although something else sounds: then it listens this once
    /** The fingers answer: the open ear closes, the talk stays. */
    void hush() { if (ear.listens()) { ear.drop(); card.hears(-1); } }

    /** How a task ended, said in the talk it came from. */
    void told(String words) { last = words; answer(words, false, ++turn); }

    /** The person wants no more talk: said once, and nobody listens after it. */
    void ends(final String words) { screen.post(new Runnable() { public void run() { off = true; talks(false); hush(); told(words); } }); }

    private void goOn(final int mine) { screen.postDelayed(new Runnable() { public void run() { if (mine == turn && spoken && card.open() && !card.writing() && of.around.now() == Around.NOTHING) { byHand = false; listen(); }; } }, card.voiceOn() ? 0 : 1500); }

    void microphone() {
        voice.quiet();
        if (spoken || ear.listens()) {  // off: what was said already is still sent, but nobody listens after it
            off = true; talks(false); if (ear.listens()) { if (ear.heard()) ear.end(); else { ear.drop(); card.hears(-1); } }
            return;
        }
        if (of.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            card.close(); of.startActivity(new Intent(of, Start.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra("ear", true)); return;
        }
        silent = missed = 0; off = false; byHand = true; talks(true); listen();
    }

    private void listen() {
        of.wished();
        boolean on = ear.begin(new Ear.Heard() {
            public void clip(File clip, double seconds) { adding = false; card.hears(-1); send(clip, seconds); }
            public void nothing() { card.hears(-1); if (adding) { enough(); return; } if (spoken && ++silent < PATIENT) goOn(turn); else talks(false); }
            public void level(int loud) { card.hears(loud); }
        });
        if (!on) { talks(false); card.show(of.tell(R.string.deaf), Card.WRITE); }
    }

    private void send(final File clip, final double seconds) {
        final int mine = ++turn, part = lead, living = alive; hearing = true;
        show(of.tell(R.string.hearing), Card.BUSY, mine);
        work.post(new Runnable() { public void run() {
            try {
                String path = "inbox/" + new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(new Date()) + "/" + clip.getName();
                final String said = line.upload(clip, path, seconds).optString("transcript").trim(); final String kept = path;
                screen.post(new Runnable() { public void run() {
                    if (living != alive) return;
                    if (part != lead) { before = joined(before, said); return; }  // the person has gone on speaking
                    hearing = false;
                    if (mine != turn) return;
                    if (!before.isEmpty()) { String all = joined(before, said); before = ""; understood(all, ""); return; }
                    if (said.isEmpty()) {
                        if (!of.asksAgain()) card.show(of.tell(R.string.nothing), Card.WRITE);
                        talks(!off && ++missed < PATIENT); if (spoken) goOn(mine);
                        return;
                    }
                    understood(said, kept);
                } });
            } catch (Line.Unknown e) { lost(R.string.unknown, part, mine);
            } catch (Exception e) { lost(R.string.away, part, mine);
            } finally { clip.delete(); }
        } });
    }

    /** It did not arrive. Who has gone on speaking meanwhile is not disturbed by it. */
    private void lost(final int why, final int part, final int mine) { screen.post(new Runnable() { public void run() { if (part != lead) return; hearing = false; if (mine == turn) card.show(of.tell(why), Card.WRITE); } }); }

    private void forget() { alive++; before = asked = ""; hearing = adding = false; }

    void stop() {
        forget(); turn++; talks(false); voice.quiet(); ear.drop(); final String old = job; job = "";
        if (!old.isEmpty()) new Thread(new Runnable() { public void run() { try { line.post("/v1/chat_jobs/" + old + "/stop", new JSONObject()); } catch (Exception e) { /* it ends by itself */ } } }).start();
    }

    /** The card was closed: nobody listens and nothing sounds any more. An answer on its way is kept in the chat. */
    void closed() { forget(); turn++; talks(false); voice.quiet(); ear.drop(); }
}
