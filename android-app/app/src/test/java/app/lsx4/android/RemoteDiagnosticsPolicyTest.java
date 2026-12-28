package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class RemoteDiagnosticsPolicyTest {
    @Test public void ordinaryBuildsNeverEnableTheRemovedLegacyTransport() {
        String url = "https://example.org/upload", token = "test-credential";
        assertFalse(RemoteDiagnosticsPolicy.configured(false, false, url, token));
        assertFalse(RemoteDiagnosticsPolicy.configured(false, true, url, token));
        assertFalse(RemoteDiagnosticsPolicy.configured(true, false, url, token));
        assertTrue(RemoteDiagnosticsPolicy.configured(true, true, url, token));
    }
    @Test public void dedicatedDiagnosticsStillRequireValidConfiguration() {
        assertFalse(RemoteDiagnosticsPolicy.configured(true, true, "http://example.org", "token"));
        assertFalse(RemoteDiagnosticsPolicy.configured(true, true, "https://example.org", ""));
        assertFalse(RemoteDiagnosticsPolicy.configured(true, true, null, "token"));
        assertFalse(RemoteDiagnosticsPolicy.configured(true, true, "https://example.org", null));
    }
}
