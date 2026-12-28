package app.lsx4.android;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONObject;


final class RetroLibrary {
    static final class Entry {
        final File directory, game;
        final String id, title, platform;
        Entry(File directory, File game, String id, String title, String platform) {
            this.directory = directory; this.game = game; this.id = id; this.title = title; this.platform = platform;
        }
    }
    private static final long RESERVE = 128L * 1024 * 1024;
    private static final long MAX_COPY = 8L * 1024 * 1024 * 1024;
    private RetroLibrary() {}
    static File root(Context context) { return new File(context.getFilesDir(), "retro-games"); }

    static List<Entry> entries(Context context) {
        List<Entry> result = new ArrayList<>();
        if (!GoldFeatures.available()) return result;
        File[] directories = root(context).listFiles();
        if (directories != null) for (File directory : directories) {
            try {
                if (Files.isSymbolicLink(directory.toPath()) || !directory.isDirectory()) continue;
                File manifest = child(directory, "retro-game.json");
                if (!manifest.isFile() || manifest.length() > 8192) continue;
                JSONObject json = new JSONObject(new String(Files.readAllBytes(manifest.toPath()), StandardCharsets.UTF_8));
                String platform = json.getString("platform");
                if (!RetroPlatform.allowed(context.getPackageName(), platform)) continue;
                File game = child(directory, json.getString("file"));
                if (!game.isFile() || Files.isSymbolicLink(game.toPath()) || !RetroPlatform.extension(platform, game.getName())) continue;
                String id = json.getString("id"), title = json.getString("title");
                if (!id.matches("R(PS1|PSP)-[a-f0-9]{32}") || title.length() > 200) continue;
                result.add(new Entry(directory, game, id, title, platform));
            } catch (Exception ignored) {                                                   }
        }
        return result;
    }

    static String importDocuments(Context context, String platform, List<Uri> uris) throws Exception {
        requireGold(context, platform);
        if (uris.isEmpty() || uris.size() > 256) throw new IOException("Document count");
        List<String> names = new ArrayList<>();
        for (Uri uri : uris) names.add(name(context, uri));
        String main = selectMain(platform, names);
        File staging = createStaging(context);
        try {
            long[] copied = {0};
            for (int i = 0; i < uris.size(); i++) copy(context, uris.get(i), child(staging, names.get(i)), copied);
            return publish(context, staging, child(staging, main), platform);
        } finally { removeStaging(staging); }
    }

    static String importTree(Context context, String platform, Uri tree) throws Exception {
        requireGold(context, platform);
        File staging = createStaging(context);
        try {
            Uri document = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
            copyTree(context, tree, document, staging, 0, new int[]{0}, new long[]{0});
            List<String> candidates = new ArrayList<>();
            collect(staging, staging, platform, candidates, 0);
            String main = selectMain(platform, candidates);
            return publish(context, staging, child(staging, main), platform);
        } finally { removeStaging(staging); }
    }

