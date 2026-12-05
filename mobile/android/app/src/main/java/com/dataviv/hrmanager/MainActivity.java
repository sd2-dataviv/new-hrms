package com.dataviv.hrmanager;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebStorage;
import android.webkit.WebView;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.BridgeWebViewClient;
import com.getcapacitor.CapConfig;
import com.getcapacitor.Logger;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.json.JSONObject;

/**
 * Roadmap 34 E2: the HR Manager phone app. With no company chosen it shows the bundled start screen (www/index.html);
 * once chosen, the company's own HRMS site is the app (its screens always match its server's version).
 * window.HRShell lets those pages ask for the app's version, change company, retry and run duty location (35 C6).
 */
public class MainActivity extends BridgeActivity {

    static final String PREFS = "hrms_shell";
    static final String KEY = "company_url";
    private static final String LOCAL = "https://localhost";
    private ActivityResultLauncher<String[]> trackPerms;

    static String shellFileType(String path) {
        if (path == null) return null;
        switch (path) {
            case "/style.css":
                return "text/css";
            case "/i18n.js":
            case "/offline.js":
            case "/shell.js":
                return "text/javascript";
            default:
                return null;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        String company = getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY, null);
        if (company != null) {
            CapConfig c = companyConfig(company);
            if (c != null) config = c;
        }
        super.onCreate(savedInstanceState);
        trackPerms = registerForActivityResult(new ActivityResultContracts.RequestMultiplePermissions(), r -> onTrackPerms());
    }

    @Override
    public void onDestroy() {
        WebView w = bridge == null ? null : bridge.getWebView();
        super.onDestroy();
        // Capacitor leaves the old page running after recreate(): stop it (an old company's timers and session)
        if (w != null) {
            w.stopLoading();
            w.destroy();
        }
    }

    @Override
    protected void load() {
        // The WebView exists (setContentView ran); add the shell's object before the first page loads
        WebView webView = findViewById(com.getcapacitor.android.R.id.webview);
        if (webView != null) {
            webView.addJavascriptInterface(new Shell(), "HRShell");
            // The strips behind the status and gesture bars
            if (webView.getParent() instanceof View) ((View) webView.getParent()).setBackgroundColor(0xFF0F172A);
        }
        super.load();
        if (bridge != null) bridge.setWebViewClient(new ShellClient(bridge));
    }

    /** With a company chosen, Capacitor serves only offline.html locally: its own files come from the app too. */
    private class ShellClient extends BridgeWebViewClient {

        ShellClient(Bridge bridge) {
            super(bridge);
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri u = request.getUrl();
            String type = shellFileType(u.getPath());
            if (type != null && "https".equals(u.getScheme()) && "localhost".equals(u.getHost()) && u.getPort() == -1) {
                try {
                    return new WebResourceResponse(type, "utf-8", getAssets().open("public" + u.getPath()));
                } catch (IOException e) {
                    Logger.error("HR Manager: missing " + u.getPath(), e);
                }
            }
            return super.shouldInterceptRequest(view, request);
        }
    }

