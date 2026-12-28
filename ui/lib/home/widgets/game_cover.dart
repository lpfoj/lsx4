import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../host/host_api.dart';

class GameCover extends StatefulWidget {
  const GameCover({
    super.key,
    required this.host,
    required this.game,
    this.hero = false,
    this.fit = BoxFit.cover,
  });

  final HostApi host;
  final GameEntry game;
  final bool hero;
  final BoxFit fit;

  static final Map<String, Future<Uint8List?>> _cache = {};

  static void evict(String gameId) =>
      _cache.removeWhere((key, _) => key.startsWith('$gameId:'));

  @override
  State<GameCover> createState() => _GameCoverState();
}

class _GameCoverState extends State<GameCover> {
  late Future<Uint8List?> _bytes;

  @override
  void initState() {
    super.initState();
    _bytes = _load();
  }

  @override
  void didUpdateWidget(GameCover oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.game.id != widget.game.id || oldWidget.hero != widget.hero) {
      _bytes = _load();
    }
  }

  Future<Uint8List?> _load() => GameCover._cache.putIfAbsent(
    '${widget.game.id}:${widget.hero ? 'hero' : 'icon'}',
    () => widget.host
        .artwork(widget.game.id, hero: widget.hero)
        .catchError((Object _) => null),
  );

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: FutureBuilder<Uint8List?>(
      future: _bytes,
      builder: (context, snapshot) {
        final bytes = snapshot.data;
        if (bytes == null) {
          return ColoredBox(
            color: const Color(0x0affffff),
            child: Center(
              child: Icon(
                Icons.sports_esports,
                size: 30,
                color: Colors.white.withValues(alpha: 0.45),
              ),
            ),
          );
        }
        return Image.memory(
          bytes,
          fit: widget.fit,
          gaplessPlayback: true,
          cacheWidth: widget.hero ? 1024 : 256,
          filterQuality: FilterQuality.medium,
        );
      },
    ),
  );
}

class PlatformBadge extends StatelessWidget {
  const PlatformBadge({super.key, required this.platform});

  final ConsolePlatform platform;

  @override
  Widget build(BuildContext context) {
    final ps5 = platform == ConsolePlatform.ps5;
    return Container(
      height: 17,
      padding: const EdgeInsets.symmetric(horizontal: 6),
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: Color(ps5 ? 0xeb1769aa : 0xeb0b2a66),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: Color(ps5 ? 0xc889c8ff : 0xc86f9fff)),
      ),
      child: Text(
        platform.label,
        style: const TextStyle(
          fontSize: 10,
          fontWeight: FontWeight.w700,
          color: Colors.white,
          height: 1,
        ),
      ),
    );
  }
}