    static void importBios(Context context, Uri uri) throws Exception {
        requireGold(context, "ps1");
        File bios = new File(context.getFilesDir(), "retro-system");
        if (!bios.isDirectory() && !bios.mkdirs()) throw new IOException("BIOS directory");
        String name = name(context, uri).toLowerCase(java.util.Locale.ROOT);
        if (!name.matches("scph[0-9]{4}\\.bin|psxonpsp660\\.bin")) throw new IOException("BIOS filename");
        File temporary = child(bios, UUID.randomUUID() + ".tmp");
        try {
            try (InputStream input = context.getContentResolver().openInputStream(uri); FileOutputStream output = new FileOutputStream(temporary)) {
                if (input == null) throw new IOException("BIOS unreadable");
                byte[] block = new byte[16384]; int total = 0;
                for (int count; (count = input.read(block)) != -1;) {
                    total += count; if (total > 524288) throw new IOException("BIOS size"); output.write(block, 0, count);
                }
                output.getFD().sync();
            }
            if (temporary.length() != 524288) throw new IOException("BIOS size");
            Files.move(temporary.toPath(), child(bios, name).toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        } finally { temporary.delete(); }
    }

    private static String publish(Context context, File staging, File game, String platform) throws Exception {
        validateReferences(staging, game, 0);
        String id = "R" + RetroPlatform.badge(platform) + "-" + UUID.randomUUID().toString().replace("-", "");
        String title = game.getName().replaceFirst("\\.[^.]+$", "");
        if (title.length() > 200) title = title.substring(0, 200);
        JSONObject manifest = new JSONObject().put("schemaVersion", 1).put("id", id).put("title", title)
                .put("platform", platform).put("file", staging.toPath().relativize(game.toPath()).toString().replace('\\', '/'));
        try (FileOutputStream output = new FileOutputStream(new File(staging, "retro-game.json"))) {
            output.write(manifest.toString().getBytes(StandardCharsets.UTF_8)); output.getFD().sync();
        }
        File destination = child(root(context), id);
        if (!root(context).isDirectory() && !root(context).mkdirs()) throw new IOException("Library directory");
        Files.move(staging.toPath(), destination.toPath());
        return title;
    }

    static String selectMain(String platform, List<String> names) throws IOException {

        for (String pattern : new String[]{".*\\.m3u", ".*\\.cue", ".*\\.(chd|pbp|iso|cso|psp|elf|prx|img|bin|psx)"}) {
            String selected = null;
            for (String name : names) if (RetroPlatform.extension(platform, name)
                    && name.toLowerCase(java.util.Locale.ROOT).matches(pattern)) {
                if (selected != null) throw new IOException("Select one game or one playlist");
                selected = name;
            }
            if (selected != null) return selected;
        }
        throw new IOException("No supported game image");
    }

    private static void validateReferences(File boundary, File game, int depth) throws Exception {
        if (depth > 8) throw new IOException("Playlist nesting");
        String lower = game.getName().toLowerCase(java.util.Locale.ROOT);
        if (!(lower.endsWith(".cue") || lower.endsWith(".m3u"))) return;
        if (game.length() > 65536) throw new IOException("Descriptor too large");
        String contents = new String(Files.readAllBytes(game.toPath()), StandardCharsets.UTF_8);
        if (lower.endsWith(".cue")) {
            Matcher matcher = Pattern.compile("(?im)^\\s*FILE\\s+(?:\"([^\"]+)\"|(\\S+))\\s+\\S+\\s*$").matcher(contents);
            int count = 0;
            while (matcher.find()) { required(boundary, game, matcher.group(1) != null ? matcher.group(1) : matcher.group(2), depth); count++; }
            if (count == 0) throw new IOException("CUE has no tracks");
        } else {
            int count = 0;
            for (String line : contents.split("\\R")) if (!line.trim().isEmpty() && !line.trim().startsWith("#")) {
                required(boundary, game, line.trim(), depth); count++;
            }
            if (count == 0) throw new IOException("Empty playlist");
        }
    }
    private static void required(File boundary, File descriptor, String path, int depth) throws Exception {
        if (path.startsWith("/") || path.contains(":") || path.contains("\\") || path.contains("..")) throw new IOException("Unsafe disc path");
        File related = child(descriptor.getParentFile(), path);
        if (!related.getCanonicalPath().startsWith(boundary.getCanonicalPath() + File.separator) || !related.isFile())
            throw new IOException("Missing disc track: " + path);
        validateReferences(boundary, related, depth + 1);
    }
    private static void collect(File boundary, File directory, String platform, List<String> candidates, int depth) throws IOException {
        if (depth > 8) throw new IOException("Folder depth");
        File[] files = directory.listFiles(); if (files == null) return;
        for (File file : files) {
            if (file.isDirectory()) collect(boundary, file, platform, candidates, depth + 1);
            else if (RetroPlatform.extension(platform, file.getName())) candidates.add(boundary.toPath().relativize(file.toPath()).toString().replace('\\', '/'));
        }
    }
    private static void copyTree(Context context, Uri tree, Uri document, File target, int depth, int[] nodes, long[] copied) throws Exception {
        if (depth > 8 || ++nodes[0] > 2048) throw new IOException("Folder limits");
        if (!target.isDirectory() && !target.mkdirs()) throw new IOException("Folder creation");
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getDocumentId(document));
        try (Cursor cursor = context.getContentResolver().query(children, new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE}, null, null, null)) {
            if (cursor == null) throw new IOException("Folder unreadable");
            while (cursor.moveToNext()) {
                if (++nodes[0] > 2048) throw new IOException("Too many files");
                String id = cursor.getString(0), name = cursor.getString(1);
                if (id == null || id.length() > 8192) throw new IOException("Document ID");
                File output = child(target, safeName(name));
                if (output.exists()) throw new IOException("Duplicate file");
                Uri source = DocumentsContract.buildDocumentUriUsingTree(tree, id);
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(cursor.getString(2))) copyTree(context, tree, source, output, depth + 1, nodes, copied);
                else copy(context, source, output, copied);
            }
        }
    }
    private static File createStaging(Context context) throws IOException {
        File parent = new File(context.getFilesDir(), "retro-staging");
        if (!parent.isDirectory() && !parent.mkdirs()) throw new IOException("Staging directory");
        File directory = new File(parent, UUID.randomUUID().toString());
        if (!directory.mkdir()) throw new IOException("Staging creation"); return directory;
    }
    private static void copy(Context context, Uri uri, File output, long[] copied) throws Exception {
        if (output.exists()) throw new IOException("Duplicate file");
        try (InputStream input = context.getContentResolver().openInputStream(uri); FileOutputStream target = new FileOutputStream(output)) {
            if (input == null) throw new IOException("Document unreadable"); byte[] bytes = new byte[256 * 1024];
            for (int length; (length = input.read(bytes)) != -1;) {
                if (Thread.currentThread().isInterrupted() || copied[0] + length > MAX_COPY || output.getParentFile().getUsableSpace() < RESERVE + length)
                    throw new IOException("Copy cancelled or insufficient storage");
                copied[0] += length; target.write(bytes, 0, length);
            }
            target.getFD().sync();
        }
    }
    private static String name(Context context, Uri uri) throws IOException {
        try (Cursor cursor = context.getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) return safeName(cursor.getString(0));
        }
        throw new IOException("Document name");
    }
    private static String safeName(String name) throws IOException {
        if (name == null || name.isEmpty() || name.length() > 220 || name.equals(".") || name.equals("..")
                || name.contains("/") || name.contains("\\") || name.contains(":") || name.equals("retro-game.json")) throw new IOException("Unsafe filename");
        for (int i = 0; i < name.length(); i++) if (Character.isISOControl(name.charAt(i))) throw new IOException("Filename control");
        return name;
    }
    private static File child(File root, String path) throws IOException {
        File file = new File(root, path);
        if (!file.getCanonicalPath().startsWith(root.getCanonicalPath() + File.separator)) throw new IOException("Path outside library");
        return file;
    }
    private static void removeStaging(File root) {
        if (!root.exists()) return;

        File[] files = root.listFiles(); if (files != null) for (File file : files) {
            if (file.isDirectory() && !Files.isSymbolicLink(file.toPath())) removeStaging(file); else file.delete();
        }
        root.delete();
    }
    private static void requireGold(Context context, String platform) throws IOException {
        if (!RetroPlatform.allowed(context.getPackageName(), platform)) throw new IOException("Gold required");
    }
}
