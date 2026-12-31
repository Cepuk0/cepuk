Not ours, unchanged, both under the Apache License 2.0:
- wireguard-tunnel-1.0.20260102.jar and jni/lib/*/libwg-go.so: from com.wireguard.android:tunnel 1.0.20260102 (Maven Central), Copyright WireGuard LLC. "WireGuard" is a registered trademark of Jason A. Donenfeld.
- zxing-core-3.5.3.jar: com.google.zxing:core 3.5.3 (Maven Central), Copyright ZXing authors.

They are not in this folder: put them here before `bash build.sh` (needs the Android SDK, Java and R8). An app you build yourself carries your own key, so Android installs it only after the other one is removed.
