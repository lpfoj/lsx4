import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/platform_variant.dart';
import '../core/strings.dart';
import '../home/backdrop/glyphs.dart';
import '../pages/lsx4_page.dart';
import '../theme/theme_scope.dart';
import 'api.dart';
import 'models.dart';

String _failureText(Strings s, Object error) => error is CommunityFailure
    ? s.text(error.messageKey, error.fallback)
    : s.text(
        'thanks_refresh_failed',
        'Could not update the list. Please try again.',
      );

class UsersPage extends StatefulWidget {
  const UsersPage({super.key});

  @override
  State<UsersPage> createState() => _UsersPageState();
}

class _UsersPageState extends State<UsersPage> {
  late Future<List<Member>> _users;
  String _query = '';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _users = AppServices.of(context).community.users();
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    return Lsx4Page(
      title: s.text('members_title', 'All users'),
      actions: [
        IconButton(
          icon: const Icon(Icons.favorite_outline),
          color: theme.foreground,
          tooltip: s.text('thanks_title', 'Thanks'),
          onPressed: () =>
              Navigator.of(context)
                  .push(MaterialPageRoute(builder: (_) => const ThanksPage())),
        ),
        IconButton(
          icon: const Icon(Icons.account_circle_outlined),
          color: theme.foreground,
          tooltip: s.text('account_title', 'Account'),
          onPressed: () =>
              Navigator.of(context)
                  .push(MaterialPageRoute(builder: (_) => const AccountPage())),
        ),
      ],
      child: FutureBuilder<List<Member>>(
        future: _users,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return PageMessage(
              text: _failureText(s, snapshot.error!),
              action: s.text('thanks_retry', 'Try again'),
              onAction: () => setState(
                () => _users = AppServices.of(context).community.users(),
              ),
            );
          }
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          final query = _query.trim().toLowerCase();
          final users =
              [
                for (final user in snapshot.data!)
                  if (query.isEmpty ||
                      user.username.toLowerCase().contains(query))
                    user,
              ]..sort(
                (a, b) =>
                    a.supporter == b.supporter ? 0 : (a.supporter ? -1 : 1),
              );
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextField(
                decoration: InputDecoration(
                  prefixIcon: const Icon(Icons.search),
                  hintText: s.text('members_search', 'Search users'),
                ),
                onChanged: (value) => setState(() => _query = value),
              ),
              const SizedBox(height: 8),

              Text(
                AppServices.of(context).platform == PlatformVariant.ios
                    ? s.text(
                        'members_intro_ios',
                        'Registered LSX4 users. This list is shared with the Android app.',
                      )
                    : s.text(
                        'members_intro',
                        'Registered LSX4 users. This list is shared with the iOS app.',
                      ),
                style: _secondary(context),
              ),
              Text(
                s.text(
                  'members_public',
                  'All profiles and published reports are visible to everyone.',
                ),
                style: TextStyle(
                  fontSize: 12,
                  color: theme.foreground.withValues(alpha: 0.7),
                ),
              ),
              const SizedBox(height: 8),
              Expanded(
                child: snapshot.data!.isEmpty
                    ? PageMessage(
                        text: s.text(
                          'members_empty',
                          'No registered users yet',
                        ),
                      )
                    : users.isEmpty
                    ? PageMessage(
                        text: s.text(
                          'members_no_matches',
                          'No matches among loaded users.',
                        ),
                      )
                    : ListView.separated(
                        itemCount: users.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 8),
                        itemBuilder: (context, i) =>
                            _MemberRow(member: users[i]),
                      ),
              ),
            ],
          );
        },
      ),
    );
  }
}

class _MemberRow extends StatelessWidget {
  const _MemberRow({required this.member});

  final Member member;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    return GestureDetector(
      onTap: () => Navigator.of(context)
          .push(MaterialPageRoute(builder: (_) => MemberPage(member: member))),
      child: PageCard(
        padding: const EdgeInsets.all(10),
        child: Row(
          children: [
            MemberAvatar(member: member, size: 44),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(
                          member.username,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w500,
                            color: theme.foreground,
                          ),
                        ),
                      ),
                      if (member.supporter) ...[
                        const SizedBox(width: 6),
                        Tooltip(
                          message: s.text(
                            'member_supporter',
                            'Project supporter',
                          ),
                          child: const Icon(
                            Icons.workspace_premium,
                            size: 16,
                            color: Color(0xffffc857),
                          ),
                        ),
                      ],
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    s.format(
                      'members_reports',
                      'Reports: %1\$d',
                      args: [member.reportCount],
                    ),
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.foreground.withValues(alpha: 0.7),
                    ),
                  ),
                ],
              ),
            ),
            PlatformMarks(member: member),
          ],
        ),
      ),
    );
  }
}

