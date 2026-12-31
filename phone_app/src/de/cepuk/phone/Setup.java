package de.cepuk.phone;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** The page of the settings: where Cepuk lives, and the access for the round helper. */
public class Setup extends Activity {
    private static final int LIT = Color.rgb(95, 220, 245), TEXT = Color.rgb(238, 238, 238), SOFT = Color.rgb(154, 170, 177);
    private static final int SCAN_HOME = 1, SCAN_ROAD = 2, FILE_ROAD = 3, ALLOW_ROAD = 4;
    private TextView trouble, access, road; private Button allow, go, roadScan, roadFile, roadGone;

    @Override protected void onCreate(Bundle old) {
        super.onCreate(old);
        final SharedPreferences kept = getSharedPreferences("cepuk", MODE_PRIVATE);
        getWindow().setStatusBarColor(Color.rgb(11, 11, 11)); getWindow().setNavigationBarColor(Color.rgb(11, 11, 11));
        LinearLayout page = new LinearLayout(this); page.setOrientation(LinearLayout.VERTICAL); page.setPadding(dp(18), dp(22), dp(18), dp(22));
        ImageView sign = new ImageView(this); sign.setImageResource(R.drawable.sign);
        LinearLayout.LayoutParams middle = new LinearLayout.LayoutParams(dp(76), dp(76)); middle.gravity = Gravity.CENTER_HORIZONTAL; page.addView(sign, middle);

        LinearLayout house = part(page, R.string.part_home);
        button(house, R.string.scan_home, false).setOnClickListener(new View.OnClickListener() { public void onClick(View v) { startActivityForResult(new Intent(Setup.this, Scan.class), SCAN_HOME); } });
        final EditText home = field(house, R.string.home, kept.getString("home", "http://"));
        home.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        final EditText code = field(house, R.string.code, "");
        trouble = words(house, "", 16, Color.rgb(255, 179, 179)); trouble.setVisibility(View.GONE);
        go = button(house, R.string.go, true);
        go.setOnClickListener(new View.OnClickListener() { public void onClick(View v) {
            String where = House.of(home.getText().toString());
            if (where.isEmpty()) { says(R.string.home_wrong); return; }
            if (!where.equals(kept.getString("home", ""))) kept.edit().remove("key").apply();  // the key of one house is shown to no other
            kept.edit().putString("home", where).apply();
            final String key = code.getText().toString().trim(); code.setText("");
            if (key.isEmpty()) { opens(); return; }
            go.setEnabled(false);
            new Thread(new Runnable() { public void run() {
                int wrong = 0;
                try { new Line(Setup.this).join(key); } catch (Line.Unknown e) { wrong = R.string.unknown; } catch (Exception e) { wrong = R.string.away; }
                final int said = wrong; runOnUiThread(new Runnable() { public void run() { go.setEnabled(true); if (said == 0) opens(); else says(said); } });
            } }).start();
        } });

        LinearLayout helper = part(page, R.string.part_helper);
        access = words(helper, "", 16, SOFT);
        allow = button(helper, R.string.allow, false);
        allow.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)); } });
        LinearLayout outside = part(page, R.string.part_road);
        road = words(outside, "", 16, SOFT);
        roadScan = button(outside, R.string.road_scan, false); roadFile = button(outside, R.string.road_file, false); roadGone = button(outside, R.string.road_forget, false);
        roadScan.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { startActivityForResult(new Intent(Setup.this, Scan.class), SCAN_ROAD); } });
        roadFile.setOnClickListener(new View.OnClickListener() { public void onClick(View v) {
            if (Road.of(Setup.this).kept()) { asksForRoad(); return; }
            try { startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), FILE_ROAD); } catch (android.content.ActivityNotFoundException e) { says(R.string.road_wrong); }
        } });
        roadGone.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { Road.of(Setup.this).forget(); shows(); } });
        ScrollView all = new ScrollView(this); all.setBackgroundColor(Color.rgb(11, 11, 11)); all.setFillViewport(true); all.addView(page); setContentView(all);
        page.setFocusableInTouchMode(true); page.requestFocus();  // the keyboard stays away until a field is touched
    }

    @Override protected void onResume() {
        super.onResume();
        access.setText(Helper.here != null ? R.string.ready : R.string.helper_about);
        allow.setVisibility(Helper.here != null ? View.GONE : View.VISIBLE);
        shows();
    }

    private void shows() {
        Road one = Road.of(this); boolean has = one.kept();
        road.setText(has ? one.allowed() ? R.string.road_ready : R.string.road_not_allowed : strange ? R.string.road_wrong : R.string.road_about);
        roadScan.setVisibility(has ? View.GONE : View.VISIBLE); roadGone.setVisibility(has ? View.VISIBLE : View.GONE);
        roadFile.setText(has && !one.allowed() ? R.string.road_allow : R.string.road_file); roadFile.setVisibility(has && one.allowed() ? View.GONE : View.VISIBLE);
    }

    @Override protected void onActivityResult(int asked, int how, Intent got) {
        if (asked == ALLOW_ROAD) { shows(); return; }
        if (how != RESULT_OK || got == null) return;
        String said = String.valueOf(got.getStringExtra("said"));
        if (asked == FILE_ROAD) { chooses(read(got.getData())); return; }
        if (asked == SCAN_HOME && !said.contains("[Interface]")) {  // the code on the screen of the computer: the address, and behind # the code for one device
            String[] two = said.split("#", 2); android.net.Uri at = android.net.Uri.parse(two[0]); String where = House.of(at.getScheme() + "://" + at.getEncodedAuthority());
            if (where.isEmpty() || at.getPath() == null || !at.getPath().startsWith("/phone")) { says(R.string.scan_other); return; }
            android.net.Uri.Builder link = new android.net.Uri.Builder().scheme("cepuk").authority("join").appendQueryParameter("home", where); if (two.length > 1) link.appendQueryParameter("code", two[1]);
            startActivity(new Intent(Intent.ACTION_VIEW, link.build(), this, Start.class)); finish(); return;
        }
        takes(said);
    }

    private boolean strange;  // the last file or picture was none: said until the next one
    private void takes(String said) {
        strange = !Road.of(this).take(said); if (strange) { shows(); return; }
        shows(); asksForRoad();
    }

    /** The WireGuard app gives all its connections in one zip: with more than one the person says which. */
    private void chooses(final java.util.Map<String, String> all) {
        if (all.size() < 2) { takes(all.isEmpty() ? "" : all.values().iterator().next()); return; }
        final String[] names = all.keySet().toArray(new String[0]);
        new android.app.AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(R.string.road_which)
            .setItems(names, new android.content.DialogInterface.OnClickListener() { public void onClick(android.content.DialogInterface d, int which) { takes(all.get(names[which])); } }).show();
    }

    private void asksForRoad() { Intent ask = android.net.VpnService.prepare(this); if (ask != null) startActivityForResult(ask, ALLOW_ROAD); }

    private static final int MOST = 65536;
    /** What the file says, or every .conf of a zip under its name. Nothing is unpacked onto the phone. */
    private java.util.Map<String, String> read(android.net.Uri file) {
        java.util.Map<String, String> all = new java.util.TreeMap<>();
        if (file == null || !"content".equals(file.getScheme())) return all;
        try (java.io.InputStream in = getContentResolver().openInputStream(file)) {
            byte[] whole = some(in);
            if (whole.length < 4 || whole[0] != 'P' || whole[1] != 'K') { all.put("", new String(whole, "UTF-8")); return all; }
            java.util.zip.ZipInputStream zip = new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(whole));
            for (java.util.zip.ZipEntry one; all.size() < 50 && (one = zip.getNextEntry()) != null; ) {
                String name = one.getName().substring(one.getName().lastIndexOf('/') + 1);
                if (!one.isDirectory() && name.toLowerCase(java.util.Locale.ROOT).endsWith(".conf")) all.put(name.substring(0, name.length() - 5), new String(some(zip), "UTF-8"));
            }
        } catch (Exception e) { all.clear(); }
        return all;
    }
    private static byte[] some(java.io.InputStream in) throws java.io.IOException {
        java.io.ByteArrayOutputStream all = new java.io.ByteArrayOutputStream(); byte[] some = new byte[4096];
        for (int n; (n = in.read(some)) > 0; ) { if (all.size() + n > MOST) throw new java.io.IOException("too big"); all.write(some, 0, n); }
        return all.toByteArray();
    }

    static String name(android.content.Context of) { try { return of.getPackageManager().getPackageInfo(of.getPackageName(), 0).versionName; } catch (android.content.pm.PackageManager.NameNotFoundException e) { return "0"; } }
    static int version(android.content.Context of) { try { return of.getPackageManager().getPackageInfo(of.getPackageName(), 0).versionCode; } catch (android.content.pm.PackageManager.NameNotFoundException e) { return 0; } }

    private void says(int what) { trouble.setText(what); trouble.setVisibility(View.VISIBLE); }
    private void opens() { startActivity(new Intent(this, Start.class).putExtra("anew", true)); finish(); }

    private int dp(int one) { return Math.round(one * getResources().getDisplayMetrics().density); }
    private GradientDrawable shape(int inside, int edge, int round) { GradientDrawable one = new GradientDrawable(); one.setColor(inside); one.setCornerRadius(dp(round)); one.setStroke(dp(1), edge); return one; }

    private LinearLayout part(LinearLayout page, int name) {
        LinearLayout one = new LinearLayout(this); one.setOrientation(LinearLayout.VERTICAL); one.setPadding(dp(16), dp(14), dp(16), dp(16)); one.setBackground(shape(Color.rgb(18, 24, 27), Color.rgb(36, 74, 85), 18));
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(-1, -2); at.topMargin = dp(18); page.addView(one, at);
        words(one, getString(name), 20, TEXT); return one;
    }
    private TextView words(LinearLayout in, String said, int size, int colour) { TextView one = new TextView(this); one.setText(said); one.setTextSize(size); one.setTextColor(colour); one.setPadding(0, dp(4), 0, dp(4)); in.addView(one); return one; }
    private Button button(LinearLayout in, int said, boolean lit) {
        Button one = new Button(this); one.setText(said); one.setAllCaps(false); one.setTextSize(17); one.setTextColor(lit ? Color.rgb(216, 248, 255) : TEXT); one.setStateListAnimator(null); one.setPadding(dp(14), dp(12), dp(14), dp(12));
        one.setBackground(shape(lit ? Color.rgb(17, 48, 58) : Color.rgb(31, 38, 41), lit ? LIT : Color.rgb(58, 72, 78), 12));
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(-1, -2); at.topMargin = dp(12); in.addView(one, at); return one;
    }
    private EditText field(LinearLayout in, int name, String value) {
        words(in, getString(name), 15, SOFT);
        EditText one = new EditText(this); one.setText(value); one.setContentDescription(getString(name)); one.setTextColor(TEXT); one.setTextSize(17); one.setSingleLine(true); one.setPadding(dp(12), dp(11), dp(12), dp(11)); one.setBackground(shape(Color.rgb(12, 15, 17), Color.rgb(48, 60, 66), 10));
        in.addView(one, new LinearLayout.LayoutParams(-1, -2)); return one;
    }
}
