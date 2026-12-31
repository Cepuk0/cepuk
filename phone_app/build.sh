#!/usr/bin/env bash
set -euo pipefail; cd "$(dirname "$0")"; S=~/Android/Sdk; B=$S/build-tools/34.0.0; J=$S/platforms/android-34/android.jar; rm -rf out; mkdir -p out/c out/gen
$B/aapt2 compile --dir res -o out/res.zip; $B/aapt2 link -I $J --manifest AndroidManifest.xml --java out/gen -o out/a.apk out/res.zip
javac -nowarn -source 8 -target 8 -cp "$J:$(ls libs/*.jar | paste -sd:)" -d out/c $(find src out/gen -name '*.java') 2>&1 | grep -v "^warning\|^Note\|warnings$" || true
java -cp ~/Android/r8/r8-8.9.35.jar com.android.tools.r8.R8 --release --min-api 26 --lib $J --pg-conf keep.pro --output out $(find out/c -name '*.class') libs/*.jar; (cd out && zip -q a.apk classes.dex); (cd libs/jni && zip -qr ../../out/a.apk lib); $B/zipalign -f 4 out/a.apk out/b.apk
K=${CEPUK_PHONE_KEY:-$HOME/.config/cepuk-phone/debug.jks}; P=$(dirname "$K")/pass  # the key and its password never lie beside the source
[ -f "$P" ] || { mkdir -p -m 700 "$(dirname "$K")"; (umask 077; head -c 24 /dev/urandom | base64 > "$P"); }
[ -f "$K" ] || keytool -genkeypair -keystore "$K" -storepass:file "$P" -keypass:file "$P" -alias a -keyalg RSA -keysize 3072 -validity 9000 -dname CN=Cepuk 2>/dev/null
$B/apksigner sign --ks "$K" --ks-pass "file:$P" --out out/cepuk-phone.apk out/b.apk; ls -l out/cepuk-phone.apk