class PlatformMarks extends StatelessWidget {
  const PlatformMarks({super.key, required this.member});

  final Member member;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final sources = member.registrationSources;
    if (sources.isEmpty) {
      return Tooltip(
        message: s.text(
          'member_platform_unknown',
          'Registration app not recorded',
        ),
        child: const Icon(Icons.help_outline, size: 17),
      );
    }
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final platform in sources)
          Tooltip(
            message: s.format(
              'member_registered_from',
              'Registered via {platform}',
              named: {'platform': platform},
            ),
            child: Padding(
              padding: const EdgeInsets.only(left: 4),
              child: platform == 'Android'
                  ? const SizedBox.square(
                      dimension: 17,
                      child: CustomPaint(painter: _RobotPainter()),
                    )
                  : const Icon(Icons.phone_iphone, size: 17),
            ),
          ),
      ],
    );
  }
}

class _RobotPainter extends CustomPainter {
  const _RobotPainter();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.translate(size.width / 2, size.height / 2);
    canvas.scale(size.height * 0.95);
    final paint = Paint()..color = const Color(0xff3ddc84);
    canvas.drawPath(Glyphs.androidRobot, paint);
    paint
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5 / 28
      ..strokeCap = StrokeCap.round;
    for (final (start, end) in Glyphs.androidAntennae) {
      canvas.drawLine(start, end, paint);
    }
  }

  @override
  bool shouldRepaint(_RobotPainter oldDelegate) => false;
}

class MemberAvatar extends StatelessWidget {
  const MemberAvatar({super.key, required this.member, required this.size});

  final Member member;
  final double size;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final url = AppServices.of(context).community.avatarUrl(member.avatar);
    final initial = Center(
      child: Text(
        member.username.isEmpty ? '?' : member.username[0].toUpperCase(),
        style: TextStyle(fontSize: size * 0.42, color: theme.foreground),
      ),
    );
    return ClipOval(
      child: SizedBox.square(
        dimension: size,
        child: ColoredBox(
          color: theme.accent.withValues(alpha: 0.25),
          child: url == null
              ? initial
              : Image.network(
                  url.toString(),
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => initial,
                ),
        ),
      ),
    );
  }
}

class MemberPage extends StatefulWidget {
  const MemberPage({super.key, required this.member});

  final Member member;

  @override
  State<MemberPage> createState() => _MemberPageState();
}

class _MemberPageState extends State<MemberPage> {
  late Future<List<CommunityReport>> _reports;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _reports = AppServices.of(context).community
        .reports(user: widget.member.id);
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final member = widget.member;
    return Lsx4Page(
      title: member.username,
      child: ListView(
        children: [
          PageCard(
            child: Row(
              children: [
                MemberAvatar(member: member, size: 64),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        member.username,
                        style: TextStyle(fontSize: 20, color: theme.foreground),
                      ),
                      if (member.joinedAt.isNotEmpty)
                        Text(
                          s.format(
                            'member_joined',
                            'Joined {date}',
                            named: {'date': member.joinedAt.split('T').first},
                          ),
                          style: TextStyle(
                            fontSize: 12,
                            color: theme.foreground.withValues(alpha: 0.7),
                          ),
                        ),
                      if (member.supporter)
                        Text(
                          s.text('member_supporter', 'Project supporter'),
                          style: const TextStyle(
                            fontSize: 12,
                            color: Color(0xffffc857),
                          ),
                        ),
                    ],
                  ),
                ),
                PlatformMarks(member: member),
              ],
            ),
          ),
          const SizedBox(height: 12),
          FutureBuilder<List<CommunityReport>>(
            future: _reports,
            builder: (context, snapshot) {
              if (snapshot.hasError) {
                return PageMessage(text: _failureText(s, snapshot.error!));
              }
              if (!snapshot.hasData) {
                return const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              if (snapshot.data!.isEmpty) {
                return PageMessage(
                  text: s.text(
                    'community_no_matches',
                    'No matching community reports.',
                  ),
                );
              }
              return Column(
                children: [
                  for (final report in snapshot.data!)
                    ReportRow(report: report),
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

class ReportRow extends StatelessWidget {
  const ReportRow({super.key, required this.report});

  final CommunityReport report;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: PageCard(
        padding: const EdgeInsets.all(10),
        child: Row(
          children: [
            Icon(
              report.playable
                  ? Icons.check_circle
                  : Icons.warning_amber_rounded,
              color: report.playable ? Colors.green : Colors.orange,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    report.gameTitle,
                    style: TextStyle(fontSize: 15, color: theme.foreground),
                  ),
                  Text(
                    '${report.platform} · ${report.titleId} · ${report.device}',
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.foreground.withValues(alpha: 0.7),
                    ),
                  ),
                  Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(text: report.appVersion),

                        if (!report.playable &&
                            report.operatingSystem?.toLowerCase() ==
                                services.platform.name &&
                            AppVersion.isOlder(
                              report.appVersion,
                              services.info.appVersion,
                            ))
                          TextSpan(
                            text:
                                ' ${s.text('community_old_version', '(old version)')}',
                            style: const TextStyle(color: Colors.redAccent),
                          ),
                      ],
                    ),
                    style: TextStyle(
                      fontSize: 12,
                      color: theme.foreground.withValues(alpha: 0.7),
                    ),
                  ),
                ],
              ),
            ),
            if (report.fps != null)
              Text(
                '${report.fps!.toStringAsFixed(0)} FPS',
                style: TextStyle(color: theme.accent),
              ),
          ],
        ),
      ),
    );
  }
}

