package com.dataviv.hrmanager;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.SystemClock;
import com.getcapacitor.Logger;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** 35 C6: duty location while the app is closed; points go to {base}/field/points/bg with the tracking key. */
public class TrackingService extends Service {

    static final String ACTION_START = "com.dataviv.hrmanager.track.START";
    static final String ACTION_STOP = "com.dataviv.hrmanager.track.STOP";
    static final String ACTION_SHOW = "com.dataviv.hrmanager.track.SHOW";
    private static final String CHANNEL = "duty_location";
    private static final int NOTE_ID = 3506;
    private static final long SEND_EVERY_MS = 5 * 60 * 1000L;
    private static final int SEND_AT = 20;
    private static final int BATCH = 500;
    private static final long FRESH_MS = 2 * 60 * 1000L;
    private static final float MIN_METERS = 100f;
    // fixes at most this often, so a 100 m move is seen before the interval
    private static final long FIX_MS = 30_000L;

    static volatile boolean running;

    private HandlerThread thread;
    private Handler handler;
    private ExecutorService sender;
    private LocationManager lm;
    private String key;
    private String base;
    private long until;
    private long intervalMs;
    private boolean firstSent;
    private long lastPointAt;
    private Location lastPoint;
    private long lastSendTry;
    private volatile boolean stopping;
    private boolean sending;
    private volatile int gen;

    private final LocationListener listener = this::onFix;
    private final Runnable tick = this::onTick;
    private final Runnable sendTick = this::onSendTick;
    private final Runnable endTick = this::onEndTick;

    /** Starts (or restarts with new settings) the service; the settings are already saved. */
    static void start(Context c) {
        Intent i = new Intent(c, TrackingService.class).setAction(ACTION_START);
        c.startForegroundService(i);
    }

    /** Stops without sending; forgets the key and the queue. */
    static void stopAndClear(Context c) {
        TrackStore.clearKey(c);
        TrackStore.clearQueue(c);
        c.stopService(new Intent(c, TrackingService.class));
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        thread = new HandlerThread("hr-track");
        thread.start();
        handler = new Handler(thread.getLooper());
        sender = Executors.newSingleThreadExecutor();
        lm = (LocationManager) getSystemService(LOCATION_SERVICE);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? ACTION_START : intent.getAction();
        if (ACTION_STOP.equals(action)) {
            if (running) handler.post(() -> finish(true, true));
            else stopSelf();
            return START_NOT_STICKY;
        }
        if (ACTION_SHOW.equals(action)) {
            if (running) notifyAgain();
            else stopSelf();
            return START_NOT_STICKY;
        }
        // startForegroundService needs startForeground even when it then stops
        boolean ok = loadSettings();
        if (!goForeground() || !ok) {
            if (running) handler.post(() -> finish(false, false));
            else shutdown(true);
            return START_NOT_STICKY;
        }
        running = true;
        stopping = false;
        gen++;
        handler.post(this::begin);
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacksAndMessages(null);
        try {
            lm.removeUpdates(listener);
        } catch (Exception ignored) {}
        sender.shutdown();
        thread.quitSafely();
        super.onDestroy();
    }

    private boolean loadSettings() {
        SharedPreferences p = TrackStore.prefs(this);
        String k = TrackStore.loadKey(this);
        String b = p.getString("base", null);
        long u = p.getLong("until", 0);
        if (k == null || b == null || u <= System.currentTimeMillis()) {
            TrackStore.clearKey(this);
            return false;
        }
        key = k;
        base = b;
        until = u;
        intervalMs = p.getInt("interval", 3) * 60_000L;
        return true;
    }

