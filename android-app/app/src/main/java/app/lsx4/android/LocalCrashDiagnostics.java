package app.lsx4.android;

import android.app.ActivityManager;
import android.app.Application;
import android.app.ApplicationExitInfo;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Process;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.zip.ZipOutputStream;

final class LocalCrashDiagnostics {
    interface Callback { void complete(boolean success, String message); }
    private static final long LOG_LIMIT = 8L * 1024 * 1024;
    private static final long TRACE_LIMIT = 2L * 1024 * 1024;
    private static volatile LocalCrashDiagnostics instance;
    private final Context context;
    private final File root;
    private final File directory;
    private final ScheduledExecutorService worker;
    private final LinkedHashSet<String> recent = new LinkedHashSet<>();
    private final Object logLock = new Object();

    static void initialize(Context context) {
        if (!BuildConfig.LSX4_LOCAL_DIAGNOSTICS || instance != null) return;
        synchronized (LocalCrashDiagnostics.class) {
            if (instance != null) return;
            try {
                instance = new LocalCrashDiagnostics(context.getApplicationContext());
                instance.start();
            } catch (Exception error) {
                Log.w("LSX4.LocalDiagnostics", "Cannot start local crash collection", error);
            }
        }
    }

    private LocalCrashDiagnostics(Context context) throws Exception {
        this.context = context;
        root = new File(context.getFilesDir(), "local-crash-diagnostics");
        String name = Build.VERSION.SDK_INT >= 28 ? Application.getProcessName() : null;
        String suffix = name != null && name.contains(":")
                ? name.substring(name.indexOf(':') + 1) : "launcher";
        directory = new File(root, suffix.replaceAll("[^a-zA-Z0-9_-]", "_"));
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IllegalStateException("mkdir");
        for (String file : new String[]{"session.json", "game.json", "maps.txt", "status.txt"}) {
            DiagnosticFiles.rotate(new File(directory, file), new File(directory, "previous-" + file));
        }
        DiagnosticFiles.rotate(new File(directory, "current.log"), new File(directory, "previous.log"));
        JSONObject session = new JSONObject();
        session.put("time_ms", System.currentTimeMillis());
        session.put("pid", Process.myPid());
        session.put("uid", Process.myUid());
        session.put("process", name);
        session.put("package", context.getPackageName());
        session.put("version", BuildConfig.VERSION_NAME);
        session.put("code", BuildConfig.VERSION_CODE);
        session.put("manufacturer", Build.MANUFACTURER);
        session.put("model", Build.MODEL);
        session.put("sdk", Build.VERSION.SDK_INT);
        session.put("fingerprint", Build.FINGERPRINT);
        session.put("abis", new JSONArray(Arrays.asList(Build.SUPPORTED_ABIS)));
        session.put("page_size", android.system.Os.sysconf(android.system.OsConstants._SC_PAGESIZE));
        session.put("capture", "Own app only, local, bounded. No native signal handler installed.");
        DiagnosticFiles.replace(new File(directory, "session.json"), bytes(session.toString(2)));
        worker = Executors.newSingleThreadScheduledExecutor(task -> {
            Thread thread = new Thread(task, "lsx4-local-crash");
            thread.setDaemon(true);
            return thread;
        });
    }

