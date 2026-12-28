package app.lsx4.android;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.app.Dialog;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.text.format.Formatter;
import android.util.LruCache;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.GridLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;


final class GameCacheBrowser extends Dialog {
    private final Activity activity;
    private final MenuSoundEngine sounds;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final LruCache<String, Bitmap> icons = new LruCache<String, Bitmap>(8 * 1024 * 1024) {
        @Override protected int sizeOf(String key, Bitmap value) { return value.getAllocationByteCount(); }
    };
    private final Set<String> requested = new HashSet<>();
    private final Set<String> failedIcons = new HashSet<>();
    private final List<CacheCube> cubes = new ArrayList<>();
    private final LinearLayout body, detail;
    private final ScrollView scroll;
    private final ScrollView detailScroll;
    private final GridLayout grid;
    private final TextView summary, status, selectedTitle, amounts;
    private final Button clear;
    private final long started = android.os.SystemClock.uptimeMillis();
    private GameCacheManager.Entry selected;
    private AlertDialog confirmation;
    private boolean released, deleting;
    private int columns;
    private final Runnable animate = new Runnable() {
        @Override public void run() {
            if (released) return;
            if (isShowing() && scroll.isShown() && scroll.getWindowVisibility() == View.VISIBLE) {
                int top = scroll.getScrollY(), bottom = top + scroll.getHeight();
                for (CacheCube cube : cubes) {
                    if (cube.getBottom() >= top && cube.getTop() <= bottom) cube.invalidate();
                }
            }
            handler.postDelayed(this, 33L);
        }
    };

