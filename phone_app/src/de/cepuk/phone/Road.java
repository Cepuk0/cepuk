package de.cepuk.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.VpnService;
import android.os.Handler;
import android.os.Looper;

import com.wireguard.android.backend.GoBackend;
import com.wireguard.android.backend.Tunnel;
import com.wireguard.config.Config;
import com.wireguard.config.Interface;
import com.wireguard.config.Peer;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.StringReader;
import java.net.HttpURLConnection;
import java.net.URL;

/** The way home from outside: a WireGuard tunnel inside this app. Only this app goes through it, and only while it is needed:
 *  at home it stays shut, and it shuts by itself when nobody has used Cepuk for a while. */
class Road {
    private static final long IDLE_MS = 10 * 60 * 1000;
    private static Road one;
    static synchronized Road of(Context any) { if (one == null) one = new Road(any.getApplicationContext()); return one; }

    private final Context of; private final SharedPreferences kept; private final GoBackend back; private final Handler later = new Handler(Looper.getMainLooper());
    private volatile boolean up; private volatile int held;
    private final Tunnel tunnel = new Tunnel() {
        @Override public String getName() { return "cepuk"; }
        @Override public void onStateChange(State now) { up = now == State.UP; }
    };

    private Road(Context of) { this.of = of; kept = of.getSharedPreferences("cepuk", Context.MODE_PRIVATE); back = new GoBackend(of); }

    boolean kept() { return !kept.getString("road", "").isEmpty(); }
    boolean isUp() { return up; }
    /** Android asks the person once whether this app may have a tunnel. */
    boolean allowed() { return VpnService.prepare(of) == null; }

    /** Takes the file or the picture of the router. False: this is none. */
    boolean take(String said) {
        try { onlyMe(said); } catch (Exception e) { return false; }
        kept.edit().putString("road", said).apply(); new Thread(new Runnable() { public void run() { shut(); } }).start(); return true;
    }
    void forget() { kept.edit().remove("road").apply(); new Thread(new Runnable() { public void run() { shut(); } }).start(); }

    /** The file as it is, but for this app alone, whatever it says about other apps. */
    private Config onlyMe(String said) throws Exception {
        Config all = Config.parse(new BufferedReader(new StringReader(said))); Interface mine = all.getInterface();
        if (all.getPeers().isEmpty() || mine.getAddresses().isEmpty()) throw new Exception("no peer");
        for (Peer other : all.getPeers()) if (!other.getEndpoint().isPresent()) throw new Exception("no address of the router");
        Interface.Builder now = new Interface.Builder().addAddresses(mine.getAddresses()).addDnsServers(mine.getDnsServers()).addDnsSearchDomains(mine.getDnsSearchDomains()).setKeyPair(mine.getKeyPair()).includeApplication(of.getPackageName());
        if (mine.getMtu().isPresent()) now.setMtu(mine.getMtu().get());
        return new Config.Builder().setInterface(now.build()).addPeers(all.getPeers()).build();
    }

    /** Makes sure that Cepuk at home can be reached: straight, or else through the tunnel. Not on the thread of the screen. */
    boolean open() { return open(turn); }
    private volatile int turn;
    /** Whoever looks for an old home stops looking, and the tunnel is shut: what comes now goes the straight way. */
    void straight() { turn++; shut(); }

    private synchronized boolean open(int mine) {
        if (mine != turn) return false;
        if (answers(up ? 4000 : 2000)) { used(); return true; }
        if (!kept() || !allowed()) return false;
        if (up) { shut(); if (answers(2000)) return true; }  // the network has changed under it
        try { back.setState(tunnel, Tunnel.State.UP, onlyMe(kept.getString("road", ""))); } catch (Exception e) { shut(); return false; }
        for (int i = 0; i < 4 && mine == turn; i++) if (answers(3000)) { used(); return true; } else try { Thread.sleep(400); } catch (InterruptedException e) { break; }
        shut(); return false;
    }

    private synchronized void shut() { later.removeCallbacks(idle); if (up) try { back.setState(tunnel, Tunnel.State.DOWN, null); } catch (Exception e) { /* it is gone already */ } }

    /** As long as the window is open the tunnel stays. */
    void hold(boolean on) { held = Math.max(0, held + (on ? 1 : -1)); used(); }
    void used() { later.removeCallbacks(idle); if (up) later.postDelayed(idle, IDLE_MS); }
    private final Runnable idle = new Runnable() { public void run() { if (held > 0) used(); else new Thread(new Runnable() { public void run() { shut(); } }).start(); } };

    /** Whether a Cepuk answers there. Another device may have the same address in a strange network: it is asked without the key. */
    private boolean answers(int patience) {
        String home = kept.getString("home", ""); if (home.isEmpty()) return false;
        HttpURLConnection line = null;
        try {
            line = (HttpURLConnection) new URL(home + "/phone/app/version").openConnection();
            line.setConnectTimeout(patience); line.setReadTimeout(patience); line.setInstanceFollowRedirects(false); line.setRequestProperty("Connection", "close");
            int code = line.getResponseCode(); InputStream in = code < 400 ? line.getInputStream() : line.getErrorStream();
            ByteArrayOutputStream all = new ByteArrayOutputStream(); byte[] some = new byte[512]; for (int n; in != null && all.size() < 4096 && (n = in.read(some)) > 0; ) all.write(some, 0, n);
            String said = all.toString("UTF-8").trim();
            // An older Cepuk does not know this address and says so in the way of its kind.
            return code == 200 && said.startsWith("{") || code == 401 && said.contains("unknown device") || code == 404 && said.contains("\"detail\"");
        } catch (Exception e) { return false; } finally { if (line != null) line.disconnect(); }
    }
}
