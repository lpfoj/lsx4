part of 'api.dart';

enum ReportResult {
  playable('playable'),
  lowFps('low-fps'),
  notPlayable('not-playable'),
  inGame('in-game');

  const ReportResult(this.wire);

  final String wire;

  static List<ReportResult> offeredOn(PlatformVariant platform) =>
      platform == PlatformVariant.ios ? const [playable, notPlayable] : values;
}

class ReportDraft {
  const ReportDraft({
    required this.gameTitle,
    required this.titleId,
    required this.platform,
    required this.device,
    required this.osVersion,
    required this.appVersion,
    required this.result,
    required this.notes,
    this.fps = '',
    this.consent = false,
    this.executionMode = '',
    this.hardware,
    this.source = 'manual',
  });

  static final _fpsPattern = RegExp(r'^\d{1,3}(?:\.\d)?$');
  static const maxBytes = 8192;

  final String gameTitle;
  final String titleId;

  final String platform;
  final String device;
  final String osVersion;
  final String appVersion;
  final ReportResult? result;
  final String notes;
  final String fps;
  final bool consent;
  final String executionMode;
  final Map<String, Object?>? hardware;
  final String source;

  Map<String, Object?> payload(PlatformVariant app) {
    final comment = notes.trim();
    final chosen = result;
    if (!consent ||
        chosen == null ||
        comment.length < 10 ||
        comment.length > 1200 ||
        !const {'PS4', 'PS5'}.contains(platform)) {
      throw const CommunityFailure(
        0,
        'report_error_invalid',
        'Choose a result, write 10–1200 characters and agree to publication.',
      );
    }
    final rate = fps.trim().replaceAll(',', '.');
    double? number;
    if (rate.isNotEmpty) {
      number = _fpsPattern.hasMatch(rate) ? double.tryParse(rate) : null;
      if (number == null || number < 0 || number > 240) {
        throw const CommunityFailure(
          0,
          'report_error_fps',
          'FPS must be 0–240, with at most one decimal place.',
        );
      }
    }
    final body = app == PlatformVariant.ios
        ? <String, Object?>{
            'gameTitle': gameTitle,
            'titleId': titleId,
            'platform': platform,
            'device': device,
            'operatingSystem': 'iOS',
            'osVersion': osVersion,
            'androidVersion': '',
            'appVersion': appVersion,
            'executionMode': executionMode,
            'result': chosen.wire,
            'notes': comment,
            'publicConsent': true,
            'hardware': ?hardware,
            'reportSource': source,
            'fps': ?number,
          }
        : <String, Object?>{
            'gameTitle': gameTitle,
            'titleId': titleId,
            'platform': platform,
            'device': device,
            'androidVersion': osVersion,
            'appVersion': appVersion,
            'result': chosen.wire,
            'notes': comment,
            'publicConsent': true,
            'fps': ?number,
          };
    if (utf8.encode(jsonEncode(body)).length > maxBytes) {
      throw const CommunityFailure(
        0,
        'report_error_invalid',
        'Choose a result, write 10–1200 characters and agree to publication.',
      );
    }
    return body;
  }
}

class ReportReceipt {
  const ReportReceipt(this.id, this.token);

  static final _id = RegExp(r'^\d{13}-[a-f0-9-]{36}$');
  static final _token = RegExp(r'^[a-f0-9]{64}$');

  static ReportReceipt parse(Object? body) {
    if (body
        case {
          'report': {'id': final String id},
          'deleteToken': final String token,
        }
        when _id.hasMatch(id) && _token.hasMatch(token)) {
      return ReportReceipt(id, token);
    }
    throw const CommunityFailure(
      0,
      'report_error_receipt',
      'The report could not be confirmed. Check the shared list before retrying.',
    );
  }

  final String id;
  final String token;
}

class ReceiptBook {
  const ReceiptBook(this.host);

  static const receiptsKey = 'community.receipts';
  static const gamesKey = 'community.reportGames';

  final HostApi host;

  Future<Map<String, String>> _map(String key) async =>
      ((await host.preferences([key]))[key] as Map<Object?, Object?>? ??
              const {})
          .map((k, v) => MapEntry('$k', '$v'));

  Future<Map<String, String>> receipts() => _map(receiptsKey);

  Future<String?> reportFor(String titleId) async =>
      (await _map(gamesKey))[titleId];

  Future<void> remember(ReportReceipt receipt, String titleId) async {
    await host.setPreference(receiptsKey, {
      ...await receipts(),
      receipt.id: receipt.token,
    });
    await host.setPreference(gamesKey, {
      ...await _map(gamesKey),
      titleId: receipt.id,
    });
  }

  Future<void> forget(String titleId) async =>
      host.setPreference(gamesKey, {...await _map(gamesKey)}..remove(titleId));
}

extension ReportPublishing on CommunityApi {
  Future<CommunityReport> report(String id) async => CommunityReport.fromJson(
    (await _request('api/community-reports/$id', maximum: 32768)
            as Map<String, Object?>)['report']
        as Map<String, Object?>,
  );

  Future<CommunityReport> publish(ReportDraft draft, ReceiptBook book) async {
    final payload = draft.payload(platform);
    final session = await host.secureSession();
    final userId = session?['id'], userToken = session?['token'];
    final receipts = await book.receipts();
    bool owns(CommunityReport report) => report.author != null
        ? report.author!.id == userId
        : receipts.containsKey(report.id);

    CommunityReport? existing;
    if (userId case final user?) {
      for (final report in await reports(user: user)) {
        if (report.titleId == draft.titleId) existing = report;
      }
    }
    if (existing == null) {
      if (await book.reportFor(draft.titleId) case final remembered?) {
        try {
          final current = await report(remembered);
          if (owns(current)) existing = current;
        } on CommunityFailure catch (failure) {
          if (failure.status != 404) rethrow;
          await book.forget(draft.titleId);
        }
      }
    }

    Object? answer;
    if (existing != null) {
      final editing = existing;
      try {
        final token = editing.author != null ? userToken : receipts[editing.id];
        if (!owns(editing) || token == null) {
          throw const CommunityFailure(
            403,
            'report_error_owner',
            'Only the report owner can edit it.',
          );
        }
        answer = await _request(
          'api/community-reports/${editing.id}',
          method: 'PUT',
          maximum: 32768,
          body: {
            ...payload,
            'video': editing.video ?? '',
            'deleteToken': token,
          },
        );
      } on CommunityFailure catch (failure) {
        if (failure.status != 404) rethrow;
        await book.forget(draft.titleId);
      }
    }
    answer ??= await _request(
      'api/community-reports',
      method: 'POST',
      maximum: 32768,
      body: payload,
      signedInIfPossible: true,
    );
    final receipt = ReportReceipt.parse(answer);
    final published = CommunityReport.fromJson(
      (answer as Map<String, Object?>)['report'] as Map<String, Object?>,
    );
    if (published.author == null) await book.remember(receipt, draft.titleId);
    return published;
  }
}
