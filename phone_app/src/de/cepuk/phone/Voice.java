package de.cepuk.phone;

import android.content.Context;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.LinkedBlockingQueue;

/** Cepuk's own voice from home. The next sentence is fetched while the one before it sounds. */
class Voice {
    private static final String END = "";
    private final Context of; private final Line line;
    private final Handler fetch;
    private volatile int turn;
    private MediaPlayer sounds;

    /** Which letters of the words sound now, and for how long. */
    interface Reads { void reads(String words, int from, int to, int ms); }
    private static class Piece { final String file; final int from, to; Piece(String file, int from, int to) { this.file = file; this.from = from; this.to = to; } }
    Reads reads;

    Voice(Context of, Line line) { this.of = of; this.line = line; HandlerThread one = new HandlerThread("cepuk-voice"); one.start(); fetch = new Handler(one.getLooper()); }

    static List<String> sentences(String text) {
        List<String> all = new ArrayList<>(); StringBuilder now = new StringBuilder();
        for (String one : text.split("(?<=[.!?…:])\\s+|\\n+")) {
            if (one.trim().isEmpty()) continue;
            now.append(now.length() > 0 ? " " : "").append(one.trim());
            if (now.length() >= 25) { all.add(now.toString()); now.setLength(0); }  // «Да.» alone sounds cut off
        }
        if (now.length() > 0) all.add(now.toString());
        return all;
    }

    private volatile long soundedAt;
    /** Its own voice, or the end of it, is in the air. */
    synchronized boolean sounding() { return sounds != null || System.currentTimeMillis() - soundedAt < 1500; }

    synchronized void quiet() { turn++; if (sounds != null) { try { sounds.stop(); } catch (IllegalStateException e) { /* not begun */ } sounds.release(); sounds = null; } }

    /** after: what happens when all was said; not called when it was cut off. */
    void say(final String text, final Runnable after) {
        quiet();
        final int mine = turn; final LinkedBlockingQueue<Piece> ready = new LinkedBlockingQueue<Piece>(3);
        fetch.post(new Runnable() { public void run() {
            int n = 0, begins = 0;
            try {
                for (String one : sentences(text)) {
                    if (mine != turn) return;
                    int letters = 0, ends = begins;  // the pieces are joined with other spaces than the words have
                    for (int i = 0; i < one.length(); i++) if (!Character.isWhitespace(one.charAt(i))) letters++;
                    while (ends < text.length() && letters > 0) if (!Character.isWhitespace(text.charAt(ends++))) letters--;
                    byte[] got = line.sound(new JSONObject().put("text", one));
                    if (got.length > 0 && got[0] == '{') { JSONArray parts = new JSONObject(new String(got, "UTF-8")).getJSONArray("parts"); int many = parts.length(); for (int i = 0; i < many; i++) put(ready, Base64.decode(parts.getString(i), 0), mine, n++, begins + (ends - begins) * i / many, begins + (ends - begins) * (i + 1) / many); }
                    else put(ready, got, mine, n++, begins, ends);
                    begins = ends;
                }
            } catch (Exception e) { /* without the voice the words are still to be read */ }
            try { ready.put(new Piece(END, 0, 0)); } catch (InterruptedException e) { /* the app ends */ }
        } });
        new Thread(new Runnable() { public void run() {
            try { for (Piece one; !(one = ready.take()).file.equals(END); ) { if (mine == turn) play(one, text, mine); new File(one.file).delete(); } } catch (InterruptedException e) { return; }
            if (mine == turn && after != null) after.run();
        } }).start();
    }

    private void put(LinkedBlockingQueue<Piece> ready, byte[] sound, int mine, int n, int from, int to) throws Exception {
        File file = new File(of.getCacheDir(), "say" + mine + "-" + n + ".wav");
        try (FileOutputStream out = new FileOutputStream(file)) { out.write(sound); }
        ready.put(new Piece(file.getPath(), from, to));
    }

    private void play(Piece piece, String text, int mine) throws InterruptedException {
        final Object ended = new Object(); final boolean[] over = {false};
        MediaPlayer one = new MediaPlayer();
        try {
            one.setDataSource(piece.file); one.prepare();
            one.setOnCompletionListener(new MediaPlayer.OnCompletionListener() { public void onCompletion(MediaPlayer p) { synchronized (ended) { over[0] = true; ended.notify(); } } });
            synchronized (this) { if (mine != turn) { one.release(); return; } sounds = one; one.start(); }
            if (reads != null) reads.reads(text, piece.from, piece.to, one.getDuration());
            synchronized (ended) { while (!over[0] && mine == turn) ended.wait(200); }
        } catch (java.io.IOException | IllegalStateException e) { /* this sentence stays silent */ }
        synchronized (this) { if (sounds == one) { sounds = null; one.release(); } soundedAt = System.currentTimeMillis(); }
    }
}
