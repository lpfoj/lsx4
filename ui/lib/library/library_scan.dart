import 'dart:io';

import '../host/host_api.dart';
import 'param_files.dart';

class LibraryRoot {
  const LibraryRoot(this.path, {this.folderMustMatchTitleId = false});

  factory LibraryRoot.fromMap(Map<Object?, Object?> map) => LibraryRoot(
    map['path'] as String,
    folderMustMatchTitleId: map['folderMustMatchTitleId'] as bool? ?? false,
  );

  final String path;

  final bool folderMustMatchTitleId;
}

class ScannedGame {
  const ScannedGame({
    required this.titleId,
    required this.title,
    required this.platform,
    required this.directory,
    required this.launchable,
    required this.rootPriority,
    required this.modified,
    this.icon,
  });

  final String titleId;
  final String title;
  final ConsolePlatform platform;
  final String directory;

  final bool launchable;

  final int rootPriority;
  final DateTime modified;
  final String? icon;
}

abstract final class LibraryScan {
  static List<ScannedGame> scan(List<LibraryRoot> roots) {
    final merged = <ScannedGame>[];
    for (var priority = 0; priority < roots.length; priority++) {
      final root = Directory(roots[priority].path);
      if (!root.existsSync()) continue;
      for (final entity in root.listSync(followLinks: false)) {
        if (entity is! Directory) continue;
        final game = read(
          entity,
          priority,
          folderMustMatchTitleId: roots[priority].folderMustMatchTitleId,
        );
        if (game == null) continue;
        final index = merged.indexWhere(
          (other) => other.titleId == game.titleId,
        );
        if (index < 0) {
          merged.add(game);
        } else if (prefer(game, merged[index])) {
          merged[index] = game;
        }
      }
    }
    return merged;
  }

  static ScannedGame? read(
    Directory directory,
    int rootPriority, {
    bool folderMustMatchTitleId = false,
  }) {
    final sceSys = '${directory.path}/sce_sys';
    final eboot = _ebootIn(directory);
    final sfo = _regular('$sceSys/param.sfo');
    final json = _regular('$sceSys/param.json');
    if (eboot == null && sfo == null && json == null) return null;
    final ps5 = json == null || json.lengthSync() > ParamFiles.maxBytes
        ? null
        : ParamFiles.ps5(json.readAsBytesSync());
    final fields =
        ps5 != null || sfo == null || sfo.lengthSync() > ParamFiles.maxBytes
        ? null
        : ParamFiles.sfo(sfo.readAsBytesSync());
    var titleId =
        ps5?.titleId ?? ParamFiles.cleanTitleId(fields?['TITLE_ID'] as String?);
    final folder = directory.uri.pathSegments
        .where((segment) => segment.isNotEmpty)
        .last;
    if (folderMustMatchTitleId && titleId != folder) return null;
    if (!ParamFiles.validTitleId(titleId) && ParamFiles.validTitleId(folder)) {
      titleId = folder;
    }
    if (!ParamFiles.validTitleId(titleId)) return null;
    final title = ps5?.title ?? (fields?['TITLE'] as String? ?? '');
    final icon = _regular('$sceSys/icon0.png');
    return ScannedGame(
      titleId: titleId!,
      title: title.isEmpty ? titleId : title,
      platform: ps5 != null ? ConsolePlatform.ps5 : ConsolePlatform.ps4,
      directory: directory.path,
      launchable: eboot != null,
      rootPriority: rootPriority,
      modified: directory.statSync().modified,
      icon: icon?.path,
    );
  }

  static bool prefer(ScannedGame candidate, ScannedGame existing) {
    if (candidate.launchable != existing.launchable) {
      return candidate.launchable;
    }
    if (candidate.rootPriority != existing.rootPriority) {
      return candidate.rootPriority < existing.rootPriority;
    }
    if ((candidate.icon != null) != (existing.icon != null)) {
      return candidate.icon != null;
    }
    return candidate.modified.isAfter(existing.modified);
  }

  static File? _ebootIn(Directory directory) {
    final exact = _regular('${directory.path}/eboot.bin');
    if (exact != null && exact.lengthSync() >= 4) return exact;
    for (final entity in directory.listSync(followLinks: false)) {
      if (entity is File &&
          entity.uri.pathSegments.last.toLowerCase() == 'eboot.bin' &&
          entity.lengthSync() >= 4) {
        return entity;
      }
    }
    return null;
  }

  static File? _regular(String path) =>
      FileSystemEntity.typeSync(path, followLinks: false) ==
          FileSystemEntityType.file
      ? File(path)
      : null;
}
