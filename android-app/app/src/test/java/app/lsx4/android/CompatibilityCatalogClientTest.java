package app.lsx4.android;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;
import static org.junit.Assert.*;

public class CompatibilityCatalogClientTest {
    private ServerSocket server;
    private java.util.concurrent.ExecutorService listener;
    private URL url;
    private volatile int status;
    private volatile String type, body;
    private final AtomicInteger requests = new AtomicInteger();
    private CompatibilityCatalog packaged;

    private static JSONObject document(String title) throws Exception {
        JSONObject entry = new JSONObject().put("title", title).put("platform", "PS4")
                .put("image", "assets/screenshots/bloodborne.jpg").put("notes", "");
        JSONObject catalog = new JSONObject().put("revision", "a3772aebe45e2c764466f9ce8560c2462b257856")
                .put("captured", "2026-10-11").put("games", new JSONArray().put(entry));
        JSONObject performance = new JSONObject().put("samples", new JSONObject())
                .put("gen3_user_estimate", new JSONObject().put("small_indie", new JSONArray())
                        .put("aaa", new JSONArray()));
        return new JSONObject().put("schema_version", 1).put("catalog", catalog).put("performance", performance);
    }
    private CompatibilityCatalog load() {
        return CompatibilityCatalogClient.load(url, packaged, CompatibilityCatalog::fromServer);
    }
    @Before public void start() throws Exception {
        status = 200; type = "application/json"; body = document("Server v1").toString();
        packaged = CompatibilityCatalog.fromServer(document("Packaged").toString().getBytes(StandardCharsets.UTF_8));
        server = new ServerSocket(0, 16, java.net.InetAddress.getByName("127.0.0.1"));
        listener = java.util.concurrent.Executors.newSingleThreadExecutor();
        listener.execute(() -> {
            while (!server.isClosed()) {
                try (Socket socket = server.accept()) {
                    socket.setSoTimeout(2000);
                    java.io.BufferedReader reader = new java.io.BufferedReader(new java.io.InputStreamReader(
                            socket.getInputStream(), StandardCharsets.US_ASCII));
                    for (String line; (line = reader.readLine()) != null && !line.isEmpty();) { }
                    requests.incrementAndGet();
                    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                    String headers = "HTTP/1.1 " + status + " Test\r\nContent-Type: " + type
                            + "\r\nCache-Control: public, max-age=86400\r\nLocation: /catalog.json"
                            + "\r\nConnection: close\r\nContent-Length: " + bytes.length + "\r\n\r\n";
                    socket.getOutputStream().write(headers.getBytes(StandardCharsets.US_ASCII));
                    socket.getOutputStream().write(bytes);
                    socket.getOutputStream().flush();
                } catch (java.io.IOException closedOrRejected) { }
            }
        });
        url = new URL("http://127.0.0.1:" + server.getLocalPort() + "/catalog.json");
    }
    @After public void stop() throws Exception { server.close(); listener.shutdownNow(); }