    private boolean goForeground() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTE_ID, notice(), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
            } else {
                startForeground(NOTE_ID, notice());
            }
            return true;
        } catch (Exception e) {
            // No location permission, or not allowed from the background
            Logger.error("HR Manager: could not start duty location", e);
            TrackStore.prefs(this).edit().putString("last_error", "start: " + e.getClass().getSimpleName()).apply();
            return false;
        }
    }

    private Notification notice() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        SharedPreferences p = TrackStore.prefs(this);
        String title = p.getString("title", "Location on while you are on duty");
        String text = p.getString("text", "");
        String stop = p.getString("stop", "Stop");
        if (nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Duty location", NotificationManager.IMPORTANCE_LOW);
            ch.setShowBadge(false);
            nm.createNotificationChannel(ch);
        }
        int imm = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        Intent open = new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent openPi = PendingIntent.getActivity(this, 1, open, imm);
        PendingIntent stopPi = PendingIntent.getService(this, 2, new Intent(this, TrackingService.class).setAction(ACTION_STOP), imm);
        PendingIntent showPi = PendingIntent.getService(this, 3, new Intent(this, TrackingService.class).setAction(ACTION_SHOW), imm);
        Notification.Builder b = new Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_location)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(new Notification.BigTextStyle().bigText(text))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setCategory(Notification.CATEGORY_SERVICE)
            .setContentIntent(openPi)
            .setDeleteIntent(showPi)
            .addAction(new Notification.Action.Builder(null, stop, stopPi).build());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        Notification n = b.build();
        n.flags |= Notification.FLAG_NO_CLEAR | Notification.FLAG_ONGOING_EVENT;
        return n;
    }

    /** Android 14+ lets people swipe the notice away: it comes back. */
    private void notifyAgain() {
        try {
            getSystemService(NotificationManager.class).notify(NOTE_ID, notice());
        } catch (Exception e) {
            Logger.error("HR Manager: could not show the duty notice", e);
        }
    }

    // --- on the "hr-track" thread ---

    private void begin() {
        handler.removeCallbacksAndMessages(null);
        try {
            lm.removeUpdates(listener);
        } catch (Exception ignored) {}
        if (!hasLocation()) {
            TrackStore.prefs(this).edit().putString("last_error", "no location permission").apply();
            finish(false, false);
            return;
        }
        for (String prov : new String[] { LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER }) {
            if (!lm.getAllProviders().contains(prov)) continue;
            if (prov.equals(LocationManager.NETWORK_PROVIDER) && !lm.isProviderEnabled(prov)) continue;
            try {
                lm.requestLocationUpdates(prov, Math.min(intervalMs, FIX_MS), MIN_METERS, listener, thread.getLooper());
            } catch (SecurityException | IllegalArgumentException e) {
                Logger.error("HR Manager: no updates from " + prov, e);
            }
        }
        if (lastSendTry == 0) lastSendTry = System.currentTimeMillis();
        firstSent = false;
        handler.postDelayed(tick, intervalMs);
        handler.postDelayed(sendTick, SEND_EVERY_MS);
        scheduleEnd();
        // Points left from an earlier run
        if (TrackStore.count(this) > 0) send(false, null);
    }

    private boolean hasLocation() {
        return (
            checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        );
    }

    private void scheduleEnd() {
        handler.removeCallbacks(endTick);
        handler.postDelayed(endTick, Math.max(0, until - System.currentTimeMillis()));
    }

    private boolean ended() {
        if (System.currentTimeMillis() < until) return false;
        onEndTick();
        return true;
    }

    private void onEndTick() {
        if (System.currentTimeMillis() < until) {
            scheduleEnd();
            return;
        }
        finish(true, false);
    }

    private void onFix(Location l) {
        if (stopping || ended()) return;
        long now = System.currentTimeMillis();
        boolean due = lastPoint == null || now - lastPointAt >= intervalMs * 9 / 10;
        boolean moved = lastPoint != null && l.distanceTo(lastPoint) >= Math.max(MIN_METERS, l.getAccuracy());
        if (due || moved) record(l);
    }

    private void onTick() {
        if (stopping || ended()) return;
        handler.postDelayed(tick, intervalMs);
        if (System.currentTimeMillis() - lastPointAt < intervalMs * 9 / 10) return;
        Location best = freshest();
        if (best != null) {
            record(best);
            return;
        }
        askOnce();
    }

    private void onSendTick() {
        if (stopping || ended()) return;
        handler.postDelayed(sendTick, SEND_EVERY_MS);
        if (TrackStore.count(this) > 0) send(false, null);
    }

    private Location freshest() {
        Location best = null;
        for (String prov : new String[] { LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER }) {
            try {
                Location l = lm.getLastKnownLocation(prov);
                if (l == null) continue;
                long age = (SystemClock.elapsedRealtimeNanos() - l.getElapsedRealtimeNanos()) / 1_000_000L;
                if (age > FRESH_MS) continue;
                if (lastPoint != null && l.getElapsedRealtimeNanos() <= lastPoint.getElapsedRealtimeNanos()) continue;
                if (best == null || l.getAccuracy() < best.getAccuracy()) best = l;
            } catch (SecurityException | IllegalArgumentException ignored) {}
        }
        return best;
    }

    private void askOnce() {
        String prov = lm.isProviderEnabled(LocationManager.GPS_PROVIDER)
            ? LocationManager.GPS_PROVIDER
            : lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
                ? LocationManager.NETWORK_PROVIDER
                : null;
        if (prov == null) return;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                lm.getCurrentLocation(prov, null, handler::post, l -> {
                    if (l != null && !stopping) onFix(l);
                });
            } else {
                askOnceOld(prov);
            }
        } catch (SecurityException | IllegalArgumentException e) {
            Logger.error("HR Manager: no single fix", e);
        }
    }

    @SuppressWarnings("deprecation")
    private void askOnceOld(String prov) {
        lm.requestSingleUpdate(prov, listener, thread.getLooper());
    }

    @SuppressWarnings("deprecation")
    private static boolean isMock(Location l) {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ? l.isMock() : l.isFromMockProvider();
    }

    private void record(Location l) {
        lastPoint = l;
        lastPointAt = System.currentTimeMillis();
        try {
            JSONObject p = new JSONObject();
            p.put("client_uuid", UUID.randomUUID().toString());
            p.put("lat", l.getLatitude());
            p.put("lng", l.getLongitude());
            p.put("accuracy", l.hasAccuracy() ? (double) l.getAccuracy() : JSONObject.NULL);
            p.put("captured_at", TrackStore.iso(l.getTime() > 0 ? l.getTime() : lastPointAt));
            p.put("mock", isMock(l));
            p.put("provider", LocationManager.NETWORK_PROVIDER.equals(l.getProvider()) ? "network" : "gps");
            // the first point goes at once, so the live map shows the person
            if (TrackStore.add(this, p) >= SEND_AT || !firstSent) {
                firstSent = true;
                send(false, null);
            }
        } catch (Exception e) {
            Logger.error("HR Manager: could not keep a point", e);
        }
    }

    // --- sending (on the sender thread) ---

    /** Sends the queue in batches of 500; then runs done on the "hr-track" thread. */
    private void send(boolean stopped, Runnable done) {
        if (sending && done == null) return;
        sending = true;
        lastSendTry = System.currentTimeMillis();
        final String k = key, b = base;
        final int g = gen;
        try {
            sender.execute(() -> {
                int result = sendAll(k, b, stopped);
                handler.post(() -> {
                    sending = false;
                    // A newer start replaced this run
                    if (g != gen) return;
                    if (result == 2) {
                        // The key is no longer valid
                        TrackStore.clearQueue(this);
                        finish(false, false);
                    } else if (result == 1 && !stopping) {
                        finish(false, false);
                    }
                    if (done != null) done.run();
                });
            });
        } catch (Exception e) {
            sending = false;
            if (done != null) done.run();
        }
    }

    /** 0 = sent or kept for later, 1 = off duty, 2 = key refused. */
    private int sendAll(String k, String b, boolean stopped) {
        boolean offDuty = false;
        for (int round = 0; round < 20; round++) {
            JSONArray batch = TrackStore.peek(this, BATCH);
            boolean last = batch.length() < BATCH || TrackStore.count(this) <= BATCH;
            if (batch.length() == 0 && !(stopped && round == 0)) break;
            try {
                JSONObject body = new JSONObject();
                body.put("points", batch);
                body.put("stopped", stopped && last);
                int[] code = new int[1];
                JSONObject res = post(b + "/field/points/bg", k, body, code);
                if (code[0] == 401 || code[0] == 403) {
                    error("key refused (" + code[0] + ")");
                    return 2;
                }
                if (code[0] < 200 || code[0] >= 300) {
                    error("http " + code[0]);
                    return offDuty ? 1 : 0;
                }
                Set<String> ids = new HashSet<>();
                for (int i = 0; i < batch.length(); i++) ids.add(batch.getJSONObject(i).optString("client_uuid"));
                TrackStore.remove(this, ids);
                TrackStore.prefs(this).edit().putString("last_sent_at", TrackStore.iso(System.currentTimeMillis())).remove("last_error").apply();
                if (res != null) {
                    if (res.has("on_duty") && !res.optBoolean("on_duty", true)) offDuty = true;
                    long u = TrackStore.parseIso(res.optString("until", ""));
                    final int g = gen;
                    if (u > 0) handler.post(() -> {
                        if (g == gen) newUntil(u);
                    });
                }
                if (last) break;
            } catch (Exception e) {
                error(e.getClass().getSimpleName());
                return offDuty ? 1 : 0;
            }
        }
        return offDuty ? 1 : 0;
    }

    private void error(String what) {
        TrackStore.prefs(this).edit().putString("last_error", what).apply();
    }

    private void newUntil(long u) {
        long cap = TrackStore.prefs(this).getLong("started", System.currentTimeMillis()) + TrackStore.MAX_RUN_MS;
        long v = Math.min(u, cap);
        if (v == until || stopping) return;
        until = v;
        TrackStore.prefs(this).edit().putLong("until", v).apply();
        scheduleEnd();
    }

    private static JSONObject post(String url, String key, JSONObject body, int[] code) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(20_000);
            c.setReadTimeout(20_000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("Accept", "application/json");
            c.setRequestProperty("X-Track-Key", key);
            byte[] out = body.toString().getBytes(StandardCharsets.UTF_8);
            c.setFixedLengthStreamingMode(out.length);
            try (OutputStream os = c.getOutputStream()) {
                os.write(out);
            }
            code[0] = c.getResponseCode();
            if (code[0] < 200 || code[0] >= 300) return null;
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream buf = new ByteArrayOutputStream();
                byte[] b = new byte[4096];
                int n;
                while ((n = in.read(b)) > 0 && buf.size() < 65536) buf.write(b, 0, n);
                String s = buf.toString(StandardCharsets.UTF_8.name()).trim();
                return s.startsWith("{") ? new JSONObject(s) : null;
            }
        } finally {
            c.disconnect();
        }
    }

    // --- stopping ---

    /** flush = send what is left first; pressed = the person pressed Stop. */
    private void finish(boolean flush, boolean pressed) {
        if (stopping) return;
        stopping = true;
        handler.removeCallbacks(tick);
        handler.removeCallbacks(sendTick);
        handler.removeCallbacks(endTick);
        try {
            lm.removeUpdates(listener);
        } catch (Exception ignored) {}
        if (flush && key != null && (pressed || TrackStore.count(this) > 0)) {
            send(pressed, () -> shutdown(true));
        } else {
            shutdown(true);
        }
    }

    private void shutdown(boolean clear) {
        if (clear) TrackStore.clearKey(this);
        key = null;
        running = false;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

}
