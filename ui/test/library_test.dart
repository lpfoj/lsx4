import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/library/library_scan.dart';
import 'package:lsx4_ui/library/param_files.dart';

Uint8List sfo(Map<String, Object> entries) {
  final keys = BytesBuilder(), values = BytesBuilder(), index = BytesBuilder();
  for (final MapEntry(:key, :value) in entries.entries) {
    final keyOffset = keys.length, valueOffset = values.length;
    keys.add([...utf8.encode(key), 0]);
    final Uint8List data;
    final int format;
    if (value is int) {
      data = Uint8List(4)
        ..buffer.asByteData().setUint32(0, value, Endian.little);
      format = 0x0404;
    } else {
      data = Uint8List.fromList([...utf8.encode(value as String), 0, 0, 0]);
      format = 0x0204;
    }
    values.add(data);
    final row = ByteData(16)
      ..setUint16(0, keyOffset, Endian.little)
      ..setUint16(2, format, Endian.little)
      ..setUint32(4, data.length, Endian.little)
      ..setUint32(8, data.length, Endian.little)
      ..setUint32(12, valueOffset, Endian.little);
    index.add(row.buffer.asUint8List());
  }
  while (keys.length % 4 != 0) {
    keys.addByte(0);
  }
  final keyTable = 20 + index.length, valueTable = keyTable + keys.length;
  final header = ByteData(20)
    ..setUint32(0, 0x46535000, Endian.little)
    ..setUint32(4, 0x101, Endian.little)
    ..setUint32(8, keyTable, Endian.little)
    ..setUint32(12, valueTable, Endian.little)
    ..setUint32(16, entries.length, Endian.little);
  return (BytesBuilder()
        ..add(header.buffer.asUint8List())
        ..add(index.takeBytes())
        ..add(keys.takeBytes())
        ..add(values.takeBytes()))
      .takeBytes();
}

void main() {
  late Directory temp;

  setUp(() => temp = Directory.systemTemp.createTempSync('lsx4-library-'));
  tearDown(() => temp.deleteSync(recursive: true));

  Directory game(
    String root,
    String folder, {
    Map<String, Object>? param,
    Object? json,
    bool eboot = true,
    bool icon = false,
  }) {
    final directory = Directory('${temp.path}/$root/$folder')
      ..createSync(recursive: true);
    Directory('${directory.path}/sce_sys').createSync();
    if (param != null) {
      File('${directory.path}/sce_sys/param.sfo').writeAsBytesSync(sfo(param));
    }
    if (json != null) {
      File('${directory.path}/sce_sys/param.json')
          .writeAsStringSync(jsonEncode(json));
    }
    if (eboot) {
      File('${directory.path}/eboot.bin')
          .writeAsBytesSync([0x7f, 0x45, 0x4c, 0x46]);
    }
    if (icon) {
      File('${directory.path}/sce_sys/icon0.png').writeAsBytesSync([1, 2, 3]);
    }
    return directory;
  }

  test('param.sfo text and integer entries; damaged tables are rejected', () {
    final data = sfo({
      'TITLE_ID': 'CUSA03173',
      'TITLE': ' Bloodborne ',
      'APP_VER': '01.09',
      'PARENTAL_LEVEL': 5,
    });
    expect(ParamFiles.sfo(data), {
      'TITLE_ID': 'CUSA03173',
      'TITLE': 'Bloodborne',
      'APP_VER': '01.09',
      'PARENTAL_LEVEL': 5,
    });
    final broken = Uint8List.fromList(data)
      ..buffer.asByteData().setUint32(16, 900, Endian.little);
    expect(ParamFiles.sfo(broken), isNull);
    expect(ParamFiles.sfo(Uint8List.fromList([1, 2, 3])), isNull);
  });

  test('param.json selects PS5 only for PPSA title ids and reads the default language', () {
    final ps5 = utf8.encode(
      jsonEncode({
        'titleId': 'ppsa28997',
        'localizedParameters': {
          'defaultLanguage': 'en-US',
          'en-US': {'titleName': 'God of War Sons of Sparta'},
        },
      }),
    );
    expect(ParamFiles.ps5(Uint8List.fromList(ps5)), (
      titleId: 'PPSA28997',
      title: 'God of War Sons of Sparta',
    ));
    final ps4Extra = utf8.encode(
      jsonEncode({'titleId': 'CUSA00001', 'gameIntent': {}}),
    );
    expect(ParamFiles.ps5(Uint8List.fromList(ps4Extra)), isNull);
  });

  test('scan merges roots: launchable copies win, then the earlier root', () {
    game(
      'shared',
      'Bloodborne',
      param: {'TITLE_ID': 'CUSA03173', 'TITLE': 'Bloodborne'},
      eboot: false,
    );
    game(
      'app',
      'CUSA03173',
      param: {'TITLE_ID': 'CUSA03173', 'TITLE': 'Bloodborne'},
      icon: true,
    );
    game(
      'shared',
      'Islets',
      param: {'TITLE_ID': 'CUSA52139', 'TITLE': 'Islets'},
    );
    game(
      'app',
      'CUSA52139',
      param: {'TITLE_ID': 'CUSA52139', 'TITLE': 'Islets (copy)'},
    );
    game(
      'shared',
      'sparta',
      json: {
        'titleId': 'PPSA28997',
        'localizedParameters': {
          'defaultLanguage': 'en',
          'en': {'titleName': 'Sons of Sparta'},
        },
      },
    );
    Directory('${temp.path}/shared/notes').createSync();

    final games = LibraryScan.scan([
      LibraryRoot('${temp.path}/shared'),
      LibraryRoot('${temp.path}/app'),
    ]);
    final byId = {for (final game in games) game.titleId: game};
    expect(byId.keys.toSet(), {'CUSA03173', 'CUSA52139', 'PPSA28997'});
    expect(byId['CUSA03173']!.directory, endsWith('CUSA03173'));
    expect(byId['CUSA03173']!.icon, isNotNull);
    expect(byId['CUSA52139']!.title, 'Islets');
    expect(byId['PPSA28997']!.platform, ConsolePlatform.ps5);
  });

  test('iOS roots accept only folders named after their title id; a folder name rescues a broken SFO', () {
    game('Games', 'Bloodborne', param: {'TITLE_ID': 'CUSA03173'});
    game(
      'Games',
      'CUSA52139',
      param: {'TITLE_ID': 'CUSA52139', 'TITLE': 'Islets'},
    );
    expect(
      [
        for (final g in LibraryScan.scan([
          LibraryRoot('${temp.path}/Games', folderMustMatchTitleId: true),
        ]))
          g.titleId,
      ],
      ['CUSA52139'],
    );

    final broken = game('android', 'CUSA00556', eboot: true);
    File('${broken.path}/sce_sys/param.sfo')
        .writeAsBytesSync([0, 0x50, 0x53, 0x46, 9, 9]);
    final games = LibraryScan.scan([LibraryRoot('${temp.path}/android')]);
    expect(games.single.titleId, 'CUSA00556');
    expect(games.single.title, 'CUSA00556');
  });
}