    @Test public void eachEntryGetsNewServerVersionWithoutAppUpdate() throws Exception {
        assertEquals("Server v1", load().entries.get(0).title);
        body = document("Server v2").toString();
        assertEquals("Server v2", load().entries.get(0).title);
        assertEquals(2, requests.get());
    }
    @Test public void errorAfterSuccessReturnsPackagedNotPreviousServerVersion() {
        assertEquals("Server v1", load().entries.get(0).title);
        status = 500;
        assertSame(packaged, load());
    }
    @Test public void offlineFreshInstallAndReentryKeepPackaged() throws Exception {
        server.close();
        assertSame(packaged, load());
        assertSame(packaged, load());
    }
    @Test public void appUpdateUsesNewPackagedFallbackDuringServerFailure() throws Exception {
        status = 503;
        CompatibilityCatalog updated = CompatibilityCatalog.fromServer(
                document("Updated app catalogue").toString().getBytes(StandardCharsets.UTF_8));
        assertSame(updated, CompatibilityCatalogClient.load(url, updated, CompatibilityCatalog::fromServer));
    }
    @Test public void redirectsAndNonJsonAreRejected() {
        status = 302; assertSame(packaged, load());
        status = 200; type = "text/html"; assertSame(packaged, load());
    }
    @Test public void brokenUnknownEmptyOrIncompleteDocumentsAreRejected() throws Exception {
        body = "{truncated"; assertSame(packaged, load());
        body = document("Unknown").put("schema_version", 2).toString(); assertSame(packaged, load());
        JSONObject empty = document("Empty"); empty.getJSONObject("catalog").put("games", new JSONArray());
        body = empty.toString(); assertSame(packaged, load());
        JSONObject incomplete = document("Incomplete"); incomplete.remove("performance");
        body = incomplete.toString(); assertSame(packaged, load());
    }
    @Test public void invalidPathsPlatformDuplicateOrFpsRejectEntireSnapshot() throws Exception {
        for (String key : new String[]{"image", "platform", "title"}) {
            JSONObject invalid = document("Invalid");
            invalid.getJSONObject("catalog").getJSONArray("games").getJSONObject(0)
                    .put(key, key.equals("image") ? "../../private" : "");
            body = invalid.toString(); assertSame(packaged, load());
        }
        JSONObject duplicate = document("Duplicate");
        JSONArray games = duplicate.getJSONObject("catalog").getJSONArray("games");
        games.put(new JSONObject(games.getJSONObject(0).toString()));
        body = duplicate.toString(); assertSame(packaged, load());
        JSONObject fps = document("FPS");
        fps.getJSONObject("performance").getJSONObject("samples").put("bloodborne.jpg", new JSONArray()
                .put(new JSONObject().put("video", "CQpTIQlKarM").put("second", 45).put("fps", 999)));
        body = fps.toString(); assertSame(packaged, load());
    }
    @Test public void oversizedResponseIsRejected() {
        char[] chars = new char[CompatibilityCatalogClient.MAX_BYTES + 1];
        java.util.Arrays.fill(chars, ' '); body = new String(chars);
        assertSame(packaged, load());
    }
    @Test public void serverDeviceVideoEstimatesAndImmutableImageRefreshTogether() throws Exception {
        JSONObject updated = document("Edited live catalogue");
        updated.put("display", new JSONObject().put("video_url", "https://www.youtube.com/watch?v=jRe0-FwPfY0")
                .put("measured_device", "Measurement device").put("estimated_device", "Estimate device"));
        updated.getJSONObject("performance").getJSONObject("gen3_user_estimate")
                .put("small_indie_fps", new JSONArray().put(42).put(55)).put("aaa_delta_fps", -7);
        String imageUrl = "https://lsx45.app/compatibility/images/" + new String(new char[64]).replace('\0', 'a') + ".png";
        updated.getJSONObject("catalog").getJSONArray("games").getJSONObject(0).put("image_url", imageUrl);
        body = updated.toString(); CompatibilityCatalog result = load();
        assertEquals("Measurement device", result.measuredDevice);
        assertEquals("Estimate device", result.estimatedDevice);
        assertEquals("42–55", result.indieRange); assertEquals(-7, result.aaaDelta);
        assertEquals(imageUrl, result.entries.get(0).imageUrl);
        body = document("Server changed again").toString();
        assertEquals("Server changed again", load().entries.get(0).title);
    }
    @Test public void invalidServerImageOrVideoReturnsPackagedCatalogue() throws Exception {
        JSONObject updated = document("Invalid URL");
        updated.getJSONObject("catalog").getJSONArray("games").getJSONObject(0)
                .put("image_url", "http://localhost/private.png");
        body = updated.toString(); assertSame(packaged, load());
        updated = document("Invalid video").put("display", new JSONObject().put("video_url", "javascript:alert(1)"));
        body = updated.toString(); assertSame(packaged, load());
    }
    @Test public void productionHttpsCatalogueHasAllPublishedGames() throws Exception {
        org.junit.Assume.assumeTrue("Explicit live integration test", "1".equals(System.getenv("LSX4_TEST_LIVE_CATALOG")));
        CompatibilityCatalog result = CompatibilityCatalogClient.load(
                new URL(CompatibilityCatalogClient.URL_TEXT), packaged, CompatibilityCatalog::fromServer);
        assertNotSame("Live HTTPS must succeed, not hide failure behind fallback", packaged, result);
        assertEquals(104, result.entries.size());
        assertEquals("Bloodborne", result.entries.get(0).title);
        assertEquals("The Last of Us Remastered", result.entries.get(1).title);
        assertEquals("Minit", result.entries.get(103).title);
    }
}
