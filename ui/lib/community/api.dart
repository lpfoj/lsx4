import 'dart:convert';

import 'package:http/http.dart' as http;

import '../core/platform_variant.dart';
import '../host/host_api.dart';
import 'models.dart';

part 'reports.dart';

class CommunityFailure implements Exception {
  const CommunityFailure(this.status, this.messageKey, this.fallback);

  final int status;
  final String messageKey;
  final String fallback;

  @override
  String toString() => 'CommunityFailure($status, $messageKey)';
}

class CommunityApi {
  CommunityApi({
    required this.host,
    required this.platform,
    http.Client? client,
    Uri? root,
  }) : _client = client ?? http.Client(),
       root = root ?? Uri.parse('https://lsx45.app/');

  static const _maxBody = 2000000;
  static final _usernamePattern = RegExp(r'^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$');

  final HostApi host;
  final PlatformVariant platform;
  final Uri root;
  final http.Client _client;

  Uri _url(String path, [Map<String, String>? query]) => root
      .resolve(path)
      .replace(queryParameters: query == null || query.isEmpty ? null : query);

  Future<Object?> _request(
    String path, {
    String method = 'GET',
    Map<String, String>? query,
    Object? body,
    bool authenticated = false,
    bool signedInIfPossible = false,
    int maximum = _maxBody,
  }) async {
    final request = http.Request(method, _url(path, query))
      ..headers['Origin'] = 'https://lsx45.app'
      ..headers['Cache-Control'] = 'no-cache'
      ..followRedirects = false;
    if (authenticated) {
      final token = (await host.secureSession())?['token'];
      if (token == null) {
        throw const CommunityFailure(
          401,
          'account_sign_in_again',
          'Please sign in again.',
        );
      }
      request.headers['Authorization'] = 'Bearer $token';
    } else if (signedInIfPossible) {
      final token = (await host.secureSession())?['token'];
      if (token != null) request.headers['Authorization'] = 'Bearer $token';
    }
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    final response = await http.Response.fromStream(
      await _client.send(request).timeout(const Duration(seconds: 15)),
    );
    if (response.bodyBytes.length > maximum) {
      throw const CommunityFailure(
        0,
        'report_error_size',
        'The server response is too large. Please retry.',
      );
    }
    if (response.statusCode < 200 || response.statusCode > 299) {
      throw _failure(response.statusCode, path);
    }
    return jsonDecode(utf8.decode(response.bodyBytes));
  }

  Future<String?> fetchText(String path, {int maximum = _maxBody}) async {
    final request = http.Request('GET', _url(path))
      ..headers['Cache-Control'] = 'no-cache'
      ..followRedirects = false;
    final response = await http.Response.fromStream(
      await _client.send(request).timeout(const Duration(seconds: 6)),
    );
    if (response.statusCode != 200 || response.bodyBytes.length > maximum) {
      return null;
    }
    return utf8.decode(response.bodyBytes, allowMalformed: true);
  }

  static CommunityFailure _failure(int status, String path) => switch (status) {
    401 => CommunityFailure(
      status,
      'account_credentials_error',
      'Check your login and password, or sign in again.',
    ),
    403 => CommunityFailure(
      status,
      'report_error_owner',
      'Only the publishing device can change these attachments.',
    ),
    409 when path.startsWith('api/account/') => CommunityFailure(
      status,
      'account_taken',
      'This login is already taken.',
    ),
    409 => CommunityFailure(
      status,
      'report_error_duplicate',
      'A report already exists. Check the shared list before retrying.',
    ),
    413 => CommunityFailure(
      status,
      'report_error_limits',
      'Use a screenshot up to 8 MB or a video up to 100 MB.',
    ),
    429 => CommunityFailure(
      status,
      'report_error_rate',
      'Please limit new reports to five per day. Existing reports can still be updated.',
    ),
    503 => CommunityFailure(
      status,
      'report_error_unavailable',
      'Community reports are temporarily unavailable.',
    ),
    _ => CommunityFailure(
      status,
      'report_error_server',
      'The server could not confirm this change. Try again.',
    ),
  };

