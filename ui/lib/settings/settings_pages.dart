import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../app_services.dart';
import '../community/pages.dart';
import '../core/platform_variant.dart';
import '../core/strings.dart';
import '../home/home_model.dart';
import '../host/host_api.dart';
import '../pages/lsx4_page.dart';
import '../theme/theme_scope.dart';
import 'catalogs.dart';
import 'privacy_pages.dart';
import 'scoped_settings.dart';
import 'widgets.dart';

Future<void> _push(BuildContext context, Widget page) =>
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => page));

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key, required this.model});

  final HomeModel model;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    final info = services.info;
    void native(String route) => services.host.openNative(route);
    final language = languageChoices.where(
      (choice) => choice.$1 == Strings.resolve(model.language),
    );
    return Lsx4Page(
      title: s.text('settings_title', 'Settings'),
      child: ListView(
        children: [
          SettingsSection(
            title: s.text('section_general', 'General'),
            children: [
              SettingsLink(
                icon: Icons.language,
                title: s.text('language', 'Language'),
                value: language.isEmpty ? null : language.first.$2,
                onTap: () => _push(context, LanguagePage(model: model)),
              ),
              SettingsLink(
                icon: Icons.campaign_outlined,
                title: s.text(
                  'bloggers_title',
                  'Blogers&Additional Information',
                ),
                onTap: () => _push(context, const BloggersPage()),
              ),
              SettingsLink(
                icon: Icons.favorite_outline,
                title: s.text('thanks_title', 'Thanks'),
                onTap: () => _push(context, const ThanksPage()),
              ),
              if (info.can('jitSetup'))
                SettingsLink(
                  icon: Icons.bolt,
                  title: s.text('jit.setup.title', 'Set up JIT'),
                  onTap: () => native('jitSetup'),
                ),
            ],
          ),
          SettingsSection(
            children: [
              SettingsLink(
                icon: Icons.account_circle_outlined,
                title: s.text('account_title', 'Account'),
                onTap: () => _push(context, const AccountPage()),
              ),
              SettingsLink(
                icon: Icons.people_outline,
                title: s.text('members_title', 'All users'),
                onTap: () => _push(context, const UsersPage()),
              ),
              if (info.can('settings.sharing'))
                SettingsLink(
                  icon: Icons.cloud_upload_outlined,
                  title: s.text('sharing_title', 'Send data to server'),
                  onTap: () => _push(context, const SharingPage()),
                ),
            ],
          ),
          SettingsSection(
            children: [
              SettingsLink(
                icon: Icons.build_outlined,
                title: s.text('patches_title', 'Game patches'),
                onTap: () => _push(context, const PatchesPage()),
              ),
              SettingsLink(
                icon: Icons.monitor,
                title: s.text('category_graphics', 'Graphics'),
                onTap: () => native('settings:graphics'),
              ),
              if (info.can('vulkanDrivers'))
                SettingsLink(
                  icon: Icons.memory,
                  title: s.text('graphics_gpu', 'GPU'),
                  onTap: () => native('settings:gpu'),
                ),
              SettingsLink(
                icon: Icons.auto_fix_high,
                title: s.text(
                  'category_managed_optimizations',
                  'Managed optimizations',
                ),
                onTap: () => _push(context, const ManagedOptimizationsPage()),
              ),
              SettingsLink(
                icon: Icons.developer_board,
                title: s.text('category_cpu_tuning', 'CPU tuning'),
                onTap: () => native('settings:cpu'),
              ),
              SettingsLink(
                icon: Icons.volume_up_outlined,
                title: s.text('category_audio', 'Audio'),
                onTap: () => _push(context, MenuAudioPage(model: model)),
              ),
              SettingsLink(
                icon: Icons.sports_esports_outlined,
                title: s.text('category_controls', 'Controls'),
                onTap: () => native('settings:controls'),
              ),
              SettingsLink(
                icon: Icons.layers_outlined,
                title: s.text('category_cache', 'Cache'),
                onTap: () => native('cache'),
              ),
              if (info.can('settings.hiddenGames'))
                SettingsLink(
                  icon: Icons.visibility_off_outlined,
                  title: s.text('game_hidden_title', 'Hidden games'),
                  onTap: () => _push(context, const HiddenGamesPage()),
                ),
              SettingsLink(
                icon: Icons.more_horiz,
                title: s.text('category_other', 'Other'),
                onTap: () => _push(context, OtherSettingsPage(model: model)),
              ),
              SettingsLink(
                icon: Icons.developer_board_outlined,
                title: s.text('ps5_preset_title', 'PS5 Settings'),
                onTap: () => native('settings:ps5'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

const List<(String, String)> languageChoices = [
  ('en', '🇬🇧 English'),
  ('es', '🇪🇸 Español'),
  ('fr', '🇫🇷 Français'),
  ('de', '🇩🇪 Deutsch'),
  ('pt-BR', '🇧🇷 Português (Brasil)'),
  ('ru', '🇷🇺 Русский'),
  ('zh', '🇨🇳 中文'),
];

class LanguagePage extends StatelessWidget {
  const LanguagePage({super.key, required this.model});

  final HomeModel model;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    return Lsx4Page(
      title: s.text('language', 'Language'),
      child: ListenableBuilder(
        listenable: model,
        builder: (context, _) => ListView(
          children: [
            SettingsSection(
              children: [
                for (final (tag, label) in languageChoices)
                  ListTile(
                    title: Text(
                      label,
                      style: TextStyle(color: theme.foreground),
                    ),
                    trailing: tag == Strings.resolve(model.language)
                        ? Icon(Icons.check, color: theme.accent)
                        : null,
                    onTap: () => model.setLanguage(tag),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class MenuAudioPage extends StatelessWidget {
  const MenuAudioPage({super.key, required this.model});

  final HomeModel model;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    return Lsx4Page(
      title: s.text('category_audio', 'Audio'),
      child: ListenableBuilder(
        listenable: model,
        builder: (context, _) => ListView(
          children: [
            SettingsSection(
              title: s.text('gold_menu_audio', 'Menu audio'),
              children: [
                SettingsSwitch(
                  title: s.text('home_sound_effects', 'Sound effects'),
                  value: model.effects,
                  onChanged: model.setEffects,
                ),
                SettingsSwitch(
                  title: s.text('home_music', 'Music'),
                  value: model.music,
                  onChanged: model.setMusic,
                ),
              ],
            ),
            if (services.info.can('settings.gameAudio'))
              SettingsSection(
                children: [
                  SettingsLink(
                    icon: Icons.speaker,
                    title: s.text('category_audio_summary', 'Audio output'),
                    onTap: () => services.host.openNative('settings:audio'),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class OtherSettingsPage extends StatelessWidget {
  const OtherSettingsPage({super.key, required this.model});

  final HomeModel model;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    final info = services.info;
    return Lsx4Page(
      title: s.text('category_other', 'Other'),
      child: ListenableBuilder(
        listenable: model,
        builder: (context, _) => ListView(
          children: [
            if (info.can('autoRotate') || info.can('executionModes'))
              SettingsSection(
                title: s.text('gold_display', 'Display'),
                children: [
                  if (info.can('autoRotate'))
                    SettingsSwitch(
                      title: s.text('ui_auto_rotate', 'Auto rotate'),
                      value: model.autoRotate,
                      onChanged: model.setAutoRotate,
                    ),
                  if (info.can('executionModes'))
                    SettingsSwitch(
                      title: s.text(
                        'Показывать JIT / No-JIT',
                        'Show JIT / No-JIT',
                      ),
                      subtitle: s.text(
                        'Название LSX4 и FPS остаются видны. Режим исполнения показывается только при включённом переключателе.',
                        'The LSX4 name and FPS stay visible. The execution mode is shown only when this switch is on.',
                      ),
                      value: model.showExecutionMode,
                      onChanged: model.setShowExecutionMode,
                    ),
                ],
              ),
            if (info.can('settings.moreOther'))
              SettingsSection(
                children: [
                  SettingsLink(
                    icon: Icons.tune,
                    title: s.text('category_other', 'Other'),
                    onTap: () => services.host.openNative('settings:other'),
                  ),
                ],
              ),
            SettingsSection(
              title: 'LSX4',
              children: [
                SettingsInfo(
                  title: s.text('version', 'Version'),
                  value: info.appVersion,
                ),
                if (services.platform == PlatformVariant.ios)
                  SettingsLink(
                    icon: Icons.menu_book_outlined,
                    title: s.text('gold_installation', 'Installation guide'),
                    onTap: () => services.host
                        .openUrl('https://github.com/lpfoj/lsx4/releases')
                        .catchError((Object _) {}),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class ManagedOptimizationsPage extends StatefulWidget {
  const ManagedOptimizationsPage({
    super.key,
    this.titleId,
    this.gameTitle,
    this.catalogue,
    this.presets,
  });

  final String? titleId;
  final String? gameTitle;

  final ManagedCatalogue? catalogue;
  final TitlePresets? presets;

  @override
  State<ManagedOptimizationsPage> createState() =>
      _ManagedOptimizationsPageState();
}

class _ManagedOptimizationsPageState extends State<ManagedOptimizationsPage> {
  ManagedCatalogue? _catalogue;
  ScopedSettings? _settings;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_catalogue == null) _load();
  }

  Future<void> _load() async {
    final services = AppServices.of(context);
    final bundle = DefaultAssetBundle.of(context);
    final catalogue = widget.catalogue ?? await ManagedCatalogue.load(bundle);
    final titleId = widget.titleId;
    final presets = titleId == null
        ? null
        : widget.presets ?? await TitlePresets.load(bundle);
    final settings = ScopedSettings(
      host: services.host,
      scope: titleId == null
          ? ScopedSettings.global
          : ScopedSettings.game(titleId),
      keys: catalogue.keys,
      titleDefaults: presets?.forTitle(titleId!, services.platform) ?? const {},
    );
    await settings.load();
    if (!mounted) return;
    setState(() {
      _catalogue = catalogue;
      _settings = settings;
    });
  }

  @override
  void dispose() {
    _settings?.dispose();
    super.dispose();
  }

  bool _checked(ManagedOption option) =>
      _settings!.value(option.key) as bool? ?? option.defaultEnabled;

  int _choice(ManagedChoice choice) {
    final settings = _settings!;
    final stored = settings.value(choice.key);
    if (stored is int) return stored;
    if (choice.legacyKey != null && settings.value(choice.legacyKey!) == true) {
      return choice.legacyWhenTrue ?? choice.defaultValue;
    }
    return choice.defaultValue;
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final platform = AppServices.of(context).platform;
    final catalogue = _catalogue, settings = _settings;
    return Lsx4Page(
      title: s.text('category_managed_optimizations', 'Managed optimizations'),
      child: catalogue == null || settings == null
          ? const Center(child: CircularProgressIndicator())
          : ListenableBuilder(
              listenable: settings,
              builder: (context, _) {
                String? caption(String key) => settings.isGame
                    ? (settings.overridden(key)
                          ? s.text('managed_custom_value', 'Custom')
                          : s.text('managed_inherited', 'Use global setting'))
                    : null;
                return ListView(
                  children: [
                    PageCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          if (widget.gameTitle != null)
                            Text(
                              widget.gameTitle!,
                              style: const TextStyle(
                                fontSize: 17,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          Text(
                            s.text(
                              'managed_next_launch',
                              'Changes apply when the game is restarted.',
                            ),
                          ),
                          SettingsHint(
                            s.text(
                              'managed_capabilities',
                              'Options depend on the selected CPU backend and device capabilities. Unsupported features keep their fallback.',
                            ),
                          ),
                          if (settings.isGame)
                            SettingsHint(
                              s.text(
                                'managed_scope_game',
                                'Game-specific changes override global settings.',
                              ),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 16),
                    for (final category in ManagedCatalogue.categories)
                      if (catalogue.options.any(
                            (o) =>
                                o.category == category &&
                                o.listedOnPlatform(platform),
                          ) ||
                          catalogue.choices.any((c) => c.category == category))
                        SettingsSection(
                          title: s.text('managed_group_$category', category),
                          children: [
                            for (final option in catalogue.options)
                              if (option.category == category &&
                                  option.listedOnPlatform(platform))
                                option.availableOn(platform)
                                    ? SettingsSwitch(
                                        title: s.text(
                                          option.labelKey,
                                          option.label,
                                        ),
                                        subtitle: option.hintKey.isEmpty
                                            ? null
                                            : s.text(option.hintKey, ''),
                                        caption: caption(option.key),
                                        value: _checked(option),
                                        onChanged: (value) => settings.set(
                                          managedChange(
                                            catalogue.options,
                                            option,
                                            value,
                                          ),
                                        ),
                                      )
                                    : SettingsInfo(
                                        title: s.text(
                                          option.labelKey,
                                          option.label,
                                        ),
                                        value: s.text(
                                          'managed_ios_unavailable',
                                          'Android only',
                                        ),
                                      ),
                            for (final choice in catalogue.choices)
                              if (choice.category == category)
                                SettingsChoice<int>(
                                  title: s.text(choice.labelKey, choice.label),
                                  caption: caption(choice.key),
                                  value: _choice(choice),
                                  options: [
                                    for (final value in choice.values)
                                      (
                                        value.value,
                                        value.labelKey.isEmpty
                                            ? value.label
                                            : s.text(
                                                value.labelKey,
                                                value.label,
                                              ),
                                      ),
                                  ],
                                  onChanged: (value) => settings.set({
                                    choice.key: value,
                                    ?choice.legacyKey: null,
                                  }),
                                ),
                          ],
                        ),
                    SettingsSection(
                      footer: s.text(
                        'managed_reset_note',
                        'Reset restores defaults for this scope. Games and saves are preserved.',
                      ),
                      children: [
                        ListTile(
                          title: Text(
                            s.text('reset', 'Reset'),
                            style: const TextStyle(color: Colors.redAccent),
                          ),
                          onTap: settings.reset,
                        ),
                      ],
                    ),
                  ],
                );
              },
            ),
    );
  }
}

class PatchesPage extends StatefulWidget {
  const PatchesPage({super.key});

  @override
  State<PatchesPage> createState() => _PatchesPageState();
}

class _PatchesPageState extends State<PatchesPage> {
  late final Future<PatchCatalogue> _catalogue = PatchCatalogue.load(
    rootBundle,
  );

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final platform = AppServices.of(context).platform;
    return Lsx4Page(
      title: s.text('patches_title', 'Game patches'),
      child: FutureBuilder<PatchCatalogue>(
        future: _catalogue,
        builder: (context, snapshot) {
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          final games = snapshot.data!.on(platform);
          return ListView(
            children: [
              SettingsSection(
                footer: s.text(
                  'patches_description',
                  'Choose patches for each game. Changes apply on the next launch; conflicting patches switch off automatically.',
                ),
                children: [
                  if (games.isEmpty)
                    ListTile(
                      title: Text(
                        s.text(
                          'patch_no_games',
                          'No games with application-provided patches are available.',
                        ),
                      ),
                    ),
                  for (final game in games)
                    SettingsLink(
                      icon: Icons.build_outlined,
                      title: game.name,
                      onTap: () => _push(context, PatchGamePage(game: game)),
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

class PatchGamePage extends StatefulWidget {
  const PatchGamePage({super.key, required this.game});

  final PatchGame game;

  static const categories = [
    'Rendering',
    'Resolution',
    'Frame rate',
    'Physics',
    'Other',
  ];

  @override
  State<PatchGamePage> createState() => _PatchGamePageState();
}

class _PatchGamePageState extends State<PatchGamePage> {
  PatchState? _state;
  String _search = '';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_state == null) _reload();
  }

  Future<void> _reload() async {
    final state = await AppServices.of(context).host.patchState(widget.game.id);
    if (mounted) setState(() => _state = state);
  }

  Future<void> _change({
    bool? enabled,
    String? source,
    Map<String, bool>? checked,
    bool reset = false,
  }) async {
    await AppServices.of(context).host.setPatchState(
      widget.game.id,
      enabled: enabled,
      source: source,
      checked: checked,
      reset: reset,
    );
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    final state = _state;
    final game = widget.game;
    return Lsx4Page(
      title: game.name,
      child: state == null
          ? const Center(child: CircularProgressIndicator())
          : Builder(
              builder: (context) {
                final patches = game.list(state.source, services.platform);
                final community = game.list('community', services.platform);
                bool checked(GamePatch patch) =>
                    state.checked[patch.id] ?? patch.defaultEnabled;
                final query = _search.trim().toLowerCase();
                return ListView(
                  children: [
                    SettingsSection(
                      footer: s.text(
                        'patches_version_note',
                        'The emulator checks the game version before applying a patch. The number in a patch name is a target, not a measured FPS result.',
                      ),
                      children: [
                        if (state.canDisable)
                          SettingsSwitch(
                            title: s.text(
                              'patches_enable',
                              'Enable game patches',
                            ),
                            value: state.enabled,
                            onChanged: (value) => _change(enabled: value),
                          ),
                        if (community.isNotEmpty)
                          SettingsChoice<String>(
                            title: s.text('patches_catalogue', 'Catalogue'),
                            value: state.source,
                            options: [
                              (
                                'android',
                                s.text('patches_builtin', 'Built-in'),
                              ),
                              (
                                'community',
                                s.text('patches_community', 'Community'),
                              ),
                            ],
                            onChanged: (value) => _change(source: value),
                          ),
                      ],
                    ),
                    Padding(
                      padding: const EdgeInsets.only(bottom: 16),
                      child: TextField(
                        decoration: InputDecoration(
                          prefixIcon: const Icon(Icons.search),
                          hintText: s.text('members_search', 'Search'),
                        ),
                        onChanged: (value) => setState(() => _search = value),
                      ),
                    ),
                    for (final category in PatchGamePage.categories)
                      if (patches.where(
                            (p) =>
                                p.category == category &&
                                (query.isEmpty ||
                                    '${p.label} ${p.note}'
                                        .toLowerCase()
                                        .contains(query)),
                          )
                          case final list when list.isNotEmpty)
                        SettingsSection(
                          title: s.text('patches_category_$category', category),
                          children: [
                            for (final patch in list)
                              SettingsSwitch(
                                title: patch.titleKey == null
                                    ? patch.label
                                    : s.text(patch.titleKey!, patch.label),
                                subtitle: [
                                  if (patch.version.isNotEmpty ||
                                      patch.author.isNotEmpty)
                                    'v${patch.version} · ${patch.author}',
                                  if (patch.note.isNotEmpty) patch.note,
                                ].join('\n'),
                                value: checked(patch),
                                onChanged: state.enabled
                                    ? (value) => _change(
                                        checked: patchChange(
                                          patches,
                                          patch,
                                          value,
                                        ),
                                      )
                                    : null,
                              ),
                          ],
                        ),
                    SettingsSection(
                      children: [
                        ListTile(
                          title: Text(
                            s.text('patches_reset', 'Restore defaults'),
                          ),
                          onTap: () => _change(reset: true),
                        ),
                        SettingsLink(
                          icon: Icons.open_in_new,
                          title: s.text(
                            'patches_source',
                            'Patch source and authors',
                          ),
                          onTap: () => services.host
                              .openUrl(
                                'https://github.com/shadps4-emu/ps4_cheats/tree/main/PATCHES',
                              )
                              .catchError((Object _) {}),
                        ),
                      ],
                    ),
                  ],
                );
              },
            ),
    );
  }
}
