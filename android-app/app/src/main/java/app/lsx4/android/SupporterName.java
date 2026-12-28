package app.lsx4.android;

final class SupporterName {
    private SupporterName() {}
    static String validate(String value) {
        String name = value == null ? "" : java.text.Normalizer.normalize(value.trim(), java.text.Normalizer.Form.NFKC);
        if (name.codePointCount(0, name.length()) > 40) throw new IllegalArgumentException("Name too long");
        for (int at = 0; at < name.length();) {
            int code = name.codePointAt(at);
            if (!(Character.isLetterOrDigit(code) || code == ' ' || code == '_' || code == '-' || code == '.' || code == '\''))
                throw new IllegalArgumentException("Use a public nickname");
            at += Character.charCount(code);
        }
        String folded = name.toLowerCase(java.util.Locale.ROOT);
        if (folded.contains("www.") || folded.contains("http") || folded.contains(".com") || folded.contains(".ru"))
            throw new IllegalArgumentException("Links are not public names");
        return name;
    }
}
