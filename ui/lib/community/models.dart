library;

class Member {
  const Member({
    required this.id,
    required this.username,
    this.joinedAt = '',
    this.appSince = '',
    this.avatar,
    this.supporter = false,
    this.reportCount = 0,
    this.clientPlatforms = const [],
  });

  factory Member.fromJson(Map<String, Object?> json) => Member(
    id: json['id'] as String,
    username: json['username'] as String,
    joinedAt: json['joinedAt'] as String? ?? '',
    appSince: json['appSince'] as String? ?? '',
    avatar: json['avatar'] as String?,
    supporter: json['supporter'] as bool? ?? false,
    reportCount: (json['reportCount'] as num?)?.toInt() ?? 0,
    clientPlatforms: [
      ...?(json['clientPlatforms'] as List<Object?>?)?.cast<String>(),
      if (json['clientPlatforms'] == null && json['clientPlatform'] is String)
        json['clientPlatform'] as String,
    ],
  );

  final String id;
  final String username;
  final String joinedAt;
  final String appSince;
  final String? avatar;
  final bool supporter;
  final int reportCount;
  final List<String> clientPlatforms;

  List<String> get registrationSources {
    final seen = <String>{};
    return [
      for (final value in clientPlatforms)
        if (platformName(value) case final name? when seen.add(name)) name,
    ];
  }

  static String? platformName(String value) => switch (value.toLowerCase()) {
    'ios' || 'iphone' || 'ipad' => 'iOS',
    'android' => 'Android',
    'mac' || 'macos' => 'macOS',
    _ => null,
  };

  static final avatarPattern = RegExp(
    r'^/community-avatars/[a-f0-9]{32}\.jpg$',
  );
}

class ReportMedia {
  const ReportMedia({
    required this.url,
    required this.kind,
    required this.mime,
    required this.size,
  });

  factory ReportMedia.fromJson(Map<String, Object?> json) => ReportMedia(
    url: json['url'] as String,
    kind: json['kind'] as String? ?? '',
    mime: json['mime'] as String? ?? '',
    size: (json['size'] as num?)?.toInt() ?? 0,
  );

  final String url;
  final String kind;
  final String mime;
  final int size;
}

class CommunityReport {
  const CommunityReport({
    required this.id,
    required this.gameTitle,
    required this.titleId,
    required this.platform,
    required this.device,
    required this.appVersion,
    required this.result,
    this.notes = '',
    this.createdAt = '',
    this.operatingSystem,
    this.fps,
    this.media = const [],
    this.author,
    this.video,
  });

  factory CommunityReport.fromJson(Map<String, Object?> json) =>
      CommunityReport(
        id: json['id'] as String,
        gameTitle: json['gameTitle'] as String? ?? '',
        titleId: json['titleId'] as String? ?? '',
        platform: json['platform'] as String? ?? '',
        device: json['device'] as String? ?? '',
        appVersion: json['appVersion'] as String? ?? '',
        result: json['result'] as String? ?? '',
        notes: json['notes'] as String? ?? '',
        createdAt: json['createdAt'] as String? ?? '',
        operatingSystem: json['operatingSystem'] as String?,
        fps: (json['fps'] as num?)?.toDouble(),
        media: [
          for (final item in (json['media'] as List<Object?>?) ?? const [])
            ReportMedia.fromJson(item as Map<String, Object?>),
        ],
        author: json['author'] == null
            ? null
            : Member.fromJson(json['author'] as Map<String, Object?>),
        video: json['video'] as String?,
      );

  final String id;
  final String gameTitle;
  final String titleId;

  final String platform;
  final String device;
  final String appVersion;

  final String result;
  final String notes;
  final String createdAt;

  final String? operatingSystem;
  final double? fps;
  final List<ReportMedia> media;
  final Member? author;

  final String? video;

  bool get playable => result == 'playable';
}

class SupportersFeed {
  const SupportersFeed({required this.supporters, this.links = const {}});

  factory SupportersFeed.fromJson(Map<String, Object?> json) {
    final raw = (json['supporterLinks'] as Map<String, Object?>?) ?? const {};
    return SupportersFeed(
      supporters: [
        ...((json['supporters'] as List<Object?>?) ?? const []).cast<String>(),
      ],
      links: {
        for (final entry in raw.entries)
          if (entry.value case final String value) entry.key: ?safeLink(value),
      },
    );
  }

  final List<String> supporters;
  final Map<String, Uri> links;
}

class Credit {
  const Credit({
    required this.id,
    required this.name,
    this.url,
    this.descriptions = const {},
  });

  factory Credit.fromJson(Map<String, Object?> json) => Credit(
    id: json['id'] as String,
    name: json['name'] as String,
    url: json['url'] is String ? safeLink(json['url'] as String) : null,
    descriptions: ((json['descriptions'] as Map<String, Object?>?) ?? const {})
        .map((key, value) => MapEntry(key, value as String)),
  );

  final String id;
  final String name;
  final Uri? url;
  final Map<String, String> descriptions;

  String description(String language) =>
      descriptions[language] ?? descriptions['en'] ?? '';
}

Uri? safeLink(String raw) {
  if (raw.length > 2048) return null;
  final uri = Uri.tryParse(raw);
  if (uri == null ||
      uri.scheme != 'https' ||
      uri.host.isEmpty ||
      uri.userInfo.isNotEmpty) {
    return null;
  }
  return uri;
}

abstract final class AppVersion {
  static List<int>? _parts(String value) {
    var text = value.trim();
    if (text.startsWith('v') || text.startsWith('V')) text = text.substring(1);
    if (!RegExp(r'^[0-9]+(?:\.[0-9]+)*$').hasMatch(text)) return null;
    return [for (final part in text.split('.')) int.parse(part)];
  }

  static bool isOlder(String version, String current) {
    final left = _parts(version), right = _parts(current);
    if (left == null || right == null) return false;
    for (
      var i = 0;
      i < (left.length > right.length ? left.length : right.length);
      i++
    ) {
      final a = i < left.length ? left[i] : 0,
          b = i < right.length ? right[i] : 0;
      if (a != b) return a < b;
    }
    return false;
  }
}
