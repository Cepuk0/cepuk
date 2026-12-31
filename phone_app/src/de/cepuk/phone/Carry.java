package de.cepuk.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.IBinder;
import android.os.ParcelFileDescriptor;
import android.os.PowerManager;
import android.provider.OpenableColumns;

import java.io.FileInputStream;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Carries shared files home, piece by piece, with the phone in the pocket. A broken line is only a pause. */
public class Carry extends Service {
    private static final int PIECE = 256 * 1024;
    private final ExecutorService one = Executors.newSingleThreadExecutor();
    private volatile boolean stopped; private NotificationManager bar; private PowerManager.WakeLock awake; private Line line;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        line = new Line(this); bar = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        bar.createNotificationChannel(new NotificationChannel("carry", getString(R.string.carry_about), NotificationManager.IMPORTANCE_LOW));
        awake = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "cepuk:carry"); awake.setReferenceCounted(false);
    }

    @Override public int onStartCommand(final Intent what, int flags, final int number) {
        startForeground(1, note(getString(R.string.carries), -1, true));
        if (what == null || "stop".equals(what.getAction())) { stopped = true; one.shutdownNow(); stopForeground(true); stopSelf(); return START_NOT_STICKY; }
        one.execute(new Runnable() { public void run() {
            awake.acquire();
            try {
                ClipData files = what.getClipData();
                for (int i = 0; files != null && i < files.getItemCount() && !stopped; i++) carry(files.getItemAt(i).getUri(), number * 100 + i);
            } finally { awake.release(); if (!stopped) { stopForeground(true); stopSelf(number); } }
        } });
        return START_REDELIVER_INTENT;
    }

    @Override public void onDestroy() { stopped = true; one.shutdownNow(); if (awake.isHeld()) awake.release(); }

    private void carry(Uri file, int number) {
        String name = "file";
        try (Cursor told = getContentResolver().query(file, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) { if (told != null && told.moveToFirst() && told.getString(0) != null) name = told.getString(0); } catch (Exception e) { /* it goes without its name */ }
        try (ParcelFileDescriptor open = getContentResolver().openFileDescriptor(file, "r"); FileInputStream in = new FileInputStream(open.getFileDescriptor())) {
            FileChannel from = in.getChannel(); long whole = from.size(), at = -1; int broken = 0; line.lies = ""; String mark = mark(from, name, whole);
            while (at < whole && !stopped) {
                try {
                    if (at < 0) at = line.carried(mark, whole);
                    else {
                        ByteBuffer some = ByteBuffer.allocate((int) Math.min(PIECE, whole - at));
                        while (some.hasRemaining() && from.read(some, at + some.position()) > 0) ;
                        at = line.carry(mark, name, at, whole, some.array());
                    }
                    broken = 0; show(name + "\n" + mega(at) + " / " + mega(whole) + " MB", (int) (1000 * at / Math.max(1, whole)));
                } catch (Line.Unknown e) { last(number, getString(R.string.unknown)); return;
                } catch (Line.Refused e) { last(number, getString(R.string.carry_refused, name)); return;
                } catch (Exception e) {  // no line: wait and go on where it stopped
                    show(getString(R.string.carry_waits) + "\n" + name + (at > 0 ? ", " + mega(at) + " / " + mega(whole) + " MB" : ""), at < 0 ? -1 : (int) (1000 * at / Math.max(1, whole)));
                    at = -1; Thread.sleep(Math.min(30, 2 + 3 * broken++) * 1000);
                }
            }
            if (!stopped) last(number, getString(R.string.carry_done, name) + "\n" + getString(R.string.carry_ask), line.lies);
        } catch (InterruptedException e) { /* the person stopped it */
        } catch (Exception e) { last(number, getString(R.string.carry_refused, name)); }
    }

    private static String mega(long bytes) { return String.format(java.util.Locale.getDefault(), bytes < 10485760 ? "%.1f" : "%.0f", bytes / 1048576.0); }

    /** The same file has the same mark, whenever it is shared again: it goes on, it does not begin anew. */
    private static String mark(FileChannel from, String name, long whole) throws Exception {
        MessageDigest all = MessageDigest.getInstance("SHA-256"); all.update((name + "/" + whole).getBytes("UTF-8"));
        for (long at : new long[]{0, whole / 2, Math.max(0, whole - 65536)}) { ByteBuffer some = ByteBuffer.allocate(65536); from.read(some, at); all.update(some.array(), 0, some.position()); }
        StringBuilder out = new StringBuilder(); for (byte b : all.digest()) out.append(String.format("%02x", b)); return out.substring(0, 40);
    }

    private void show(String words, int done) { if (!stopped) bar.notify(1, note(words, done, true)); }
    private void last(int number, String words) { last(number, words, null); }
    /** lies: where the file is now. A touch opens the chat with this file, ready to be asked about. */
    private void last(int number, String words, String lies) {
        Notification all = note(words, -1, false);
        if (lies != null) all.contentIntent = PendingIntent.getActivity(this, 1000 + number, new Intent(this, Start.class).putExtra("to", lies.isEmpty() ? "/" : "/?file=" + Uri.encode(lies)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        bar.notify(1000 + number, all);
    }

    private Notification note(String words, int done, boolean runs) {
        String[] two = words.split("\n", 2);
        Notification.Builder all = new Notification.Builder(this, "carry").setSmallIcon(R.drawable.send).setContentTitle(two[0]).setContentText(two.length > 1 ? two[1] : "").setOnlyAlertOnce(true).setOngoing(runs).setAutoCancel(!runs);
        if (runs) {
            all.setProgress(1000, Math.max(0, done), done < 0);
            PendingIntent stop = PendingIntent.getForegroundService(this, 0, new Intent(this, Carry.class).setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
            all.addAction(new Notification.Action.Builder(null, getString(R.string.stop), stop).build());
        }
        return all.build();
    }
}
