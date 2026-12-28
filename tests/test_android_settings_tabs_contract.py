from pathlib import Path
import unittest

JAVA = Path(__file__).resolve().parents[1] / 'android-app/app/src/main/java/app/lsx4/android'

class SettingsTabsContract(unittest.TestCase):
    def test_switching_regular_tabs_keeps_one_activity_and_cached_controls(self):
        source = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        switch = source.split('private void selectPage(', 1)[1].split('@Override protected void onSaveInstanceState', 1)[0]
        self.assertIn('settingsPane.showPage(buildPage(screen), screen)', switch)
        for forbidden in ('startActivity', 'recreate()', '.edit()', 'editingPreferences ='):
            self.assertNotIn(forbidden, switch)
        page = source.split('private LinearLayout buildPage(', 1)[1].split('private void selectPage(', 1)[0]
        self.assertIn('if (cached != null) return cached', page)
        self.assertIn('root.removeViewAt(index)', page)

    def test_directory_has_scrollable_content_and_safe_back_hit_target(self):
        pane = (JAVA / 'SettingsPaneLayout.java').read_text(encoding='utf-8')
        self.assertIn('new ScrollView(context)', pane)
        self.assertIn('positions.put(current, body.getScrollY())', pane)
        self.assertIn('heading.setText(title == null ? rootTitle : title)', pane)
        self.assertIn('new LayoutParams(dp(48), dp(48))',pane)
        self.assertNotIn('HorizontalScrollView',pane)
        source = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('card.setMinimumHeight(dp(52))',source)
        self.assertIn('private void settingsBack()',source)
        self.assertIn('if (!"root".equals(selectedPage)) selectPage("root")',source)

    def test_only_generic_title_hides_in_landscape_and_returns_in_portrait(self):
        pane = (JAVA / 'SettingsPaneLayout.java').read_text(encoding='utf-8')
        self.assertIn('horizontal && !scoped && "root".equals(current) ? GONE : VISIBLE', pane)
        self.assertIn('heading.setVisibility(headingVisibility)', pane)
        source = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('ps5PlatformEditor || !gameTitleId.isEmpty(), this::settingsBack, () -> selectPage("root")', source)

    def test_resize_only_changes_metrics_and_never_preferences(self):
        source = (JAVA / 'UiCompactLayout.java').read_text(encoding='utf-8')
        self.assertIn('originals.get(view)', source)
        self.assertIn('base.sp, compact', source)
        self.assertIn('dp(view, 48)', source)
        self.assertIn('!(view instanceof android.widget.Spinner)', source)
        for forbidden in ('SharedPreferences', '.edit()', 'RuntimeBridge', 'setChecked', 'setSelection('):
            self.assertNotIn(forbidden, source)

    def test_scope_and_reset_are_not_changed_by_tabs(self):
        source = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('Ps5PlatformSettings.wrap(basePrefs()) : prefsForGame(this, gameTitleId)', source)
        self.assertIn('settingsPages.clear()', source)
        ps5=source.split('private void buildPs5Preset(',1)[1].split('private void addPs5BackendControl',1)[0]
        self.assertNotIn('"patches"',ps5)
        self.assertIn('intent.putExtra(Ps5PlatformSettings.EXTRA_PLATFORM, "ps5")', source)
        self.assertIn('state.putString(EXTRA_SCREEN, selectedPage)', source)

    def test_directory_keeps_every_android_category_and_scopes(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        root=source.split('private void buildRoot(',1)[1].split('private void buildGameRoot(',1)[0]
        game=source.split('private void buildGameRoot(',1)[1].split('private void buildPs5Preset(',1)[0]
        for route in ('graphics','gpu','patches','managed_optimizations','cpu_tuning','audio','controls','cache','other'):
            self.assertIn('"'+route+'"',root)
            self.assertIn('"'+route+'"',game)
        for route in ('general','sharing','ps5_preset'):
            self.assertIn('"'+route+'"',root)
        self.assertIn('thanksCategory()',root)
        self.assertIn('CommunityMembersActivity.class',root)
        self.assertLess(root.index('"general"'),root.index('"ps5_preset"'))
        self.assertLess(root.index('"ps5_preset"'),root.index('"sharing"'))
        self.assertLess(root.index('"sharing"'),root.index('thanksCategory()'))
        sharing=source.split('private void buildDataSharing(',1)[1].split('private void buildTestModeControls(',1)[0]
        self.assertIn('Telemetry.choose(this, checked, false)',sharing)
        self.assertNotIn('RemoteDiagnostics.',sharing)
        self.assertNotIn('LocalCrashDiagnostics.',sharing)
        self.assertNotIn('REQUEST_EXPORT_CRASH_REPORT',source)
        other=source.split('private void buildOther(',1)[1].split('private void buildDataSharing(',1)[0]
        self.assertIn('K_PERF_HUD',other)
        self.assertIn('buildTestModeControls(root)',other)

    def test_game_exit_stays_outside_scroll_content(self):
        source = (JAVA / 'MainActivity.java').read_text(encoding='utf-8')
        drawer = source.split('private void installGameSideMenu(', 1)[1].split('private void beginGameDrawerOpen', 1)[0]
        self.assertLess(drawer.index('menuScroll.addView(menuBody)'), drawer.index('gameMenuPanel.addView(exit,'))
        self.assertIn('exit.setMinHeight(dp(48))', drawer)
        self.assertIn('exitGameToLibrary()', drawer)

    def test_secondary_pages_compact_children_without_scaling_system_insets(self):
        for name in ('CommunityMembersActivity', 'CommunityRecognitionActivity', 'MenuSectionActivity', 'DeviceInfoActivity'):
            self.assertIn('UiCompactLayout.watch(root)', (JAVA / (name + '.java')).read_text(encoding='utf-8'))
        source = (JAVA / 'UiCompactLayout.java').read_text(encoding='utf-8')
        self.assertIn('layout.apply(insetRoot.getChildAt(index), compact)', source)
        self.assertNotIn('layout.apply(insetRoot,', source)

    def test_landscape_fields_reparent_without_rebuilding_or_writing_settings(self):
        source = (JAVA / 'SettingsPageLayout.java').read_text(encoding='utf-8')
        self.assertIn('originalParams.get(index)', source)
        self.assertIn('row.addView(child, params)', source)
        self.assertIn('if (compact == columns && !layoutDirty) return', source)
        for forbidden in ('SharedPreferences', 'setChecked', 'setSelection', 'RuntimeBridge'):
            self.assertNotIn(forbidden, source)

        self.assertNotIn('params.height = LayoutParams.MATCH_PARENT', source)
        self.assertNotIn('second.height = LayoutParams.MATCH_PARENT', source)

    def test_master_detail_keeps_all_original_category_click_handlers(self):
        pane=(JAVA/'SettingsPaneLayout.java').read_text(encoding='utf-8')
        self.assertIn('navigationRows.addAll(entries)',pane)
        self.assertIn('"settings:general".equals(row.getTag())',pane)
        self.assertIn('if (!hasGeneralPage) navigationRows.add(generalRow)',pane)
        self.assertIn('split.addView(body, detail)',pane)
        self.assertIn('split.addView(navigationScroll',pane)
        self.assertIn('arrangeNavigation(narrow)',pane)
        page=(JAVA/'SettingsPageLayout.java').read_text(encoding='utf-8')
        take=page.split('List<View> takeNavigation()',1)[1].split('void arrange(',1)[0]
        self.assertIn('for (View child : original) if (isNavigation(child))',take)
        self.assertIn('if (sidebarNavigation && isNavigation(child)) continue',page)
        self.assertNotIn('setOnClickListener',take)
        self.assertIn('navigationScroll.setVisibility(horizontal ? VISIBLE : GONE)',pane)
        self.assertIn('configureNavigation(horizontal)',pane)
        self.assertIn('view.setBackground(backdrop.glass(view, 14))',pane)
        self.assertIn('LinearLayout content, SettingsPageLayout directory',pane)
        self.assertIn('setNavigation(directory, general)',pane)
        activity=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('buildPage(screen), (SettingsPageLayout) buildPage("root"), scope',activity)

    def test_general_reuses_menu_preferences_not_game_audio_or_graphics(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        root=source.split('private void buildGeneral(',1)[1].split('private void buildRoot(',1)[0]
        for token in ('getSharedPreferences("lsx4_library_layout", MODE_PRIVATE)',
                      'R.string.ui_auto_rotate','MenuSoundEngine.KEY_EFFECTS','MenuSoundEngine.KEY_MUSIC',
                      'settingsSounds.setMusicEnabled(checked)','UiOrientation.apply(this)'):
            self.assertIn(token,root)
        self.assertNotIn('K_AUDIO_',root)
        self.assertNotIn('K_RES_MODE',root)
        pane=(JAVA/'SettingsPaneLayout.java').read_text(encoding='utf-8')
        self.assertIn('view.getBackground() instanceof GradientDrawable',pane)
        self.assertIn('view instanceof android.widget.Button',pane)
        self.assertIn('applyGlass(content);',pane)

    def test_general_controls_only_exist_after_opening_the_category(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        directory=source.split('private void buildRoot(',1)[1].split('private void buildGameRoot(',1)[0]
        for token in ('new CheckBox','Spinner language','MenuSoundEngine.KEY_EFFECTS','MenuSoundEngine.KEY_MUSIC','R.string.ui_auto_rotate'):
            self.assertNotIn(token,directory)
        general=source.split('private void buildGeneral(',1)[1].split('private void buildRoot(',1)[0]
        self.assertIn('Spinner language',general)
        for label in ('ui_auto_rotate','home_sound_effects','home_music'):
            self.assertIn('R.string.'+label,general)
        self.assertIn('case "general":\n                    buildGeneral(root)',source)
        self.assertIn('case "general": return getString(R.string.section_general)',source)

    def test_data_sharing_links_policy_instead_of_duplicating_its_text(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        sharing=source.split('private void buildDataSharing(',1)[1].split('private void buildTestModeControls(',1)[0]
        self.assertIn('https://lsx4.app/privacy/',sharing)
        self.assertNotIn('R.string.firebase_consent',sharing)
        self.assertNotIn('root.addView(section(getString(R.string.server_data_title)))',sharing)

    def test_field_labels_are_responsive_and_original_controls_stay_intact(self):
        source=(JAVA/'SettingsFieldRow.java').read_text(encoding='utf-8')
        self.assertIn('SettingsFieldPolicy.inline(width)',source)
        self.assertIn('addView(control, new LayoutParams(-1, -2))',source)
        self.assertIn('caption.setLabelFor(control.getId())',source)
        for forbidden in ('SharedPreferences','setChecked','setSelection','setOnItemSelectedListener','setOnCheckedChangeListener'):
            self.assertNotIn(forbidden,source)
        activity=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertNotIn('dp(174)',activity)
        self.assertIn('outputContainer.setPadding(0, 0, 0, 0)',activity)
        self.assertIn('parameterContainer.setTag("ui:section")',activity)
        self.assertIn('SettingsFieldPolicy.canPair', (JAVA/'SettingsPageLayout.java').read_text(encoding='utf-8'))

    def test_auto_preview_callbacks_do_not_write_disabled_manual_resolution(self):
        source=(JAVA/'SettingsActivity.java').read_text(encoding='utf-8')
        callback=source.split('resolution.setOnItemSelectedListener(saveSpinner(position -> {',1)[1].split('TextView fsrHint',1)[0]
        self.assertLess(callback.index('if (!resolution.isEnabled()) return'),callback.index('prefs(this).edit()'))
        output=source.split('outputResolution.setOnItemSelectedListener(saveSpinner(position -> {',1)[1].split('container.addView(settingRow',1)[0]
        self.assertLess(output.index('if (!outputResolution.isEnabled()) return'),output.index('prefs(this).edit()'))
        self.assertIn('settingRow(getString(R.string.language), language).compactCaption()',source)

    def test_initial_home_orientation_uses_measured_bounds_not_stale_activity_metrics(self):
        source = (JAVA / 'PlayStationHomeView.java').read_text(encoding='utf-8')
        resize = source.split('protected void onSizeChanged(', 1)[1].split('private void rebuildShaders', 1)[0]
        self.assertIn('UiOrientationPolicy.layoutForBounds(layout, w, h)', resize)
        self.assertIn('if (fitting != layout) setLayoutMode(fitting)', resize)
        self.assertNotIn('.edit()', resize)

if __name__ == '__main__': unittest.main()
