package app.lsx4.android;

import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;


final class DiagnosticEvent {
    static final String[] STAGES = {"application", "library", "game_activity", "runtime_load",
            "runtime_init", "game_boot", "surface", "first_frame", "running", "paused", "exit"};
    static final String[] KEYS = {"title_id", "platform", "stage", "category", "error_code",
            "evidence", "exception_class", "source_process", "api_level", "manufacturer", "model",
            "soc", "abi", "gpu", "gpu_vendor", "vulkan_api", "driver_requested", "driver_effective",
            "driver_version", "driver_route", "cpu_backend", "source_resolution", "output_resolution",
            "auto_graphics", "ram_total_mb", "ram_available_mb", "java_heap_mb", "native_heap_mb",
            "low_memory", "device_tier", "elapsed_ms", "exit_reason", "exit_status", "pss_kb", "rss_kb",
            "native_build_id", "native_module", "native_relative_pc", "trace_available", "diagnostic_test",
            "driver_context_source", "cpu_context_source", "memory_context_source"};
    private static final Pattern VK = Pattern.compile("\\bVK_ERROR_[A-Z0-9_]+\\b");
    private static final Pattern VK_RESULT = Pattern.compile("\\bvk[A-Z][a-zA-Z0-9_]*[^\\r\\n]{0,100}?(?:result|error|failed)[=: ]+(-[0-9]{1,11})", Pattern.CASE_INSENSITIVE);
    final String category;
    final String code;
    final String evidence;

    DiagnosticEvent(String category, String code, String evidence) {
        this.category = token(category, 64);
        this.code = token(code, 64);
        this.evidence = token(evidence, 48);
    }

    static String token(String value, int limit) {
        if (value == null) return "unknown";
        String safe = value.replaceAll("[^a-zA-Z0-9_.:+() -]", "_");
        return safe.substring(0, Math.min(limit, safe.length()));
    }

    static String title(String value) {
        return value != null && value.matches("(?i)(CUSA|PPSA|PCSA|PCSB|SLUS|SLES)[0-9]{5}")
                ? value.toUpperCase(Locale.ROOT) : "unknown";
    }

    static String stage(String value) {
        for (String known : STAGES) if (known.equals(value)) return known;
        return "application";
    }

    static Map<String, String> safeContext(Map<String, ?> input) {
        Map<String, String> result = new LinkedHashMap<>();
        for (String key : KEYS) {
            Object value = input.get(key);
            if (value == null) continue;
            String text = String.valueOf(value);
            if (key.equals("title_id")) text = title(text);
            else if (key.equals("stage")) text = stage(text);
            else text = token(text, 160);
            result.put(key, text);
        }
        return result;
    }

    static DiagnosticEvent exception(Throwable error) {
        if (error instanceof OutOfMemoryError) return new DiagnosticEvent("java_oom", "allocation_failed", "java_exception_type");
        if (error instanceof UnsatisfiedLinkError) return new DiagnosticEvent("native_load_failed", "link_error", "java_exception_type");
        if (error instanceof java.io.FileNotFoundException) return new DiagnosticEvent("file_unavailable", "not_found_or_permission", "java_exception_type");
        if (error instanceof SecurityException) return new DiagnosticEvent("permission_denied", "security_exception", "java_exception_type");
        return new DiagnosticEvent("java_exception", "uncaught_or_reported", "java_exception_type");
    }

    static DiagnosticEvent nativeLine(String raw) {
        if (raw == null || raw.length() > 8192) return null;
        if (raw.contains("[EXECUTOR_INDEX_BUFFER_INVALID]")) {
            for (String reason : new String[]{"range", "snapshot", "host_span"}) {
                if (raw.endsWith("reason=" + reason))
                    return new DiagnosticEvent("invalid_graphics_resource", "index_" + reason,
                            "native_index_contract_rejected");
            }
            return null;
        }
        Matcher vk = VK.matcher(raw);
        if (vk.find()) return vulkan(vk.group());
        Matcher numeric = VK_RESULT.matcher(raw);
        if (numeric.find()) return vulkan(numeric.group(1));
        String line = raw.toLowerCase(Locale.ROOT);
        if ((line.contains("shader") || line.contains("spir-v") || line.contains("spirv"))
                && (line.contains("compilation failed") || line.contains("failed to compile")
                || line.contains("validation failed")))
            return new DiagnosticEvent("shader_failure", "compiler_or_validator_failed", "explicit_native_error");
        if (line.contains("pipeline creation failed") || line.contains("failed to create graphics pipeline"))
            return new DiagnosticEvent("pipeline_failure", "creation_failed", "explicit_native_error");
        if (line.contains("required") && (line.contains("vulkan") || line.contains("extension"))
                && (line.contains("not supported") || line.contains("unavailable")))
            return new DiagnosticEvent("missing_graphics_capability", "required_feature_unavailable", "explicit_native_error");
        return null;
    }

    private static DiagnosticEvent vulkan(String value) {
        String category = "vulkan_error";
        if (value.equals("VK_ERROR_OUT_OF_HOST_MEMORY") || value.equals("-1")) category = "vulkan_host_oom";
        else if (value.equals("VK_ERROR_OUT_OF_DEVICE_MEMORY") || value.equals("-2")) category = "vulkan_device_oom";
        else if (value.equals("VK_ERROR_DEVICE_LOST") || value.equals("-4")) category = "vulkan_device_lost";
        else if (value.equals("VK_ERROR_FEATURE_NOT_PRESENT") || value.equals("VK_ERROR_EXTENSION_NOT_PRESENT")
                || value.equals("-7") || value.equals("-8")) category = "missing_graphics_capability";
        return new DiagnosticEvent(category, value, "vulkan_result");
    }

    RuntimeException report(Throwable original) {
        RuntimeException report = new RuntimeException("LSX4 " + category + " " + code);
        if (original == null) {
            report.setStackTrace(new StackTraceElement[]{new StackTraceElement(
                    "app.lsx4.diagnostic." + category, "observed", "DiagnosticEvent", -1)});
        } else {
            StackTraceElement[] raw = original.getStackTrace();
            StackTraceElement[] safe = new StackTraceElement[Math.min(48, raw.length)];
            for (int i = 0; i < safe.length; i++) {
                StackTraceElement frame = raw[i];
                String file = frame.getFileName();
                if (file != null && (file.contains("/") || file.contains("\\"))) file = "redacted";
                safe[i] = new StackTraceElement(token(frame.getClassName(), 180),
                        token(frame.getMethodName(), 100), file, frame.getLineNumber());
            }
            report.setStackTrace(safe);
        }

        return report;
    }

    static DiagnosticEvent exit(int reason, int status, String stage) {


        if (reason == 2 && status == 9 && "exit".equals(stage)) return null;
        return exit(reason, status);
    }

    static DiagnosticEvent exit(int reason, int status) {
        switch (reason) {
            case 3: return new DiagnosticEvent("os_low_memory_kill", "low_memory", "android_exit_reason");
            case 4: return new DiagnosticEvent("game_java_crash", "java_crash", "android_exit_reason");
            case 5: return new DiagnosticEvent("game_native_crash", "signal_" + status, "android_exit_reason");
            case 6: return new DiagnosticEvent("game_anr", "anr", "android_exit_reason");
            case 1: case 10: case 11: case 16: return null;
            default: return new DiagnosticEvent("game_process_exit", "reason_" + reason, "android_exit_reason_unknown_cause");
        }
    }
}
