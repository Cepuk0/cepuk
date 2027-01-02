package de.cepuk.phone;

import android.content.Context;
import android.media.AudioManager;
import android.os.Handler;

/** Whether the person is on the phone or listens to something else: then Cepuk is silent, hears nothing and waits. */
class Around {
    static final int NOTHING = 0, SOUND = 1, CALL = 2;
    interface Told { boolean busy(); void changed(int before, int now); }
    private final AudioManager all; private final Voice own; private final Handler screen; private final Told tell;
    private volatile int now = NOTHING; private int same, seen; private boolean looks;

    Around(Context of, Voice own, Handler screen, Told tell) { all = (AudioManager) of.getSystemService(Context.AUDIO_SERVICE); this.own = own; this.screen = screen; this.tell = tell; }

    private int heard() { return all.getMode() != AudioManager.MODE_NORMAL ? CALL : all.isMusicActive() && !own.sounding() ? SOUND : NOTHING; }

    boolean call() { return all.getMode() != AudioManager.MODE_NORMAL; }
    /** Asked before it speaks or opens the ear; from then on it looks by itself until the card is closed. */
    int now() { if (!looks) { looks = true; now = seen = heard(); screen.postDelayed(look, 500); } return call() ? CALL : now; }

    private final Runnable look = new Runnable() { public void run() {
        if (!tell.busy()) { looks = false; now = NOTHING; return; }
        int is = heard(); same = is == seen ? same + 1 : 0; seen = is;
        // A call counts at once; a sound, and the end of both, only after a moment: a signal of the phone is no music.
        if (is != now && (is == CALL || same >= 2)) { int before = now; now = is; tell.changed(before, is); }
        screen.postDelayed(this, 500);
    } };
}
