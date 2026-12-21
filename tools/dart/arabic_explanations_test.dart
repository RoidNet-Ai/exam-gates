// Gate: every question in the bank has an explanation in every locale the app ships.
//
// The apps render `map[question.id] ?? question.explanation`, so a question with no
// entry in assets/questions/i18n/<locale>.json shows the English explanation inside a
// translated screen, with nothing telling the reader. That is how three apps carried
// untranslated sections without anything failing: the trade and basic-skills halves of
// their banks were never translated and nobody could see it from the build.
//
// The locales come from what the app actually offers (supportedLocales in lib/app.dart),
// not from the files that happen to sit in the i18n directory: a stray file for a
// language nobody can select must not fail the build, and a language that can be
// selected must not pass because its file is simply absent.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

const _source = 'en';

Set<String> _shippedLocales() {
  final app = File('lib/app.dart');
  if (!app.existsSync()) return {};
  final source = app.readAsStringSync();
  final block = RegExp(r'supportedLocales\s*:\s*(?:const\s*)?\[([^\]]*)\]')
      .firstMatch(source);
  if (block == null) return {};
  return RegExp(r"Locale\(\s*'([A-Za-z_-]+)'")
      .allMatches(block.group(1)!)
      .map((m) => m.group(1)!)
      .where((code) => code != _source)
      .toSet();
}

List<String> _questionIds() {
  final dir = Directory('assets/questions');
  expect(dir.existsSync(), isTrue, reason: 'assets/questions is missing');
  final ids = <String>[];
  for (final entity in dir.listSync()) {
    if (entity is! File || !entity.path.endsWith('.json')) continue;
    if (entity.path.endsWith('manifest.json')) continue;
    final decoded = jsonDecode(entity.readAsStringSync());
    final questions = decoded is Map ? (decoded['questions'] as List? ?? const []) : (decoded as List);
    for (final q in questions) {
      if (q is Map && q['id'] is String) ids.add(q['id'] as String);
    }
  }
  return ids;
}

void main() {
  test('every question has an explanation in every shipped locale', () {
    final ids = _questionIds();
    expect(ids, isNotEmpty, reason: 'no questions found in assets/questions');

    final locales = _shippedLocales();
    if (locales.isEmpty) {
      // Nothing to check: the app offers one language, or its locale list is not a
      // literal this test can read. Not a pass for a translated app, but not a failure
      // for a single-language one either.
      return;
    }

    for (final locale in locales.toList()..sort()) {
      final file = File('assets/questions/i18n/$locale.json');
      if (!file.existsSync()) {
        fail('the app offers $locale but assets/questions/i18n/$locale.json does not '
            'exist, so every question falls back to English in a $locale session');
      }
      final translated =
          (jsonDecode(file.readAsStringSync()) as Map).keys.cast<String>().toSet();
      final missing = ids.where((id) => !translated.contains(id)).toList();
      expect(
        missing,
        isEmpty,
        reason: '${missing.length} of ${ids.length} questions have no $locale explanation '
            '(first ten: ${missing.take(10).join(', ')}). The app falls back to the English '
            'explanation for these without saying so.',
      );
    }
  });
}
