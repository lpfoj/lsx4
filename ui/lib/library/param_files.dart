import 'dart:convert';
import 'dart:typed_data';

abstract final class ParamFiles {
  static const maxBytes = 2 * 1024 * 1024;
  static final titleIdPattern = RegExp(r'^[A-Z0-9]{9}$');
  static final ps5TitleIdPattern = RegExp(r'^PPSA[0-9]{5}$');

  static Map<String, Object>? sfo(Uint8List data) {
    if (data.length < 20 ||
        data.length > maxBytes ||
        data[0] != 0 ||
        data[1] != 0x50 ||
        data[2] != 0x53 ||
        data[3] != 0x46) {
      return null;
    }
    final bytes = ByteData.sublistView(data);
    final keyTable = bytes.getUint32(8, Endian.little);
    final valueTable = bytes.getUint32(12, Endian.little);
    final count = bytes.getUint32(16, Endian.little);
    if (count > 4096 ||
        count * 16 > data.length - 20 ||
        keyTable < 20 + count * 16 ||
        keyTable > data.length ||
        valueTable < keyTable ||
        valueTable > data.length) {
      return null;
    }
    final result = <String, Object>{};
    for (var i = 0; i < count; i++) {
      final entry = 20 + i * 16;
      final key = keyTable + bytes.getUint16(entry, Endian.little);
      final format = bytes.getUint16(entry + 2, Endian.little);
      final length = bytes.getUint32(entry + 4, Endian.little);
      final value = valueTable + bytes.getUint32(entry + 12, Endian.little);
      if (key < keyTable ||
          key >= valueTable ||
          value < valueTable ||
          value > data.length ||
          length > data.length - value) {
        return null;
      }
      var end = key;
      while (end < valueTable && data[end] != 0) {
        end++;
      }
      if (end >= valueTable || end - key > 128) return null;
      final name = utf8.decode(data.sublist(key, end), allowMalformed: true);
      if (format == 0x0404 && length >= 4) {
        result[name] = bytes.getUint32(value, Endian.little);
      } else {
        var stop = value;
        while (stop < value + length && data[stop] != 0) {
          stop++;
        }
        result[name] = utf8
            .decode(data.sublist(value, stop), allowMalformed: true)
            .trim();
      }
    }
    return result;
  }

  static ({String titleId, String title})? ps5(Uint8List data) {
    if (data.length > maxBytes) return null;
    final Object? decoded;
    try {
      decoded = jsonDecode(utf8.decode(data, allowMalformed: true));
    } on FormatException {
      return null;
    }
    if (decoded is! Map<String, Object?>) return null;
    final titleId = cleanTitleId(decoded['titleId'] as String?);
    if (titleId == null || !ps5TitleIdPattern.hasMatch(titleId)) return null;
    var title = '';
    if (decoded['localizedParameters']
        case final Map<String, Object?> localized) {
      var selected = localized[localized['defaultLanguage']];
      if (selected is! Map) {
        selected = localized.values.firstWhere(
          (value) => value is Map,
          orElse: () => null,
        );
      }
      if (selected case final Map<String, Object?> chosen) {
        title = (chosen['titleName'] as String? ?? '').trim();
      }
    }
    return (titleId: titleId, title: title);
  }

  static String? cleanTitleId(String? value) {
    if (value == null) return null;
    final nul = value.indexOf('\u0000');
    final clean = (nul >= 0 ? value.substring(0, nul) : value)
        .trim()
        .toUpperCase();
    return clean.isEmpty ? null : clean;
  }

  static bool validTitleId(String? value) =>
      value != null && titleIdPattern.hasMatch(value);
}
