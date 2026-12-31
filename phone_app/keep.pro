# Names stay as they are; only what nobody calls is left out (the code reader brings many kinds of codes along).
-dontobfuscate
-dontwarn androidx.annotation.**
-dontwarn javax.annotation.**
-keep class de.cepuk.phone.** { *; }
-keep class com.wireguard.** { *; }
-keepattributes *Annotation*
