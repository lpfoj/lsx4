package app.lsx4.android;


final class RemoteDiagnosticsPolicy {
    private RemoteDiagnosticsPolicy() { }
    static boolean configured(boolean localDiagnostics, boolean automaticUpload, String url, String token) {
        return localDiagnostics && automaticUpload && url != null && url.startsWith("https://")
                && token != null && !token.isEmpty();
    }
}