    /** The bundled config with server.url = the company: Capacitor then loads it and gives its pages the plugins. */
    private CapConfig companyConfig(String company) {
        try (InputStream in = getAssets().open("capacitor.config.json")) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            JSONObject json = new JSONObject(out.toString(StandardCharsets.UTF_8.name()));
            JSONObject server = json.optJSONObject("server");
            if (server == null) server = new JSONObject();
            server.put("url", company);
            json.put("server", server);
            File dir = new File(getFilesDir(), "company");
            if (!dir.exists() && !dir.mkdirs()) return null;
            try (FileOutputStream f = new FileOutputStream(new File(dir, "capacitor.config.json"))) {
                f.write(json.toString().getBytes(StandardCharsets.UTF_8));
            }
            return CapConfig.loadFromFile(this, dir.getAbsolutePath());
        } catch (Exception e) {
            Logger.error("HR Manager: could not open the company", e);
            return null;
        }
    }

    /** Only a bare http(s) origin is kept. */
    static String cleanOrigin(String text) {
        if (text == null) return null;
        Uri u = Uri.parse(text.trim());
        String scheme = u.getScheme();
        if (scheme == null || !(scheme.equals("https") || scheme.equals("http"))) return null;
        if (u.getHost() == null || u.getHost().isEmpty() || u.getUserInfo() != null) return null;
        String path = u.getPath();
        if ((path != null && !path.isEmpty() && !path.equals("/")) || u.getQuery() != null || u.getFragment() != null) return null;
        return scheme + "://" + u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : "");
    }

    /** The tracking base: http(s) on the saved company's own origin, without a trailing slash. */
    static String trackBase(String text, String company) {
        if (text == null || company == null || company.isEmpty()) return null;
        Uri u = Uri.parse(text.trim());
        String scheme = u.getScheme();
        if (scheme == null || !(scheme.equals("https") || scheme.equals("http"))) return null;
        if (u.getHost() == null || u.getUserInfo() != null || u.getQuery() != null || u.getFragment() != null) return null;
        String origin = scheme + "://" + u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : "");
        if (!origin.equalsIgnoreCase(company)) return null;
        String path = u.getPath() == null ? "" : u.getPath();
        while (path.endsWith("/")) path = path.substring(0, path.length() - 1);
        return company + path;
    }

    private boolean granted(String perm) {
        return checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED;
    }

    /** After the permission dialog: start if location was allowed. */
    private void onTrackPerms() {
        SharedPreferences p = TrackStore.prefs(this);
        if (!p.getBoolean("pending", false)) return;
        p.edit().remove("pending").apply();
        String result;
        if (granted(Manifest.permission.ACCESS_FINE_LOCATION)) {
            try {
                TrackingService.start(this);
                result = "started";
            } catch (Exception e) {
                Logger.error("HR Manager: could not start duty location", e);
                TrackStore.clearKey(this);
                result = "error";
            }
        } else {
            TrackStore.clearKey(this);
            result = "denied";
        }
        WebView w = bridge == null ? null : bridge.getWebView();
        if (w != null) w.evaluateJavascript("window.dispatchEvent(new CustomEvent('hrshell:tracking',{detail:'" + result + "'}))", null);
    }

    /** Changing company: nothing of the old one stays (its pages' storage, cookies, the kept sessions). */
    private void wipe() {
        TrackingService.stopAndClear(this);
        TrackStore.prefs(this).edit().clear().apply();
        WebStorage.getInstance().deleteAllData();
        CookieManager.getInstance().removeAllCookies(null);
        if (bridge != null && bridge.getWebView() != null) bridge.getWebView().clearCache(true);
        SharedPreferences secure = getSharedPreferences("WSSecureStorageSharedPreferences", MODE_PRIVATE);
        SharedPreferences.Editor edit = secure.edit();
        for (String k : secure.getAll().keySet()) if (k.startsWith("hrms_refresh:")) edit.remove(k);
        edit.apply();
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            for (String alias : Collections.list(ks.aliases())) if (alias.startsWith("hrms_refresh:")) ks.deleteEntry(alias);
        } catch (Exception e) {
            Logger.error("HR Manager: could not clear the kept sessions", e);
        }
    }

    private void restart() {
        runOnUiThread(this::recreate);
    }

    private static String clip(String s, String fallback) {
        if (s == null || s.trim().isEmpty()) return fallback;
        s = s.trim();
        return s.length() > 200 ? s.substring(0, 200) : s;
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, MODE_PRIVATE);
    }

    /** Called from the pages' JavaScript (on a background thread). */
    class Shell {

        @JavascriptInterface
        public String version() {
            try {
                return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            } catch (Exception e) {
                return "";
            }
        }

        @JavascriptInterface
        public String company() {
            String c = prefs().getString(KEY, null);
            return c == null ? "" : c;
        }

        /** Only from the bundled start screen: a company page can't send the app elsewhere. */
        @JavascriptInterface
        public void setCompany(String url) {
            String origin = cleanOrigin(url);
            if (origin == null) return;
            runOnUiThread(() -> {
                WebView w = bridge == null ? null : bridge.getWebView();
                String now = w == null ? null : w.getUrl();
                if (now == null || !now.startsWith(LOCAL + "/")) return;
                prefs().edit().putString(KEY, origin).apply();
                recreate();
            });
        }

        @JavascriptInterface
        public void changeCompany() {
            prefs().edit().remove(KEY).apply();
            runOnUiThread(() -> {
                wipe();
                recreate();
            });
        }

        @JavascriptInterface
        public void retry() {
            restart();
        }

        @JavascriptInterface
        public String trackingSupported() {
            return "1";
        }

        /** Returns started, asking (then the hrshell:tracking event), denied, invalid or error. */
        @JavascriptInterface
        public String startTracking(String json) {
            JSONObject o;
            try {
                o = new JSONObject(json);
            } catch (Exception e) {
                return "invalid";
            }
            String base = trackBase(o.optString("base", ""), company());
            String key = o.optString("key", "");
            long now = System.currentTimeMillis();
            long until = TrackStore.parseIso(o.optString("until", ""));
            if (base == null || key.isEmpty() || key.length() > 1024 || until <= now) return "invalid";
            JSONObject notice = o.optJSONObject("notice");
            if (notice == null) notice = new JSONObject();
            if (!TrackStore.saveKey(MainActivity.this, key)) return "error";
            SharedPreferences p = TrackStore.prefs(MainActivity.this);
            p
                .edit()
                .putString("base", base)
                .putLong("until", Math.min(until, now + TrackStore.MAX_RUN_MS))
                .putLong("started", now)
                .putInt("interval", Math.max(2, Math.min(5, o.optInt("interval_min", 3))))
                .putString("title", clip(notice.optString("title", ""), "Location on while you are on duty"))
                .putString("text", clip(notice.optString("text", ""), ""))
                .putString("stop", clip(notice.optString("stop", ""), "Stop"))
                .remove("pending")
                .apply();
            String fine = Manifest.permission.ACCESS_FINE_LOCATION;
            List<String> ask = new ArrayList<>();
            if (!granted(fine)) {
                // Denied for good: the dialog would not show
                if (p.getBoolean("asked_location", false) && !shouldShowRequestPermissionRationale(fine)) {
                    TrackStore.clearKey(MainActivity.this);
                    return "denied";
                }
                ask.add(fine);
                ask.add(Manifest.permission.ACCESS_COARSE_LOCATION);
            }
            String note = Manifest.permission.POST_NOTIFICATIONS;
            if (
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                !granted(note) &&
                !(p.getBoolean("asked_notify", false) && !shouldShowRequestPermissionRationale(note))
            ) ask.add(note);
            if (ask.isEmpty()) {
                try {
                    TrackingService.start(MainActivity.this);
                    return "started";
                } catch (Exception e) {
                    Logger.error("HR Manager: could not start duty location", e);
                    TrackStore.clearKey(MainActivity.this);
                    return "error";
                }
            }
            SharedPreferences.Editor e = p.edit().putBoolean("pending", true);
            if (ask.contains(fine)) e.putBoolean("asked_location", true);
            if (ask.contains(note)) e.putBoolean("asked_notify", true);
            e.apply();
            String[] perms = ask.toArray(new String[0]);
            runOnUiThread(() -> trackPerms.launch(perms));
            return "asking";
        }

        @JavascriptInterface
        public void stopTracking() {
            TrackStore.prefs(MainActivity.this).edit().remove("pending").apply();
            TrackingService.stopAndClear(MainActivity.this);
        }

        @JavascriptInterface
        public String trackingState() {
            SharedPreferences p = TrackStore.prefs(MainActivity.this);
            JSONObject o = new JSONObject();
            try {
                long until = p.getLong("until", 0);
                PowerManager pm = getSystemService(PowerManager.class);
                o.put("running", TrackingService.running);
                o.put("queued", TrackStore.count(MainActivity.this));
                o.put("last_sent_at", p.getString("last_sent_at", null) == null ? JSONObject.NULL : p.getString("last_sent_at", null));
                o.put("last_error", p.getString("last_error", null) == null ? JSONObject.NULL : p.getString("last_error", null));
                o.put("until", until > 0 ? TrackStore.iso(until) : JSONObject.NULL);
                o.put("battery_ok", pm != null && pm.isIgnoringBatteryOptimizations(getPackageName()));
            } catch (Exception e) {
                Logger.error("HR Manager: tracking state", e);
            }
            return o.toString();
        }

        /** Returns "opened", or "already" when the app is already out of battery saving (the list is shown). */
        @JavascriptInterface
        public String openBatterySettings() {
            PowerManager pm = getSystemService(PowerManager.class);
            boolean already = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
            Intent ask = already
                ? new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                : new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName()));
            runOnUiThread(() -> {
                try {
                    startActivity(ask);
                } catch (ActivityNotFoundException e) {
                    try {
                        startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
                    } catch (ActivityNotFoundException e2) {
                        startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                    }
                }
            });
            return already ? "already" : "opened";
        }
    }
}