class _RecognitionPage<T> extends StatefulWidget {
  const _RecognitionPage({
    required this.title,
    required this.load,
    required this.body,
  });

  final String title;
  final Future<T> Function(CommunityApi community) load;
  final List<Widget> Function(
    BuildContext context,
    T data,
    Widget Function(String label, Uri? url) link,
  )
  body;

  @override
  State<_RecognitionPage<T>> createState() => _RecognitionPageState<T>();
}

class _RecognitionPageState<T> extends State<_RecognitionPage<T>> {
  late Future<T> _data;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _data = widget.load(AppServices.of(context).community);
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    Widget link(String label, Uri? url) => url == null
        ? Text(label, style: TextStyle(fontSize: 16, color: theme.foreground))
        : InkWell(
            onTap: () =>
                services.host.openUrl(url.toString()).catchError((Object _) {}),
            child: Text(
              label,
              style: TextStyle(
                fontSize: 16,
                color: theme.accent,
                decoration: TextDecoration.underline,
              ),
            ),
          );
    return Lsx4Page(
      title: widget.title,
      child: FutureBuilder<T>(
        future: _data,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return PageMessage(
              text: _failureText(s, snapshot.error!),
              action: s.text('thanks_retry', 'Try again'),
              onAction: () =>
                  setState(() => _data = widget.load(services.community)),
            );
          }
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          return ListView(
            children: [
              PageCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: widget.body(context, snapshot.data as T, link),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

TextStyle _secondary(BuildContext context) => TextStyle(
  fontSize: 12,
  color: ThemeScope.of(context).foreground.withValues(alpha: 0.7),
);

class ThanksPage extends StatelessWidget {
  const ThanksPage({super.key});

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final onIos = AppServices.of(context).platform == PlatformVariant.ios;
    return _RecognitionPage<SupportersFeed>(
      title: s.text('thanks_title', 'Thanks'),
      load: (community) => community.supporters(),
      body: (context, feed, link) => [
        Text(
          s
              .text(
                'thanks_intro',
                'People who supported the project on ko-fi.com/lsx, helped with testing, or contributed in other ways are listed here.',
              )
              .replaceAllMapped(RegExp(r'\[([^\]]+)\]\([^)]+\)'), (m) => m[1]!),
          style: _secondary(context),
        ),
        const SizedBox(height: 12),
        if (feed.supporters.isEmpty)
          Text(s.text('thanks_empty', 'Nobody yet'), style: _secondary(context))
        else
          for (final name in feed.supporters)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: link(name, feed.links[name]),
            ),
        const SizedBox(height: 12),
        Text(
          s.text(
            'thanks_crown_note',
            'Supporters have a crown on their public profile and appear first in the user list.',
          ),
          style: _secondary(context),
        ),

        Text(
          onIos
              ? s.text(
                  'thanks_android_note',
                  'The list of supporters is also included in the Android version of the emulator.',
                )
              : s.text(
                  'thanks_ios_note',
                  'The list of supporters is also included in the iOS version of the emulator.',
                ),
          style: _secondary(context),
        ),
      ],
    );
  }
}

class BloggersPage extends StatelessWidget {
  const BloggersPage({super.key});

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final onIos = AppServices.of(context).platform == PlatformVariant.ios;
    final language = s.locale.split('-').first;
    return _RecognitionPage<List<Credit>>(
      title: s.text('bloggers_title', 'Blogers&Additional Information'),
      load: (community) => community.credits(),
      body: (context, credits, link) => [
        Text(s.text('bloggers_intro', ''), style: _secondary(context)),
        const SizedBox(height: 10),
        if (credits.isEmpty)
          Text(
            s.text('bloggers_empty', 'The list is empty for now'),
            style: _secondary(context),
          ),
        for (final credit in credits) ...[
          link(credit.name, credit.url),
          if (credit.description(language).isNotEmpty)
            Text(credit.description(language), style: _secondary(context)),
          const SizedBox(height: 8),
        ],
        Text(
          onIos
              ? s.text(
                  'bloggers_android_note',
                  'This list is also included in the Android version of the emulator.',
                )
              : s.text(
                  'bloggers_ios_note',
                  'This list is also included in the iOS version of the emulator.',
                ),
          style: _secondary(context),
        ),
      ],
    );
  }
}

class AccountPage extends StatefulWidget {
  const AccountPage({super.key});

