package app.lsx4.android;

import org.json.JSONObject;


public final class VulkanHardwareProbeActivity extends VulkanDriverProbeActivity {
    @Override
    protected void runProbe() {
        try {
            JSONObject status = VulkanDriverManager.recordSystemHardwareIdentity(
                    this, DeviceGraphicsInfo.collectVulkanIdentity());
            complete("pass", status, "none");
        } catch (Exception error) {
            complete("error", null, error.getMessage() == null
                    ? "System GPU identification failed" : error.getMessage());
        }
    }
}
