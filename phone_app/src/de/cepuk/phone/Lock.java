package de.cepuk.phone;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Intent;
import android.os.Bundle;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.spec.ECGenParameterSpec;

/** Opens the devices of the home for one session: Android asks for the fingerprint or PIN, and only then the key in its
 *  safe memory signs the question of the home. The app never sees the finger or the PIN. */
public class Lock extends Activity {
    interface Told { void lock(String how); }
    static Told tell;
    private static final String MINE = "cepuk-lock";
    private boolean said;

    @Override protected void onCreate(Bundle old) {
        super.onCreate(old);
        if (old != null) return;  // Android's own question is open already
        KeyguardManager guard = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        Intent ask = guard.isDeviceSecure() ? guard.createConfirmDeviceCredentialIntent(getString(R.string.lock_title), getString(R.string.lock_why)) : null;
        if (ask == null) done("none"); else startActivityForResult(ask, 1);
    }

    @Override protected void onActivityResult(int asked, int how, Intent got) {
        if (how != RESULT_OK) { done("no"); return; }
        final Line line = new Line(this);
        new Thread(new Runnable() { public void run() { final String came = signs(line); runOnUiThread(new Runnable() { public void run() { done(came); } }); } }).start();
    }

    private static String signs(Line line) {
        for (int i = 0; i < 2; i++) try {
            String asked = line.post("/computers/challenge", new JSONObject()).getString("challenge");
            KeyStore safe = KeyStore.getInstance("AndroidKeyStore"); safe.load(null);
            if (i == 1 || !safe.containsAlias(MINE)) makes();  // the second time: the old one is worth nothing since the lock of the phone was changed
            Signature hand = Signature.getInstance("SHA256withECDSA"); hand.initSign((PrivateKey) safe.getKey(MINE, null)); hand.update(asked.getBytes("UTF-8"));
            JSONObject told = line.post("/computers/unlock", new JSONObject().put("signature", b64(hand.sign())).put("public", b64(safe.getCertificate(MINE).getPublicKey().getEncoded())));
            return told.optBoolean("ok") ? "ok" : told.optString("why", "no");
        } catch (java.security.GeneralSecurityException e) { /* once more with a new key */ } catch (Exception e) { return "no"; }
        return "no";
    }

    private static void makes() throws java.security.GeneralSecurityException {
        KeyPairGenerator maker = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
        maker.initialize(new KeyGenParameterSpec.Builder(MINE, KeyProperties.PURPOSE_SIGN).setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256).setUserAuthenticationRequired(true).setUserAuthenticationValidityDurationSeconds(30).build());
        maker.generateKeyPair();
    }
    private static String b64(byte[] what) { return Base64.encodeToString(what, Base64.NO_WRAP); }

    private void done(String how) { if (said) return; said = true; Told to = tell; tell = null; finish(); overridePendingTransition(0, 0); if (to != null) to.lock(how); }
    @Override protected void onDestroy() { super.onDestroy(); if (isFinishing()) done("no"); }
}