  @override
  State<AccountPage> createState() => _AccountPageState();
}

class _AccountPageState extends State<AccountPage> {
  final _login = TextEditingController();
  final _password = TextEditingController();
  Member? _user;
  bool _busy = true;
  String _message = '';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_busy && _user == null && _message.isEmpty) _refresh();
  }

  @override
  void dispose() {
    _login.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function(CommunityApi api) action) async {
    final s = StringsScope.of(context);
    final api = AppServices.of(context).community;
    setState(() {
      _busy = true;
      _message = '';
    });
    try {
      await action(api);
    } on CommunityFailure catch (failure) {
      _message = s.text(failure.messageKey, failure.fallback);
    } catch (_) {
      _message = s.text(
        'report_error_server',
        'The server could not confirm this change. Try again.',
      );
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _claim(CommunityApi api) async {
    final receipts = await ReceiptBook(api.host).receipts();
    if (receipts.isNotEmpty) _user = await api.claimReports(receipts) ?? _user;
  }

  Future<void> _refresh() => _run((api) async {
    _user = await api.me();
    if (_user != null) await _claim(api);
  });

  Future<void> _signIn({required bool register}) => _run((api) async {
    _user = await api.signIn(
      _login.text.trim(),
      _password.text,
      register: register,
    );
    try {
      await _claim(api);
    } catch (_) {
      if (mounted) {
        _message = StringsScope.of(context).text(
          'account_claim_retry',
          'Signed in. Earlier reports will be linked when you retry.',
        );
      }
    }
  });

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final user = _user;
    return Lsx4Page(
      title: s.text('account_title', 'Account'),
      child: ListView(
        children: [
          PageCard(
            child: user != null
                ? Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          MemberAvatar(member: user, size: 48),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Text(
                              user.username,
                              style: TextStyle(
                                fontSize: 18,
                                color: theme.foreground,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Text(
                        s.text('account_signed_in', 'You are signed in'),
                        style: TextStyle(
                          color: theme.foreground.withValues(alpha: 0.7),
                        ),
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 10,
                        runSpacing: 10,
                        children: [
                          OutlinedButton(
                            onPressed: () => Navigator.of(context).push(
                              MaterialPageRoute(
                                builder: (_) => MemberPage(member: user),
                              ),
                            ),
                            child: Text(
                              s.text('account_profile', 'My public profile'),
                            ),
                          ),
                          OutlinedButton(
                            onPressed: _busy
                                ? null
                                : () => _run((api) async {
                                    await api.signOut();
                                    _user = null;
                                  }),
                            child: Text(s.text('account_sign_out', 'Sign out')),
                          ),
                        ],
                      ),
                    ],
                  )
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        s.text(
                          'account_intro',
                          'Use a login and password to keep your profile and reports together.',
                        ),
                        style: TextStyle(
                          color: theme.foreground.withValues(alpha: 0.8),
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _login,
                        autocorrect: false,
                        decoration: InputDecoration(
                          labelText: s.text('account_login', 'Login'),
                        ),
                      ),
                      TextField(
                        controller: _password,
                        obscureText: true,
                        decoration: InputDecoration(
                          labelText: s.text('account_password', 'Password'),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        s.text(
                          'account_rules',
                          'Login: 3–32 letters, numbers, _, . or -. Password: 10–128 characters.',
                        ),
                        style: TextStyle(
                          fontSize: 12,
                          color: theme.foreground.withValues(alpha: 0.6),
                        ),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: FilledButton(
                              onPressed: _busy
                                  ? null
                                  : () => _signIn(register: false),
                              child: Text(s.text('account_sign_in', 'Sign in')),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: OutlinedButton(
                              onPressed: _busy
                                  ? null
                                  : () => _signIn(register: true),
                              child: Text(
                                s.text('account_register', 'Create account'),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
          ),
          if (_busy)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()),
            ),
          if (_message.isNotEmpty)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                _message,
                style: const TextStyle(color: Colors.orangeAccent),
              ),
            ),
        ],
      ),
    );
  }
}