    private void start() {
        Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
            try {
                StringBuilder text = new StringBuilder("time_ms=" + System.currentTimeMillis()
                        + " pid=" + Process.myPid() + " thread=" + thread.getName() + "\n");
                Throwable cause = error;
                for (int depth = 0; cause != null && depth < 12; depth++, cause = cause.getCause()) {
                    text.append(cause.getClass().getName()).append(": ")
                            .append(String.valueOf(cause.getMessage()), 0,
                                    Math.min(4096, String.valueOf(cause.getMessage()).length())).append('\n');
                    StackTraceElement[] stack = cause.getStackTrace();
                    for (int i = 0; i < Math.min(stack.length, 256); i++) text.append(" at ").append(stack[i]).append('\n');
                }
                DiagnosticFiles.replace(new File(directory, "last-java-crash.txt"), bytes(text.toString()));
            } catch (Throwable ignored) {

            } finally {
                if (previous != null) previous.uncaughtException(thread, error);
                else { Process.killProcess(Process.myPid()); System.exit(10); }
            }
        });
        worker.execute(() -> {
            collectLogcat(true);
            collectExits();
        });
        worker.scheduleWithFixedDelay(() -> {
            collectLogcat(false);
            snapshot();
        }, 0, 2, TimeUnit.SECONDS);
        if (BuildConfig.LSX4_DIAGNOSTICS_AUTO_UPLOAD) {
            ScheduledExecutorService sender = Executors.newSingleThreadScheduledExecutor(task -> {
                Thread thread = new Thread(task, "lsx4-live-upload");
                thread.setDaemon(true);
                return thread;
            });
            sender.scheduleWithFixedDelay(this::upload, 1, 6, TimeUnit.SECONDS);
        }
    }

    static void gameContext(String title, String platform) {
        LocalCrashDiagnostics state = instance;
        if (state == null) return;
        try {
            JSONObject game = new JSONObject();
            game.put("title_id", title);
            game.put("platform", platform);
            game.put("time_ms", System.currentTimeMillis());
            DiagnosticFiles.replace(new File(state.directory, "game.json"), bytes(game.toString(2)));
        } catch (Exception error) { state.note("game-context: " + error); }
    }

    private void collectLogcat(boolean previousProcesses) {
        java.lang.Process child = null;
        try {
            child = new ProcessBuilder("logcat", "-b", "main", "-b", "system", "-b", "crash",
                    "-v", "epoch", "-d", "-t", "2000",
                    previousProcesses ? "--uid=" + Process.myUid() : "--pid=" + Process.myPid(), "*:V")
                    .redirectErrorStream(true).start();
            final java.lang.Process owned = child;
            Thread deadline = new Thread(() -> {
                try { if (!owned.waitFor(3, TimeUnit.SECONDS)) owned.destroyForcibly(); }
                catch (InterruptedException error) { Thread.currentThread().interrupt(); owned.destroyForcibly(); }
            }, "lsx4-logcat-deadline");
            deadline.setDaemon(true);
            deadline.start();
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            try (InputStream input = child.getInputStream()) {
                DiagnosticFiles.copy(input, output, 1024 * 1024);
            }
            StringBuilder batch = new StringBuilder();
            for (String line : output.toString("UTF-8").split("\n")) {
                if (!line.isEmpty() && recent.add(line)) batch.append(line).append('\n');
            }
            while (recent.size() > 4096) recent.remove(recent.iterator().next());
            if (batch.length() > 0) note(batch.toString());
        } catch (Exception error) { note("logcat: " + error); }
        finally { if (child != null && child.isAlive()) child.destroyForcibly(); }
    }

    private void snapshot() {
        try {
            saveProc("/proc/self/maps", "maps.txt", 1024 * 1024);
            saveProc("/proc/self/status", "status.txt", 128 * 1024);
            saveProc("/proc/self/smaps_rollup", "memory.txt", 128 * 1024);
            JSONObject settings = new JSONObject();
            for (Map.Entry<String, ?> entry : SettingsActivity.prefs(context).getAll().entrySet()) {
                String key = entry.getKey();
                if (key.contains("path") || key.contains("uri") || key.contains("token")) continue;
                Object value = entry.getValue();
                settings.put(key, String.valueOf(value).substring(0, Math.min(1024, String.valueOf(value).length())));
            }
            DiagnosticFiles.replace(new File(directory, "settings.json"), bytes(settings.toString(2)));
        } catch (Exception error) { note("snapshot: " + error); }
    }

    private void saveProc(String source, String target, long limit) throws Exception {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        try (InputStream input = new FileInputStream(source)) { DiagnosticFiles.copy(input, output, limit); }
        DiagnosticFiles.replace(new File(directory, target), output.toByteArray());
    }

    private void collectExits() {
        if (Build.VERSION.SDK_INT < 30) { note("ApplicationExitInfo unavailable below Android 11"); return; }
        File exits = new File(root, "exits");
        try {
            if (!exits.isDirectory() && !exits.mkdirs()) throw new IllegalStateException("exit mkdir");
            ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
            if (manager == null) return;
            JSONArray list = new JSONArray();
            for (ApplicationExitInfo exit : manager.getHistoricalProcessExitReasons(context.getPackageName(), 0, 8)) {
                JSONObject item = new JSONObject();
                item.put("time_ms", exit.getTimestamp());
                item.put("pid", exit.getPid());
                item.put("process", exit.getProcessName());
                item.put("reason", exit.getReason());
                item.put("status_or_signal", exit.getStatus());
                item.put("description", exit.getDescription());
                item.put("importance", exit.getImportance());
                item.put("pss_kb", exit.getPss());
                item.put("rss_kb", exit.getRss());
                String name = exit.getTimestamp() + "-" + exit.getPid()
                        + (exit.getReason() == ApplicationExitInfo.REASON_CRASH_NATIVE ? ".tombstone.pb" : ".trace.txt");
                File trace = new File(exits, name);
                try (InputStream input = exit.getTraceInputStream()) {
                    if (input == null) item.put("trace", "not supplied by Android");
                    else if (trace.isFile()) item.put("trace", name);
                    else {
                        ByteArrayOutputStream output = new ByteArrayOutputStream();
                        long size = DiagnosticFiles.copy(input, output, TRACE_LIMIT + 1);
                        if (size > TRACE_LIMIT) item.put("trace", "omitted: exceeds 2 MiB bound");
                        else { DiagnosticFiles.replace(trace, output.toByteArray()); item.put("trace", name); }
                    }
                } catch (Exception error) { item.put("trace", error.toString()); }
                list.put(item);
            }
            DiagnosticFiles.replace(new File(directory, "exits.json"), bytes(list.toString(2)));
            File[] traces = exits.listFiles(File::isFile);
            if (traces != null) {
                Arrays.sort(traces, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
                for (int i = 8; i < traces.length; i++) java.nio.file.Files.deleteIfExists(traces[i].toPath());
            }
        } catch (Exception error) { note("exit-history: " + error); }
    }

    static void export(Context context, Uri destination, Callback callback) {
        LocalCrashDiagnostics state = instance;
        if (state == null) { callback.complete(false, "Local diagnostics are unavailable"); return; }
        state.worker.execute(() -> {
            try {
                state.collectExits();
                state.collectLogcat(true);
                state.snapshot();
                try (OutputStream output = context.getContentResolver().openOutputStream(destination, "wt")) {
                    if (output == null) throw new IllegalStateException("Cannot open output file");
                    try (ZipOutputStream zip = new ZipOutputStream(output)) {
                        zip.setLevel(1);
                        long budget = 48L * 1024 * 1024;
                        for (File folder : sorted(state.root.listFiles(File::isDirectory))) {
                            for (File file : sorted(folder.listFiles(File::isFile))) {
                                if (file.getName().endsWith(".tmp")) continue;
                                boolean binary = file.getName().endsWith(".pb");
                                long limit = Math.min(budget, binary ? TRACE_LIMIT : LOG_LIMIT);
                                budget -= DiagnosticFiles.zipFile(zip, file, folder.getName() + "/" + file.getName(), limit, !binary);
                            }
                        }
                        for (String name : new String[]{"jit-status.json", "guest-cpu-backend-status.json",
                                "runtime-config.json", "executor-runtime-death.log", "executor-jit-watchdog.log"}) {
                            budget -= DiagnosticFiles.zipFile(zip, new File(context.getFilesDir(), name),
                                    "runtime/" + name, Math.min(budget, 1024 * 1024), true);
                        }
                        File logs = new File(context.getFilesDir(), "lsx4-home/native/log");
                        File[] nativeLogs = sorted(logs.listFiles(file -> file.isFile()
                                && (file.getName().endsWith(".log") || file.getName().endsWith(".txt"))));
                        for (int i = 0; i < Math.min(nativeLogs.length, 4); i++) {
                            File file = nativeLogs[i];
                            budget -= DiagnosticFiles.zipFile(zip, file, "runtime/native/" + file.getName(),
                                    Math.min(budget, 1024 * 1024), true);
                        }
                    }
                }
                callback.complete(true, "Diagnostic ZIP saved. Review it before sharing.");
            } catch (Exception error) { callback.complete(false, "Export failed: " + error.getMessage()); }
        });
    }

    private void upload() {
        if (!BuildConfig.LSX4_DIAGNOSTICS_AUTO_UPLOAD) return;
        File bundle = new File(root, "live-upload.zip");
        try (RandomAccessFile lease = new RandomAccessFile(new File(root, "upload.lock"), "rw")) {
            FileLock lock = lease.getChannel().tryLock();
            if (lock == null) return;
            try (FileLock owned = lock) {
                long now = System.currentTimeMillis();
                if (lease.length() >= 8) {
                    lease.seek(0);
                    long previous = lease.readLong();
                    if (now >= previous && now - previous < 6000) return;
                }
                lease.seek(0);
                lease.writeLong(now);
                collectExits();
                try (ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(bundle))) {
                    zip.setLevel(1);
                    long budget = 6L * 1024 * 1024;
                    long binaryBudget = 4L * 1024 * 1024;
                    int entries = 0;
                    File[] folders = sorted(root.listFiles(File::isDirectory));
                    Arrays.sort(folders, (a, b) -> Boolean.compare(!a.getName().equals("exits"), !b.getName().equals("exits")));
                    for (File folder : folders) {
                        for (File file : sorted(folder.listFiles(File::isFile))) {
                            if (entries >= 90 || file.getName().endsWith(".tmp")) continue;
                            boolean binary = file.getName().endsWith(".pb");
                            long limit = Math.min(budget, binary ? TRACE_LIMIT : 128 * 1024);
                            if (limit <= 0) continue;
                            if (binary && (file.length() > limit || file.length() > binaryBudget)) continue;
                            long copied = DiagnosticFiles.zipFile(zip, file,
                                    folder.getName() + "/" + file.getName(), limit, !binary);
                            budget -= copied;
                            if (binary) binaryBudget -= copied;
                            entries++;
                        }
                    }
                    for (String name : new String[]{"jit-status.json", "guest-cpu-backend-status.json",
                            "runtime-config.json", "executor-runtime-death.log", "executor-jit-watchdog.log"}) {
                        if (entries++ >= 95) break;
                        budget -= DiagnosticFiles.zipFile(zip, new File(context.getFilesDir(), name),
                                "runtime/" + name, Math.min(budget, 128 * 1024), true);
                    }
                }
                boolean sent = RemoteDiagnostics.uploadLocalBundle(context, bundle, "automatic-crash-diagnostics");
                DiagnosticFiles.replace(new File(directory, "upload-status.json"), bytes(
                        new JSONObject().put("time_ms", now).put("success", sent).toString()));
                java.nio.file.Files.deleteIfExists(bundle.toPath());
            }
        } catch (Exception error) { note("upload: " + error); }
    }

    private static File[] sorted(File[] files) {
        if (files == null) return new File[0];
        Arrays.sort(files, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
        return files;
    }

    private void note(String text) {
        synchronized (logLock) {
            try { DiagnosticFiles.append(new File(directory, "current.log"),
                    new File(directory, "previous.log"), text + "\n", LOG_LIMIT); }
            catch (Exception ignored) { }
        }
    }

    private static byte[] bytes(String text) { return text.getBytes(StandardCharsets.UTF_8); }
}