    GameCacheBrowser(Activity activity, MenuSoundEngine sounds, PlayStationHomeView home) {
        super(activity);
        this.activity = activity;
        this.sounds = sounds;
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        FrameLayout root = new FrameLayout(activity) {
            @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
                super.onSizeChanged(w, h, oldw, oldh);
                post(() -> arrange(w, h));
            }
        };
        root.setPadding(dp(22), dp(8), dp(22), dp(18));
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0x9910182b, 0x3010182b, 0x9910182b}));
        LinearLayout page = new LinearLayout(activity);
        page.setOrientation(LinearLayout.VERTICAL);
        root.addView(page, new FrameLayout.LayoutParams(-1, -1));
        View systemStatus = home.createSystemStatusStrip();
        systemStatus.setTag("cache-system-status");
        page.addView(systemStatus, new LinearLayout.LayoutParams(-1, dp(28)));
        LinearLayout header = new LinearLayout(activity);
        header.setGravity(Gravity.CENTER_VERTICAL);
        Button back = button(activity.getString(R.string.cache_browser_back));
        back.setOnClickListener(v -> dismiss());
        header.addView(back, new LinearLayout.LayoutParams(-2, dp(48)));
        LinearLayout titles = new LinearLayout(activity);
        titles.setOrientation(LinearLayout.VERTICAL);
        titles.setPadding(dp(16), 0, 0, 0);
        TextView title = label(activity.getString(R.string.menu_render_cache), 20, Color.WHITE);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        titles.addView(title);
        summary = label(activity.getString(R.string.cache_scanning), 12, 0xffc0d2e6);
        titles.addView(summary);
        header.addView(titles, new LinearLayout.LayoutParams(0, -2, 1f));
        page.addView(header, new LinearLayout.LayoutParams(-1, -2));
        body = new LinearLayout(activity);
        page.addView(body, new LinearLayout.LayoutParams(-1, 0, 1f));
        scroll = new ScrollView(activity);
        scroll.setFillViewport(true);
        scroll.setClipToPadding(false);
        scroll.setVerticalScrollBarEnabled(false);
        grid = new GridLayout(activity) {
            @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
                super.onSizeChanged(w, h, oldw, oldh);
                if (w != oldw) post(() -> layoutCubes(w));
            }
        };
        grid.setPadding(dp(4), dp(12), dp(4), dp(12));
        scroll.addView(grid, new ScrollView.LayoutParams(-1, -2));
        detail = new LinearLayout(activity);
        detail.setOrientation(LinearLayout.VERTICAL);
        detail.setPadding(dp(18), dp(16), dp(18), dp(16));
        GradientDrawable panel = new GradientDrawable();
        panel.setColor(0x80121d30);
        panel.setCornerRadius(dp(20));
        panel.setStroke(dp(1), 0x337ba6d5);
        detail.setBackground(panel);
        detailScroll = new ScrollView(activity);
        detailScroll.setVerticalScrollBarEnabled(false);
        detailScroll.addView(detail);
        selectedTitle = label(activity.getString(R.string.cache_browser_select), 17, Color.WHITE);
        selectedTitle.setTypeface(null, android.graphics.Typeface.BOLD);
        detail.addView(selectedTitle);
        amounts = label("", 13, 0xffc0d2e6);
        amounts.setPadding(0, dp(8), 0, dp(12));
        detail.addView(amounts);
        clear = button(activity.getString(R.string.cache_delete_confirm));
        clear.setVisibility(View.GONE);
        clear.setOnClickListener(v -> confirmDelete());
        detail.addView(clear);
        status = label(activity.getString(R.string.cache_scanning), 15, Color.WHITE);
        status.setGravity(Gravity.CENTER);
        status.setPadding(dp(28), dp(28), dp(28), dp(28));
        grid.addView(status);
        setContentView(root);
        Window window = getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
        }
        setOnDismissListener(d -> release());
    }

    @Override public void show() {
        super.show();
        Window window = getWindow();
        if (window != null) {
            window.setLayout(-1, -1);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                WindowManager.LayoutParams attributes = window.getAttributes();
                attributes.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                window.setAttributes(attributes);
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                window.setDecorFitsSystemWindows(false);
                WindowInsetsController controller = window.getDecorView().getWindowInsetsController();
                if (controller != null) {
                    controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                    controller.hide(WindowInsets.Type.systemBars());
                }
            }
        }
        handler.post(animate);
        scan();
    }

    private void arrange(int width, int height) {
        if (released || width <= 0 || height <= 0) return;
        boolean horizontal = width > height;
        body.removeAllViews();
        body.setOrientation(horizontal ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        LinearLayout.LayoutParams gridParams = new LinearLayout.LayoutParams(horizontal ? 0 : -1,
                horizontal ? -1 : 0, 1f);
        body.addView(scroll, gridParams);
        LinearLayout.LayoutParams detailParams = new LinearLayout.LayoutParams(horizontal
                ? Math.min(dp(290), width / 3) : -1, horizontal ? -1 : -2);
        detailParams.setMargins(horizontal ? dp(14) : 0, horizontal ? dp(12) : dp(8), 0, 0);
        body.addView(detailScroll, detailParams);
        grid.post(() -> layoutCubes(grid.getWidth()));
    }

    private void layoutCubes(int width) {
        if (width <= 0 || released) return;
        int nextColumns = Math.max(1, width / dp(142));
        if (grid.getColumnCount() != nextColumns) {

            for (int index = 0; index < grid.getChildCount(); index++) {
                View child = grid.getChildAt(index);
                GridLayout.LayoutParams params = (GridLayout.LayoutParams) child.getLayoutParams();
                params.columnSpec = GridLayout.spec(GridLayout.UNDEFINED);
                params.rowSpec = GridLayout.spec(GridLayout.UNDEFINED);
                child.setLayoutParams(params);
            }
        }
        columns = nextColumns;
        grid.setColumnCount(columns);
        int cell = Math.max(dp(80), (width - grid.getPaddingLeft() - grid.getPaddingRight()) / columns);
        if (cubes.isEmpty() && status.getParent() == grid) {
            GridLayout.LayoutParams params = new GridLayout.LayoutParams(GridLayout.spec(0), GridLayout.spec(0, columns));
            params.width = Math.max(0, width - grid.getPaddingLeft() - grid.getPaddingRight());
            params.height = ViewGroup.LayoutParams.WRAP_CONTENT;
            status.setLayoutParams(params);
        }
        for (int index = 0; index < cubes.size(); index++) {
            GridLayout.LayoutParams params = new GridLayout.LayoutParams(
                    GridLayout.spec(index / columns), GridLayout.spec(index % columns));
            params.width = cell;
            params.height = dp(180);
            cubes.get(index).setLayoutParams(params);
        }
    }

    private void scan() {
        worker.execute(() -> {
            List<GameCacheManager.Entry> entries = null;
            Exception failure = null;
            try { entries = GameCacheManager.scan(activity); } catch (Exception error) { failure = error; }
            final List<GameCacheManager.Entry> result = entries;
            final Exception error = failure;
            handler.post(() -> {
                if (released) return;
                deleting = false;
                grid.removeAllViews();
                cubes.clear();
                if (error != null || result == null || result.isEmpty()) {
                    status.setText(error == null ? activity.getString(R.string.cache_empty)
                            : activity.getString(R.string.cache_scan_failed, error.getLocalizedMessage()));
                    grid.addView(status);
                    summary.setText("");
                    selected = null;
                    selectedTitle.setText(R.string.cache_browser_select);
                    amounts.setText("");
                    clear.setVisibility(View.GONE);
                    layoutCubes(grid.getWidth());
                    return;
                }
                long total = 0;
                for (GameCacheManager.Entry entry : result) {
                    total = total > Long.MAX_VALUE - entry.totalBytes() ? Long.MAX_VALUE : total + entry.totalBytes();
                    CacheCube cube = new CacheCube(entry, cubes.size());
                    cubes.add(cube);
                    grid.addView(cube);
                }
                summary.setText(activity.getString(R.string.cache_browser_summary, result.size(), size(total)));
                layoutCubes(grid.getWidth());
                select(result.get(0));
            });
        });
    }

    private void select(GameCacheManager.Entry entry) {
        selected = entry;
        selectedTitle.setText(entry.title);
        amounts.setText(entry.titleId + "\n" + size(entry.totalBytes()) + "\n"
                + activity.getString(R.string.cache_size_breakdown, size(entry.jitBytes), size(entry.gpuBytes)));
        clear.setContentDescription(activity.getString(R.string.cache_delete_action, entry.title));
        clear.setVisibility(View.VISIBLE);
        clear.setEnabled(!deleting);
        for (CacheCube cube : cubes) cube.setSelected(cube.entry == entry);
    }

    private void confirmDelete() {
        final GameCacheManager.Entry entry = selected;
        if (entry == null || deleting || released) return;
        confirmation = new AlertDialog.Builder(activity).setTitle(R.string.cache_delete_title)
                .setMessage(activity.getString(R.string.cache_delete_message, entry.title, size(entry.totalBytes())))
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(R.string.cache_delete_confirm, (dialog, which) -> {
                    if (gameRunning()) {
                        Toast.makeText(activity, R.string.cache_delete_game_running, Toast.LENGTH_LONG).show();
                        return;
                    }
                    deleting = true;
                    clear.setEnabled(false);
                    worker.execute(() -> {
                        Exception failure = null;
                        try {
                            if (gameRunning()) throw new java.io.IOException(activity.getString(R.string.cache_delete_game_running));
                            GameCacheManager.delete(activity, entry);
                        } catch (Exception error) { failure = error; }
                        final Exception error = failure;
                        handler.post(() -> {
                            if (released) return;
                            deleting = false;
                            clear.setEnabled(true);
                            Toast.makeText(activity, error == null
                                    ? activity.getString(R.string.cache_deleted, entry.title)
                                    : activity.getString(R.string.cache_delete_failed, error.getLocalizedMessage()),
                                    Toast.LENGTH_LONG).show();
                            if (error == null) scan();
                        });
                    });
                }).show();
    }

    private boolean gameRunning() {
        ActivityManager manager = activity.getSystemService(ActivityManager.class);
        List<ActivityManager.RunningAppProcessInfo> processes = manager == null ? null : manager.getRunningAppProcesses();
        if (processes != null) for (ActivityManager.RunningAppProcessInfo process : processes) {
            if ((activity.getPackageName() + ":game").equals(process.processName)
                    && process.importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_SERVICE) return true;
        }
        return false;
    }

    void release() {
        if (released) return;
        released = true;
        if (confirmation != null) confirmation.dismiss();
        handler.removeCallbacksAndMessages(null);
        worker.shutdownNow();
        icons.evictAll();
    }

    private Bitmap icon(File file) {
        if (file == null) return null;
        String key = file.getAbsolutePath();
        Bitmap cached = icons.get(key);
        if (cached != null || released || failedIcons.contains(key) || !requested.add(key)) return cached;
        worker.execute(() -> {
            Bitmap bitmap = null;
            try {
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeFile(key, options);
                if (options.outWidth > 0 && options.outHeight > 0) {
                    int sample = 1;
                    while (options.outWidth / sample > 256 || options.outHeight / sample > 256) sample *= 2;
                    options.inJustDecodeBounds = false;
                    options.inSampleSize = sample;
                    bitmap = BitmapFactory.decodeFile(key, options);
                }
            } catch (Exception ignored) { }
            final Bitmap loaded = bitmap;
            handler.post(() -> {
                if (released) { if (loaded != null) loaded.recycle(); return; }
                requested.remove(key);
                if (loaded != null) icons.put(key, loaded);
                else failedIcons.add(key);
            });
        });
        return null;
    }

    private final class CacheCube extends View {
        final GameCacheManager.Entry entry;
        final int order;
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        final android.text.TextPaint labelPaint = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
        final Matrix matrix = new Matrix();
        final Path path = new Path();
        final float[] points = new float[24], quad = new float[8], source = new float[8];
        final Integer[] faces = {0, 1, 2, 3, 4, 5};
        final float[] depth = new float[6];
        final int[][] vertices = {{0,1,2,3},{5,4,7,6},{4,0,3,7},{1,5,6,2},{4,5,1,0},{3,2,6,7}};
        final Drawable fallback = activity.getDrawable(R.drawable.ic_render_cache).mutate();

        CacheCube(GameCacheManager.Entry entry, int order) {
            super(activity);
            this.entry = entry;
            this.order = order;
            setFocusable(true);
            setClickable(true);
            setContentDescription(entry.title + ", " + entry.titleId + ", " + size(entry.totalBytes()));
            setOnClickListener(v -> { select(entry); if (sounds != null) sounds.confirm(); });
            setOnFocusChangeListener((v, focused) -> { if (focused) select(entry); });
        }

        @Override protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            float side = Math.min(dp(94), getWidth() * .64f), half = side / 2f;
            float cx = getWidth() / 2f, cy = dp(72);
            float angle = (android.os.SystemClock.uptimeMillis() - started) * .00035f + order * .44f;
            float cos = (float) Math.cos(angle), sin = (float) Math.sin(angle);
            float pitch = .17f * (float) Math.sin(angle * .6f), cp = (float) Math.cos(pitch), sp = (float) Math.sin(pitch);
            paint.setColor(isSelected() ? 0x6685c5ff : 0x3013192b);
            canvas.drawOval(cx - half, cy + half * .85f, cx + half, cy + half * 1.22f, paint);
            for (int vertex = 0; vertex < 8; vertex++) {
                float x = (vertex == 0 || vertex == 3 || vertex == 4 || vertex == 7) ? -half : half;
                float y = (vertex == 0 || vertex == 1 || vertex == 4 || vertex == 5) ? -half : half;
                float z = vertex < 4 ? half * .36f : -half * .36f;
                float rx = x * cos + z * sin, rz = z * cos - x * sin;
                float ry = y * cp - rz * sp;
                rz = y * sp + rz * cp;
                float perspective = dp(500) / (dp(500) - rz);
                points[vertex * 3] = cx + rx * perspective;
                points[vertex * 3 + 1] = cy + ry * perspective;
                points[vertex * 3 + 2] = rz;
            }
            for (int face = 0; face < 6; face++) {
                depth[face] = 0;
                for (int vertex : vertices[face]) depth[face] += points[vertex * 3 + 2];
            }
            Arrays.sort(faces, (a,b) -> Float.compare(depth[a], depth[b]));
            Bitmap bitmap = icon(entry.icon);
            for (int face : faces) {
                path.rewind();
                for (int corner = 0; corner < 4; corner++) {
                    int vertex = vertices[face][corner];
                    quad[corner * 2] = points[vertex * 3];
                    quad[corner * 2 + 1] = points[vertex * 3 + 1];
                    if (corner == 0) path.moveTo(quad[0], quad[1]);
                    else path.lineTo(quad[corner * 2], quad[corner * 2 + 1]);
                }
                path.close();
                paint.setColor(face < 2 ? 0xff254976 : face < 4 ? 0xff17314f : 0xff375c82);
                canvas.drawPath(path, paint);
                if (face < 2) {
                    int bw = bitmap == null ? 128 : bitmap.getWidth(), bh = bitmap == null ? 128 : bitmap.getHeight();
                    source[0]=0; source[1]=0; source[2]=bw; source[3]=0;
                    source[4]=bw; source[5]=bh; source[6]=0; source[7]=bh;
                    matrix.reset();
                    matrix.setPolyToPoly(source, 0, quad, 0, 4);
                    canvas.save();
                    canvas.clipPath(path);
                    canvas.concat(matrix);
                    if (bitmap != null) canvas.drawBitmap(bitmap, 0, 0, paint);
                    else { fallback.setBounds(24, 24, 104, 104); fallback.draw(canvas); }
                    canvas.restore();
                }
                paint.setStyle(Paint.Style.STROKE);
                paint.setStrokeWidth(dp(1));
                paint.setColor(0x6682afe0);
                canvas.drawPath(path, paint);
                paint.setStyle(Paint.Style.FILL);
            }
            labelPaint.setTextAlign(Paint.Align.CENTER);
            labelPaint.setColor(Color.WHITE);
            labelPaint.setTextSize(sp(12));
            String title = TextUtils.ellipsize(entry.title, labelPaint,
                    getWidth() - dp(14), TextUtils.TruncateAt.END).toString();
            canvas.drawText(title, cx, dp(140), labelPaint);
            labelPaint.setColor(0xffbfd0e5);
            labelPaint.setTextSize(sp(10));
            canvas.drawText(size(entry.totalBytes()), cx, dp(158), labelPaint);
        }
    }

    private Button button(String title) {
        Button button = new Button(activity);
        button.setText(title);
        button.setTextColor(Color.WHITE);
        button.setTextSize(13);
        button.setAllCaps(false);
        button.setPadding(dp(18), 0, dp(18), 0);
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(0x665075ab);
        shape.setCornerRadius(dp(14));
        shape.setStroke(dp(1), 0x6686aedc);
        button.setBackground(shape);
        return button;
    }

    private TextView label(String title, int size, int color) {
        TextView view = new TextView(activity);
        view.setText(title); view.setTextSize(size); view.setTextColor(color);
        return view;
    }
    private String size(long bytes) { return Formatter.formatFileSize(activity, bytes); }
    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
    private float sp(int value) { return value * activity.getResources().getDisplayMetrics().scaledDensity; }
}
