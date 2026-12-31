package de.cepuk.phone;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;

import java.util.ArrayList;

/** "Share → Cepuk": shows nothing, hands the files on and is gone. */
public class Give extends Activity {
    @Override protected void onCreate(Bundle old) {
        super.onCreate(old);
        Intent got = getIntent(); ArrayList<Uri> all = new ArrayList<>();
        if (Intent.ACTION_SEND_MULTIPLE.equals(got.getAction())) { ArrayList<Uri> some = got.getParcelableArrayListExtra(Intent.EXTRA_STREAM); if (some != null) all.addAll(some); }
        else { Uri one = got.getParcelableExtra(Intent.EXTRA_STREAM); if (one != null) all.add(one); }
        all.removeAll(java.util.Collections.singleton(null));
        for (int i = all.size() - 1; i >= 0; i--) if (!"content".equals(all.get(i).getScheme())) all.remove(i);  // never a path into the app itself
        if (!all.isEmpty() && getSharedPreferences("cepuk", MODE_PRIVATE).getString("home", "").length() > 9) {
            ClipData files = ClipData.newRawUri("", all.get(0)); for (int i = 1; i < all.size(); i++) files.addItem(new ClipData.Item(all.get(i)));
            Intent carry = new Intent(this, Carry.class).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION); carry.setClipData(files);
            startForegroundService(carry); Toast.makeText(this, R.string.carries, Toast.LENGTH_LONG).show();
        } else Toast.makeText(this, all.isEmpty() ? R.string.carry_none : R.string.carry_home, Toast.LENGTH_LONG).show();
        finish();
    }
}
