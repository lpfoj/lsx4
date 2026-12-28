package app.lsx4.android;

import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class SupporterPurchaseView extends LinearLayout {
    interface Listener {
        void purchase(String publicName, boolean publicConsent);
        void restore();
        void terms();
    }
    private final TextView buy, price, status;
    private final EditText name;
    private final CheckBox consent;
    private final SkinSpec skin;
    private boolean available, busy;

    SupporterPurchaseView(Context context, Listener listener) {
        super(context); skin = UiSkin.current(context);
        setOrientation(VERTICAL); setPadding(dp(20), dp(18), dp(20), dp(14));
        GradientDrawable background = new GradientDrawable(); background.setColor(skin.surface);
        background.setCornerRadius(dp(22)); setBackground(background);
        ScrollView scroll = new ScrollView(context); scroll.setFillViewport(false);
        LinearLayout body = new LinearLayout(context); body.setOrientation(VERTICAL);
        scroll.addView(body, new ScrollView.LayoutParams(-1, -2));
        TextView title = text(R.string.supporter_purchase_title, 23, skin.foreground);
        title.setTypeface(null, Typeface.BOLD); body.addView(title, params(0, 0));
        TextView offer = text(R.string.supporter_offer_title, 18, skin.accent);
        offer.setTypeface(null, Typeface.BOLD); body.addView(offer, params(10, 0));
        body.addView(text(R.string.supporter_purchase_body, 15, skin.foreground), params(12, 0));
        body.addView(text(R.string.supporter_one_time, 13, skin.muted()), params(8, 0));
        body.addView(text(R.string.supporter_name_label, 15, skin.foreground), params(20, 0));
        name = new EditText(context); name.setSingleLine(true); name.setTextSize(16);
        name.setTextColor(skin.foreground); name.setHintTextColor(skin.muted());
        name.setHint(R.string.supporter_name_hint); name.setMinHeight(dp(50));
        name.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(80)});
        name.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        name.setBackgroundTintList(android.content.res.ColorStateList.valueOf(skin.accent));
        body.addView(name, params(4, 0));
        body.addView(text(R.string.supporter_name_description, 13, skin.muted()), params(8, 0));
        consent = new CheckBox(context); consent.setText(R.string.supporter_terms_accept);
        consent.setTextColor(skin.foreground); consent.setTextSize(13); consent.setMinHeight(dp(48));
        consent.setVisibility(GONE); body.addView(consent, params(8, 0));
        TextView terms = text(R.string.supporter_terms_link, 13, skin.accent);
        terms.setMinHeight(dp(40)); terms.setGravity(Gravity.CENTER_VERTICAL);
        terms.setOnClickListener(v -> listener.terms()); body.addView(terms, params(0, 0));
        addView(scroll, new LayoutParams(-1, 0, 1));
        status = text(0, 13, skin.foreground); status.setVisibility(GONE); addView(status, params(6, 0));
        price = text(R.string.supporter_price_loading, 14, skin.muted());
        price.setGravity(Gravity.CENTER); addView(price, params(8, 8));
        buy = text(R.string.supporter_buy, 16, skin.foreground);
        buy.setTypeface(null, Typeface.BOLD); buy.setMinHeight(dp(50)); buy.setGravity(Gravity.CENTER);
        buy.setPadding(dp(12), dp(10), dp(12), dp(10));
        buy.setBackground(new SkinRenderer(getResources().getDisplayMetrics().density).drawable(skin, true));
        buy.setOnClickListener(v -> {
            if (!GoldFeatures.purchasesAvailable()) return;
            String value = name.getText().toString().trim();
            try { SupporterName.validate(value); }
            catch (IllegalArgumentException invalid) { name.setError(context.getString(R.string.supporter_invalid_name)); return; }
            listener.purchase(value, !value.isEmpty() && consent.isChecked());
        }); addView(buy, new LayoutParams(-1, -2));
        TextView restore = text(R.string.supporter_restore, 14, skin.accent);
        restore.setMinHeight(dp(48)); restore.setGravity(Gravity.CENTER);
        restore.setOnClickListener(v -> { if (GoldFeatures.purchasesAvailable()) listener.restore(); });
        addView(restore, params(2, 0));
        consent.setOnCheckedChangeListener((button, checked) -> update());
        name.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                consent.setVisibility(s.toString().trim().isEmpty() ? GONE : VISIBLE); update();
            }
            public void afterTextChanged(Editable text) { }
        }); update();
        if (!GoldFeatures.purchasesAvailable()) setVisibility(GONE);
    }
    void setOffer(String formattedPrice, boolean enabled) {
        available = GoldFeatures.purchasesAvailable() && enabled;
        price.setText(formattedPrice == null ? getContext().getString(R.string.supporter_unavailable)
                : getContext().getString(R.string.supporter_price, formattedPrice));
        update();
    }
    void setBusy(boolean value) { busy = value; name.setEnabled(!value); consent.setEnabled(!value); update(); }
    void message(String value) { status.setText(value); status.setVisibility(value == null || value.isEmpty() ? GONE : VISIBLE); }
    private void update() {
        boolean permitted = name.getText().toString().trim().isEmpty() || consent.isChecked();
        buy.setEnabled(available && !busy && permitted); buy.setAlpha(buy.isEnabled() ? 1 : .45f);
        buy.setText(busy ? R.string.supporter_processing : R.string.supporter_buy);
    }
    private TextView text(int resource, int size, int color) {
        TextView text = new TextView(getContext()); if (resource != 0) text.setText(resource);
        text.setTextSize(size); text.setTextColor(color); text.setLineSpacing(dp(2), 1); return text;
    }
    private LayoutParams params(int top, int bottom) {
        LayoutParams params = new LayoutParams(-1, -2); params.setMargins(0, dp(top), 0, dp(bottom)); return params;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}
