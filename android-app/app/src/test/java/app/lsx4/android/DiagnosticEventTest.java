package app.lsx4.android;

import org.junit.Test;
import java.util.LinkedHashMap;
import java.util.Map;
import static org.junit.Assert.*;

public final class DiagnosticEventTest {
    @Test public void exactVulkanMemoryEvidenceNotGuesses() {
        assertEquals("vulkan_host_oom", DiagnosticEvent.nativeLine("vkAllocateMemory failed: VK_ERROR_OUT_OF_HOST_MEMORY").category);
        assertEquals("vulkan_device_oom", DiagnosticEvent.nativeLine("vkAllocateMemory result=-2").category);
        assertEquals("vulkan_device_lost", DiagnosticEvent.nativeLine("vkQueueSubmit failed: VK_ERROR_DEVICE_LOST").category);
        assertEquals("missing_graphics_capability", DiagnosticEvent.nativeLine("VK_ERROR_FEATURE_NOT_PRESENT").category);
        for (String unknown : new String[]{"black screen", "free memory 8 MB", "shader cache missing", "warning: pipeline compiling", "0 FPS", "SIGSEGV read address 0x0"})
            assertNull(unknown, DiagnosticEvent.nativeLine(unknown));
    }
    @Test public void shaderAndPipelineRemainSeparate() {
        assertEquals("shader_failure", DiagnosticEvent.nativeLine("SPIR-V validation failed: private shader data").category);
        assertEquals("pipeline_failure", DiagnosticEvent.nativeLine("Pipeline creation failed").category);
    }
    @Test public void exceptionHasNoRawMessageCauseOrPaths() {
        Throwable privateError = new IllegalStateException("/storage/emulated/0/private.elf", new Exception("secret"));
        privateError.setStackTrace(new StackTraceElement[]{new StackTraceElement("app.lsx4.android.MainActivity", "start", "/home/private/Main.java", 15)});
        RuntimeException report = DiagnosticEvent.exception(privateError).report(privateError);
        assertFalse(report.toString().contains("private"));
        assertNull(report.getCause());
        assertEquals("redacted", report.getStackTrace()[0].getFileName());
        assertEquals(15, report.getStackTrace()[0].getLineNumber());
    }
    @Test public void allowlistRejectsPrivateFieldsAndInvalidTitle() {
        Map<String,Object> raw = new LinkedHashMap<>();
        raw.put("path", "/storage/secret");raw.put("email", "secret@example.com");
        raw.put("android_id", "private-id");raw.put("title_id", "/storage/CUSA07010");
        raw.put("stage", "invalid");raw.put("gpu", "Mali-G77 MC9");
        Map<String,String> safe = DiagnosticEvent.safeContext(raw);
        assertEquals(3, safe.size());assertEquals("unknown",safe.get("title_id"));
        assertEquals("application",safe.get("stage"));assertEquals("Mali-G77 MC9",safe.get("gpu"));
        assertEquals("CUSA07010",DiagnosticEvent.title("cusa07010"));
    }
    @Test public void onlyRecordedNormalKillRetirementIsExpected() {
        assertNull(DiagnosticEvent.exit(2,9,"exit"));
        for (String stage : new String[]{null,"","application","game_boot","first_frame"})
            assertNotNull(DiagnosticEvent.exit(2,9,stage));
        for (int signal : new int[]{0,7,11,15})
            assertNotNull(DiagnosticEvent.exit(2,signal,"exit"));
    }
    @Test public void retirementStagePreservesActualFailureEvidence() {
        assertEquals("os_low_memory_kill",DiagnosticEvent.exit(3,0,"exit").category);
        assertEquals("game_java_crash",DiagnosticEvent.exit(4,0,"exit").category);
        assertEquals("game_native_crash",DiagnosticEvent.exit(5,11,"exit").category);
        assertEquals("game_anr",DiagnosticEvent.exit(6,0,"exit").category);
        for (int unknown : new int[]{0,13}) assertNotNull(DiagnosticEvent.exit(unknown,0,"exit"));
    }
    @Test public void androidExitReasonsDoNotConflateSegvAndOom() {
        assertEquals("game_native_crash",DiagnosticEvent.exit(5,11).category);
        assertEquals("os_low_memory_kill",DiagnosticEvent.exit(3,0).category);
        assertEquals("game_anr",DiagnosticEvent.exit(6,0).category);
        assertEquals("game_process_exit",DiagnosticEvent.exit(2,9).category);
        for (int expected : new int[]{1,10,11,16}) assertNull(DiagnosticEvent.exit(expected,0));
    }
}
