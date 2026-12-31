package de.cepuk.phone;

import android.content.Context;
import android.media.MediaRecorder;
import android.os.Handler;
import android.os.Looper;

import java.io.File;

/** Records one thing the person says: from the touch until they are silent. Never by itself. */
class Ear {
    interface Heard { void clip(File clip, double seconds); void nothing(); void level(int loud); }

    private static final int LOUD = 1500, STILL_LOUD = 1100, QUIET_MS = 1400, THINKING_MS = 2000, SHORT_MS = 1500, PATIENCE_MS = 7000, LONGEST_MS = 60000;
    private final Context of; private final Handler look = new Handler(Looper.getMainLooper());
    private MediaRecorder on; private File clip; private Heard tell;
    private long began, spokeAt, firstAt; private boolean spoke; private int loudInARow;
    private final int[] lately = new int[40]; private int ticks;  // the last four seconds
    private double best;  // how loud this person speaks, over 0.8 s

    Ear(Context of) { this.of = of; }
    boolean listens() { return on != null; }
    /** Whether something was said already since it listens. */
    boolean heard() { return on != null && spoke; }

    boolean begin(Heard to) {
        drop(); tell = to; clip = new File(of.getCacheDir(), "phone_" + System.currentTimeMillis() + ".m4a");
        on = new MediaRecorder();
        try {
            on.setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION); on.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4); on.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            on.setAudioChannels(1); on.setAudioSamplingRate(16000); on.setAudioEncodingBitRate(48000); on.setOutputFile(clip.getPath()); on.prepare(); on.start();
        } catch (Exception e) { drop(); return false; }
        began = System.currentTimeMillis(); spoke = false; ticks = 0; loudInARow = 0; best = 0; look.postDelayed(tick, 400);  // first the microphone wakes up, and the tap on the glass is over
        return true;
    }

    private final Runnable tick = new Runnable() { public void run() {
        if (on == null) return;
        long now = System.currentTimeMillis(); int loud = on.getMaxAmplitude();
        lately[ticks++ % lately.length] = loud; tell.level(loud);
        // The noise around: between two words even a quick talker is as quiet as the room, or the car. The voice itself never counts as noise.
        int[] all = java.util.Arrays.copyOf(lately, Math.min(ticks, lately.length)); java.util.Arrays.sort(all); int noise = all[all.length / 5];
        // In the car the phone turns itself louder as soon as nobody speaks: the noise then looks like a voice. So who speaks is measured by how loud they spoke.
        if (spoke) best = Math.max(best, mean(8));
        boolean voice = spoke ? mean(3) > Math.max(STILL_LOUD, Math.max(best * 0.45, noise * 1.3)) : loud > Math.max(LOUD, noise * 1.9) && ticks >= 8 || loud > LOUD && all[0] < 700 && loud > 2 * all[0] && ticks < 8;
        loudInARow = voice ? loudInARow + 1 : 0;
        if (loudInARow >= (spoke ? 1 : 3)) { if (!spoke) firstAt = now; spoke = true; spokeAt = now; }
        // «Ja» is answered at once; who says a whole sentence may think in the middle of it.
        if (spoke && now - spokeAt > (spokeAt - firstAt < SHORT_MS ? QUIET_MS : THINKING_MS) || now - began > LONGEST_MS) { end(); return; }
        if (!spoke && now - began > PATIENCE_MS) { Heard to = tell; drop(); to.nothing(); return; }
        look.postDelayed(this, 100);
    } };

    private double mean(int of) { int many = Math.min(of, ticks); double all = 0; for (int i = 1; i <= many; i++) all += lately[(ticks - i) % lately.length]; return many == 0 ? 0 : all / many; }

    /** Enough: what was said goes home. */
    void end() {
        if (on == null) return;
        MediaRecorder one = on; on = null; File said = clip; double seconds = (System.currentTimeMillis() - began) / 1000.0;
        try { one.stop(); } catch (RuntimeException e) { said = null; }
        one.release();
        if (said != null && seconds > 0.6) tell.clip(said, seconds); else { if (said != null) said.delete(); tell.nothing(); }
    }

    void drop() { if (on == null) return; MediaRecorder one = on; on = null; try { one.stop(); } catch (RuntimeException e) { /* nothing was recorded */ } one.release(); if (clip != null) clip.delete(); }
}
