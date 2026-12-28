package app.lsx4.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;


final class DriverLicenseDialog {
    static void show(Activity owner) {
        String[] names = {"Mesa Turnip", "PanVK", "RADV Xclipse"};
        String[] paths = {"turnip-NOTICE.txt", "panvk-NOTICE.txt", "radv-NOTICE.txt"};
        new AlertDialog.Builder(owner).setTitle(R.string.driver_licenses)
                .setItems(names, (dialog, index) -> showText(owner, names[index], paths[index])).show();
    }

    private static void showText(Activity owner, String title, String path) {
        String text;
        try (InputStream input = owner.getAssets().open("licenses/drivers/" + path);
             ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            for (int count; (count = input.read(buffer)) != -1;) {
                if (output.size() + count > 4 * 1024 * 1024) throw new IllegalStateException("Notice is too large");
                output.write(buffer, 0, count);
            }
            text = new String(output.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception unavailable) { text = owner.getString(R.string.driver_licenses_unavailable); }
        String document = text;
        List<Integer> starts = pageStarts(document);
        int[] page = {0};
        TextView content = new TextView(owner);
        content.setTextSize(12); content.setTextIsSelectable(true);
        int padding = (int) (20 * owner.getResources().getDisplayMetrics().density);
        content.setPadding(padding, padding, padding, padding);
        ScrollView scroll = new ScrollView(owner); scroll.addView(content);
        AlertDialog dialog = new AlertDialog.Builder(owner).setTitle(title).setView(scroll)
                .setPositiveButton(R.string.driver_license_next, null)
                .setNegativeButton(R.string.driver_license_previous, null)
                .setNeutralButton(android.R.string.ok, null).create();
        Runnable render = () -> {
            content.setText(document.substring(starts.get(page[0]), starts.get(page[0] + 1)));
            dialog.setTitle(title + " (" + (page[0] + 1) + "/" + (starts.size() - 1) + ")");
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(page[0] > 0);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(page[0] + 2 < starts.size());
            scroll.scrollTo(0, 0);
        };
        dialog.setOnShowListener(ignored -> {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> { page[0]++; render.run(); });
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setOnClickListener(view -> { page[0]--; render.run(); });
            render.run();
        });
        dialog.show();
    }

    static List<Integer> pageStarts(String document) {
        List<Integer> starts = new ArrayList<>(); starts.add(0);
        int offset = 0;
        while (offset < document.length()) {
            int end = Math.min(document.length(), offset + 16384);
            if (end < document.length()) {
                int newline = document.lastIndexOf('\n', end - 1);
                if (newline > offset + 8192) end = newline + 1;
                if (Character.isHighSurrogate(document.charAt(end - 1))) end--;
            }
            starts.add(end); offset = end;
        }
        if (starts.size() == 1) starts.add(0);
        return starts;
    }
    private DriverLicenseDialog() { }
}