  Future<List<T>> _pages<T>(
    String path,
    String field,
    Map<String, String> query,
    T Function(Map<String, Object?>) parse,
    String Function(T) id, {
    bool reportFeed = false,
  }) async {
    final items = <T>[];
    final seen = <String>{};
    String? cursor;
    do {
      final page = await _request(
        path,
        query: {...query, 'cursor': ?cursor},
      ) as Map<String, Object?>;
      if (reportFeed && page['enabled'] == false) {
        throw const CommunityFailure(
          503,
          'report_error_unavailable',
          'Community reports are temporarily unavailable.',
        );
      }
      for (final raw in (page[field] as List<Object?>? ?? const [])) {
        final item = parse(raw as Map<String, Object?>);
        if (seen.add(id(item))) items.add(item);
      }
      final next = page['cursor'] as String?;
      if (next != null && next == cursor) {
        throw const CommunityFailure(
          0,
          'report_error_pages',
          'The shared list could not be loaded. Please retry.',
        );
      }
      cursor = next;
    } while (cursor != null);
    return items;
  }

  Future<List<Member>> users() =>
      _pages('api/users', 'users', const {}, Member.fromJson, (m) => m.id);

  Future<List<CommunityReport>> reports({
    String result = '',
    String user = '',
  }) => _pages(
    'api/community-reports',
    'reports',
    {
      'limit': '24',
      if (user.isEmpty)
        'os': platform == PlatformVariant.ios ? 'iOS' : 'Android',
      if (user.isNotEmpty) 'user': user,
      if (result.isNotEmpty) 'result': result,
    },
    CommunityReport.fromJson,
    (r) => r.id,
    reportFeed: true,
  );

  Future<SupportersFeed> supporters() async => SupportersFeed.fromJson(
    await _request('api/supporters') as Map<String, Object?>,
  );

  Future<List<Credit>> credits() async {
    final feed = await _request('api/credits') as Map<String, Object?>;
    return [
      for (final raw in (feed['credits'] as List<Object?>? ?? const []))
        Credit.fromJson(raw as Map<String, Object?>),
    ];
  }

  Future<Member?> me() async {
    if ((await host.secureSession())?['token'] == null) return null;
    try {
      return Member.fromJson(
        (await _request('api/account/me', authenticated: true)
                as Map<String, Object?>)['user']
            as Map<String, Object?>,
      );
    } on CommunityFailure catch (failure) {
      if (failure.status == 401) await host.setSecureSession(null);
      rethrow;
    }
  }

  static bool validCredentials(String username, String password) =>
      _usernamePattern.hasMatch(username) &&
      password.length >= 10 &&
      password.length <= 128;

  Future<Member> signIn(
    String username,
    String password, {
    required bool register,
  }) async {
    if (!validCredentials(username, password)) {
      throw const CommunityFailure(
        0,
        'account_rules',
        'Use a login of 3–32 characters and a password of 10–128 characters.',
      );
    }
    final result = await _request(
      'api/account/${register ? 'register' : 'login'}',
      method: 'POST',
      body: {
        'username': username,
        'password': password,
        if (register) 'clientPlatform': platform.communityName,
      },
    ) as Map<String, Object?>;
    final user = Member.fromJson(result['user'] as Map<String, Object?>);
    await host.setSecureSession({
      'token': result['token'] as String,
      'id': user.id,
    });
    return user;
  }

  Future<Member?> claimReports(Map<String, String> receipts) async {
    Member? user;
    final entries = receipts.entries.toList();
    for (var offset = 0; offset < entries.length; offset += 24) {
      final batch = [
        for (final entry in entries.skip(offset).take(24))
          {'id': entry.key, 'deleteToken': entry.value},
      ];
      final claim = await _request(
        'api/account/claim-reports',
        method: 'POST',
        body: {'reports': batch},
        authenticated: true,
      ) as Map<String, Object?>;
      user = Member.fromJson(claim['user'] as Map<String, Object?>);
    }
    return user;
  }

  Future<void> signOut() async {
    try {
      await _request(
        'api/account/logout',
        method: 'POST',
        body: const {},
        authenticated: true,
      );
    } finally {
      await host.setSecureSession(null);
    }
  }

  Uri? avatarUrl(String? path) =>
      path != null && Member.avatarPattern.hasMatch(path)
      ? root.resolve(path.substring(1))
      : null;

  void close() => _client.close();
}
