import 'dart:async';

import 'package:clock/clock.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../core/strings.dart';

class HoldToMark extends StatefulWidget {
  const HoldToMark({
    super.key,
    required this.child,
    required this.onTap,
    required this.onDetails,
    required this.onMark,
  });

  static const unplayableAfter = Duration(seconds: 4);
  static const playableAfter = Duration(seconds: 5);
  static const _start = Duration(milliseconds: 600);

  final Widget child;
  final VoidCallback onTap;
  final VoidCallback onDetails;

  final ValueChanged<bool> onMark;

  @override
  State<HoldToMark> createState() => _HoldToMarkState();
}

class _HoldToMarkState extends State<HoldToMark> {
  Timer? _ticker;
  Duration _held = Duration.zero;
  DateTime? _since;

  void _begin(LongPressStartDetails _) {
    _since = clock.now().subtract(HoldToMark._start);
    _ticker = Timer.periodic(const Duration(milliseconds: 80), (_) => _tick());
    _tick();
  }

  void _tick() {
    final since = _since;
    if (since == null) return;
    final held = clock.now().difference(since);
    final crossed =
        (held >= HoldToMark.unplayableAfter &&
            _held < HoldToMark.unplayableAfter) ||
        (held >= HoldToMark.playableAfter && _held < HoldToMark.playableAfter);
    if (crossed) HapticFeedback.selectionClick();
    setState(() => _held = held);
  }

  void _end(LongPressEndDetails _) {
    final held = _since == null
        ? Duration.zero
        : clock.now().difference(_since!);
    _stop();
    if (held >= HoldToMark.unplayableAfter) {
      widget.onMark(held >= HoldToMark.playableAfter);
    } else {
      widget.onDetails();
    }
  }

  void _stop() {
    _ticker?.cancel();
    _ticker = null;
    _since = null;
    if (mounted) setState(() => _held = Duration.zero);
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final seconds = _held.inMilliseconds / 1000;
    final playable = _held >= HoldToMark.playableAfter;
    return GestureDetector(
      onTap: widget.onTap,
      onLongPressStart: _begin,
      onLongPressEnd: _end,
      onLongPressCancel: _stop,
      child: Stack(
        children: [
          widget.child,
          if (_held > Duration.zero)
            Positioned(
              left: 8,
              right: 8,
              bottom: 6,
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: Colors.black.withValues(alpha: 0.72),
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(8, 6, 8, 6),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        LinearProgressIndicator(
                          value: (seconds / 5).clamp(0, 1),
                          color: playable ? Colors.green : Colors.orange,
                        ),
                        Text(
                          playable
                              ? s.text('hold_positive', 'Release: Playable')
                              : _held >= HoldToMark.unplayableAfter
                              ? s.text(
                                  'hold_negative',
                                  'Release: Unplayable · hold to 5s for Playable',
                                )
                              : s.text(
                                  'hold_help',
                                  'Hold: 4s Unplayable · 5s Playable',
                                ),
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 11,
                            color: Colors.white,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
