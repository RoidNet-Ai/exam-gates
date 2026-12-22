// Gate: an Arabic string must not put two numbers around a bare slash.
//
// A spaced slash ("50 / 60") is a neutral that takes the paragraph direction,
// and whitespace on either side of the slash breaks the number run. An unspaced
// pair ("50/60", a date like "1/2025") stays one run and is left alone.
// so inside an Arabic line the two numbers render in reverse order. Fixing it
// by swapping the numbers in the string is wrong: it breaks the meaning for
// every LTR consumer. Isolate the pair instead: FSI ... PDI (U+2066/U+2069),
// written as a \u2066 escape because a literal code point in a Dart literal is
// flagged by the analyzer (text_direction_code_point_in_literal).
//
// Only the Arabic segment of a line is checked. English "50 / 60" is correct
// English and renders left-to-right on its own.
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';

final _barePair = RegExp(r'\d+(?:\s+/\s*|\s*/\s+)\d+');
final _arabic = RegExp(r'[\u0600-\u06FF]');
final _arValue = RegExp(r"'ar'\s*:\s*'((?:[^'\\]|\\.)*)'");

/// Replace the escapes a Dart source uses for the bidi controls, so the gate
/// judges the text the app will actually show.
String _unescape(String s) => s
    .replaceAll(r'\u2066', '\u2066')
    .replaceAll(r'\u2069', '\u2069')
    .replaceAll(r'\u202a', '\u202a')
    .replaceAll(r'\u202c', '\u202c');

/// True when the pair is already isolated: FSI/LRE immediately before and
/// PDI/PDF immediately after, which is what keeps it left-to-right.
bool _isolated(String text, int start, int end) {
  if (start < 1 || end >= text.length) return false;
  final before = text[start - 1];
  final after = text[end];
  return (before == '\u2066' || before == '\u202a') &&
      (after == '\u2069' || after == '\u202c');
}

void main() {
  test('no Arabic string puts two numbers around a bare slash', () {
    final offenders = <String>[];
    final dir = Directory('lib');
    if (!dir.existsSync()) return;
    for (final entity in dir.listSync(recursive: true)) {
      if (entity is! File || !entity.path.endsWith('.dart')) continue;
      final lines = entity.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        if (!_arabic.hasMatch(lines[i])) continue;
        // Judge the Arabic value only; fall back to the whole line when the
        // string is not written as an 'ar': '...' pair.
        final matches = _arValue.allMatches(lines[i]);
        final segments = matches.isEmpty
            ? <String>[_unescape(lines[i])]
            : matches.map((m) => _unescape(m.group(1)!)).toList();
        for (final seg in segments) {
          for (final m in _barePair.allMatches(seg)) {
            if (_isolated(seg, m.start, m.end)) continue;
            offenders.add('${entity.path}:${i + 1}  ${lines[i].trim()}');
            break;
          }
        }
      }
    }
    expect(offenders, isEmpty,
        reason: 'Isolate the pair with \\u2066 ... \\u2069, do not reorder the '
            'numbers:\n${offenders.join('\n')}');
  });
}
