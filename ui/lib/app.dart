import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_services.dart';
import 'community/api.dart';
import 'community/updates.dart';
import 'core/edition.dart';
import 'core/platform_variant.dart';
import 'core/strings.dart';
import 'home/home_model.dart';
import 'home/home_screen.dart';
import 'host/host_api.dart';
import 'theme/theme_scope.dart';

class Lsx4App extends StatefulWidget {
  const Lsx4App({
    super.key,
    required this.host,
    this.platform,
    this.edition = Edition.current,
    this.strings,
    this.community,
  });

  final HostApi host;

  final PlatformVariant? platform;
  final Edition edition;

  final Map<String, Map<String, String>>? strings;

  final CommunityApi? community;

  @override
  State<Lsx4App> createState() => _Lsx4AppState();
}

class _Lsx4AppState extends State<Lsx4App> {
  late final HomeModel _model = HomeModel(
    host: widget.host,
    platform: widget.platform ?? PlatformVariant.current,
    edition: widget.edition,
  );
  late final CommunityApi _community =
      widget.community ??
      CommunityApi(host: widget.host, platform: _model.platform);
  Map<String, Map<String, String>>? _table;
  ui.Image? _hostGlyph;

  @override
  void initState() {
    super.initState();
    _model.addListener(_changed);
    _start();
  }

  Future<void> _start() async {
    final table = widget.strings ?? await Strings.loadTable(rootBundle);
    if (!mounted) return;
    setState(() => _table = table);
    await _model.start();
    if (!mounted) return;
    try {
      final glyph = await widget.host.platformGlyph();
      if (!mounted || glyph == null) return;
      final codec = await ui.instantiateImageCodec(glyph);
      try {
        final frame = await codec.getNextFrame();
        if (mounted) {
          setState(() => _hostGlyph = _model.hostGlyph = frame.image);
        } else {
          frame.image.dispose();
        }
      } finally {
        codec.dispose();
      }
    } on Exception {
      return;
    }
  }

  void _changed() => setState(() {});

  @override
  void dispose() {
    _model
      ..removeListener(_changed)
      ..dispose();
    _hostGlyph?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final table = _table;
    final theme = _model.theme;
    final strings = Strings(
      table ?? const {},
      Strings.resolve(_model.language),
    );
    return StringsScope(
      strings: strings,
      child: ThemeScope(
        theme: theme,
        child: AppServices(
          host: widget.host,
          platform: _model.platform,
          edition: _model.edition,
          community: _community,
          info: _model.info,
          child: MaterialApp(
            title: 'LSX4',
            debugShowCheckedModeBanner: false,
            theme: ThemeData(
              brightness: theme.isLight ? Brightness.light : Brightness.dark,
              colorScheme: ColorScheme.fromSeed(
                seedColor: theme.accent,
                brightness: theme.isLight ? Brightness.light : Brightness.dark,
              ),
              textTheme: Typography.material2021().white.apply(
                bodyColor: theme.foreground,
                displayColor: theme.foreground,
              ),
            ),
            home: table == null
                ? ColoredBox(color: theme.gradient[1])
                : UpdatePrompt(
                    child: HomeScreen(model: _model, hostGlyph: _hostGlyph),
                  ),
          ),
        ),
      ),
    );
  }
}
