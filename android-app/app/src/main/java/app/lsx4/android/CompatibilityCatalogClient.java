package app.lsx4.android;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;


final class CompatibilityCatalogClient {
    static final String URL_TEXT = "https://lsx45.app/compatibility/catalog.json";
    static final int MAX_BYTES = 256 * 1024;
    interface Parser<T> { T parse(byte[] bytes) throws Exception; }

    static <T> T load(URL url, T packaged, Parser<T> parser) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) url.openConnection();
            connection.setConnectTimeout(4000);
            connection.setReadTimeout(5000);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestProperty("Accept", "application/json");
            connection.setRequestProperty("Cache-Control", "no-cache");
            if (connection.getResponseCode() != 200) throw new IOException("Catalogue unavailable");
            String type = connection.getContentType();
            if (type == null || !type.toLowerCase(java.util.Locale.ROOT).startsWith("application/json"))
                throw new IOException("Unexpected catalogue type");
            if (connection.getContentLengthLong() > MAX_BYTES) throw new IOException("Catalogue too large");
            try (InputStream input = connection.getInputStream()) {
                return parser.parse(read(input));
            }
        } catch (Exception unavailable) {
            return packaged;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static byte[] read(InputStream input) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        for (int size; (size = input.read(buffer)) != -1;) {
            if (output.size() + size > MAX_BYTES) throw new IOException("Catalogue too large");
            output.write(buffer, 0, size);
        }
        return output.toByteArray();
    }
}
