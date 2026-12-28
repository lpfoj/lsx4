package app.lsx4.android;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;

final class CommunityMembersRepository {
    CommunityMemberPage page(String cursor) throws Exception {
        if (cursor != null && (!cursor.matches("[1-9][0-9]{0,6}") || Integer.parseInt(cursor) > 1_000_000))
            throw new IllegalArgumentException("Invalid member cursor");
        URL endpoint = new URL("https://lsx45.app/api/users?limit=100" + (cursor == null ? "" : "&cursor=" + cursor));
        HttpsURLConnection connection = (HttpsURLConnection) endpoint.openConnection();
        connection.setInstanceFollowRedirects(false); connection.setUseCaches(false);
        connection.setConnectTimeout(3000); connection.setReadTimeout(4000);
        connection.setRequestProperty("Accept", "application/json");
        connection.setRequestProperty("Cache-Control", "no-cache");
        try {
            if (connection.getResponseCode() != 200 || connection.getContentLengthLong() > CommunityMemberPage.MAX_BYTES)
                throw new java.io.IOException("Public directory unavailable");
            try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (Thread.currentThread().isInterrupted()) throw new java.io.InterruptedIOException();
                    if (output.size() + count > CommunityMemberPage.MAX_BYTES) throw new java.io.IOException("Member page too large");
                    output.write(buffer, 0, count);
                }
                CommunityMemberPage result = CommunityMemberPage.decode(output.toByteArray());
                if (result.cursor != null && Integer.parseInt(result.cursor) <= (cursor == null ? 0 : Integer.parseInt(cursor)))
                    throw new java.io.IOException("Member pagination did not advance");
                return result;
            }
        } finally { connection.disconnect(); }
    }
}
