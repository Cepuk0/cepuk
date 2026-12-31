package de.cepuk.phone;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.Camera;
import android.os.Bundle;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

/** Reads one code with the camera and gives its words back. No picture is kept. */
@SuppressWarnings("deprecation")
public class Scan extends Activity implements SurfaceHolder.Callback, Camera.PreviewCallback {
    private Camera eye; private SurfaceView window; private volatile boolean reading, done, ready;

    @Override protected void onCreate(Bundle old) {
        super.onCreate(old);
        FrameLayout all = new FrameLayout(this); all.setBackgroundColor(Color.BLACK);
        window = new SurfaceView(this); all.addView(window, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER)); window.getHolder().addCallback(this);
        TextView said = new TextView(this); said.setText(R.string.scan_hint); said.setTextSize(18); said.setTextColor(Color.WHITE); said.setGravity(Gravity.CENTER); said.setBackgroundColor(Color.argb(150, 0, 0, 0)); said.setPadding(40, 36, 40, 36);
        all.addView(said, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP)); setContentView(all);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
    }
    @Override public void onRequestPermissionsResult(int asked, String[] what, int[] given) { if (given.length > 0 && given[0] == PackageManager.PERMISSION_GRANTED) opens(); else finish(); }
    @Override public void surfaceCreated(SurfaceHolder on) { ready = true; opens(); }
    @Override public void surfaceChanged(SurfaceHolder on, int how, int wide, int high) { }
    @Override public void surfaceDestroyed(SurfaceHolder on) { ready = false; shuts(); }

    private void opens() {
        if (!ready || eye != null || checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return;
        try {
            eye = Camera.open(0); Camera.Parameters how = eye.getParameters(); Camera.Size best = null;
            for (Camera.Size one : how.getSupportedPreviewSizes()) if (one.width <= 1920 && (best == null || one.width * one.height > best.width * best.height)) best = one;
            if (best != null) how.setPreviewSize(best.width, best.height);
            if (how.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) how.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            eye.setParameters(how); Camera.CameraInfo about = new Camera.CameraInfo(); Camera.getCameraInfo(0, about); int turned = getWindowManager().getDefaultDisplay().getRotation() * 90;
            int turn = (about.orientation - turned + 360) % 360; eye.setDisplayOrientation(turn);
            if (best != null) {  // the picture keeps its form
                boolean tall = turn % 180 != 0; int wide = getWindow().getDecorView().getWidth(), w = tall ? best.height : best.width, h = tall ? best.width : best.height;
                if (wide > 0) window.setLayoutParams(new FrameLayout.LayoutParams(wide, wide * h / w, Gravity.CENTER));
            }
            eye.setPreviewDisplay(window.getHolder()); eye.setPreviewCallback(this); eye.startPreview();
        } catch (Exception e) { shuts(); Toast.makeText(this, R.string.scan_blind, Toast.LENGTH_LONG).show(); finish(); }
    }
    private void shuts() { if (eye != null) { eye.setPreviewCallback(null); eye.release(); eye = null; } }

    @Override public void onPreviewFrame(final byte[] seen, Camera from) {
        if (reading || done || seen == null) return;
        reading = true; final Camera.Size size = from.getParameters().getPreviewSize(); final byte[] mine = seen.clone();
        new Thread(new Runnable() { public void run() {
            try {
                final String said = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(new PlanarYUVLuminanceSource(mine, size.width, size.height, 0, 0, size.width, size.height, false)))).getText();
                if (!done) { done = true; runOnUiThread(new Runnable() { public void run() { setResult(RESULT_OK, new Intent().putExtra("said", said)); finish(); } }); }
            } catch (Exception e) { /* no code in this picture */ } finally { reading = false; }
        } }).start();
    }
    @Override protected void onPause() { super.onPause(); shuts(); }
    @Override protected void onResume() { super.onResume(); opens(); }
}
