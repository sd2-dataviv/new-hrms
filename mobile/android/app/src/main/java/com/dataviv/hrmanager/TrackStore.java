package com.dataviv.hrmanager;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import com.getcapacitor.Logger;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeParseException;
import java.util.Set;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONArray;
import org.json.JSONObject;

/** 35 C6: the tracking settings (key encrypted with a Keystore AES-GCM key) and the offline point queue. */
final class TrackStore {

    static final String PREFS = "hrms_track";
    static final String ALIAS = "hr_track";
    static final long MAX_RUN_MS = 16L * 60 * 60 * 1000;
    static final long MAX_AGE_MS = 48L * 60 * 60 * 1000;
    static final int MAX_POINTS = 5000;
    private static final String QUEUE_FILE = "track_queue.json";
    private static final Object LOCK = new Object();
    private static JSONArray queue;

    private TrackStore() {}

    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // --- the key ---

    private static SecretKey secretKey(boolean create) throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(ALIAS)) return ((KeyStore.SecretKeyEntry) ks.getEntry(ALIAS, null)).getSecretKey();
        if (!create) return null;
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        gen.init(
            new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        );
        return gen.generateKey();
    }

    static boolean saveKey(Context c, String key) {
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, secretKey(true));
            byte[] iv = cipher.getIV();
            byte[] ct = cipher.doFinal(key.getBytes(StandardCharsets.UTF_8));
            prefs(c)
                .edit()
                .putString("key_iv", Base64.encodeToString(iv, Base64.NO_WRAP))
                .putString("key_ct", Base64.encodeToString(ct, Base64.NO_WRAP))
                .apply();
            return true;
        } catch (Exception e) {
            Logger.error("HR Manager: could not keep the tracking key", e);
            return false;
        }
    }

    static String loadKey(Context c) {
        SharedPreferences p = prefs(c);
        String iv = p.getString("key_iv", null), ct = p.getString("key_ct", null);
        if (iv == null || ct == null) return null;
        try {
            SecretKey k = secretKey(false);
            if (k == null) return null;
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, k, new GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)));
            return new String(cipher.doFinal(Base64.decode(ct, Base64.NO_WRAP)), StandardCharsets.UTF_8);
        } catch (Exception e) {
            Logger.error("HR Manager: could not read the tracking key", e);
            return null;
        }
    }

    /** Forgets the key and the settings; the last send result stays for trackingState(). */
    static void clearKey(Context c) {
        prefs(c)
            .edit()
            .remove("key_iv")
            .remove("key_ct")
            .remove("base")
            .remove("until")
            .remove("started")
            .remove("interval")
            .remove("title")
            .remove("text")
            .remove("stop")
            .apply();
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            if (ks.containsAlias(ALIAS)) ks.deleteEntry(ALIAS);
        } catch (Exception e) {
            Logger.error("HR Manager: could not remove the tracking key", e);
        }
    }

    // --- times ---

    static String iso(long ms) {
        return Instant.ofEpochMilli(ms).toString();
    }

    /** ISO-8601 to epoch ms; a time without a zone is UTC; 0 if unreadable. */
    static long parseIso(String s) {
        if (s == null || s.isEmpty()) return 0;
        try {
            return Instant.parse(s).toEpochMilli();
        } catch (DateTimeParseException e) {
            try {
                return OffsetDateTime.parse(s).toInstant().toEpochMilli();
            } catch (DateTimeParseException e2) {
                try {
                    return java.time.LocalDateTime.parse(s).toInstant(ZoneOffset.UTC).toEpochMilli();
                } catch (DateTimeParseException e3) {
                    return 0;
                }
            }
        }
    }

    // --- the queue ---

    private static File queueFile(Context c) {
        return new File(c.getApplicationContext().getFilesDir(), QUEUE_FILE);
    }

    private static JSONArray load(Context c) {
        if (queue != null) return queue;
        queue = new JSONArray();
        File f = queueFile(c);
        if (f.exists()) {
            try (FileInputStream in = new FileInputStream(f)) {
                byte[] b = new byte[(int) f.length()];
                int off = 0, n;
                while (off < b.length && (n = in.read(b, off, b.length - off)) > 0) off += n;
                queue = new JSONArray(new String(b, 0, off, StandardCharsets.UTF_8));
            } catch (Exception e) {
                Logger.error("HR Manager: the point queue was unreadable", e);
                queue = new JSONArray();
            }
        }
        return queue;
    }

    private static void save(Context c) {
        File f = queueFile(c);
        File tmp = new File(f.getPath() + ".tmp");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
            out.write(queue.toString().getBytes(StandardCharsets.UTF_8));
            out.getFD().sync();
        } catch (Exception e) {
            Logger.error("HR Manager: could not save the point queue", e);
            return;
        }
        if (!tmp.renameTo(f)) Logger.error("HR Manager: could not replace the point queue");
    }

    /** Drops points older than 48 h, then the oldest above 5000. */
    private static void prune(long now) {
        JSONArray kept = new JSONArray();
        for (int i = 0; i < queue.length(); i++) {
            JSONObject p = queue.optJSONObject(i);
            if (p == null) continue;
            long t = parseIso(p.optString("captured_at"));
            if (t > 0 && now - t <= MAX_AGE_MS) kept.put(p);
        }
        int skip = Math.max(0, kept.length() - MAX_POINTS);
        if (skip > 0) {
            JSONArray cut = new JSONArray();
            for (int i = skip; i < kept.length(); i++) cut.put(kept.opt(i));
            kept = cut;
        }
        queue = kept;
    }

    static int add(Context c, JSONObject point) {
        synchronized (LOCK) {
            load(c).put(point);
            prune(System.currentTimeMillis());
            save(c);
            return queue.length();
        }
    }

    /** Up to n of the oldest points. */
    static JSONArray peek(Context c, int n) {
        synchronized (LOCK) {
            load(c);
            prune(System.currentTimeMillis());
            JSONArray out = new JSONArray();
            for (int i = 0; i < queue.length() && i < n; i++) out.put(queue.opt(i));
            return out;
        }
    }

    static void remove(Context c, Set<String> ids) {
        synchronized (LOCK) {
            JSONArray kept = new JSONArray();
            JSONArray q = load(c);
            for (int i = 0; i < q.length(); i++) {
                JSONObject p = q.optJSONObject(i);
                if (p != null && !ids.contains(p.optString("client_uuid"))) kept.put(p);
            }
            queue = kept;
            save(c);
        }
    }

    static int count(Context c) {
        synchronized (LOCK) {
            return load(c).length();
        }
    }

    static void clearQueue(Context c) {
        synchronized (LOCK) {
            queue = new JSONArray();
            File f = queueFile(c);
            if (f.exists() && !f.delete()) save(c);
        }
    }
}
