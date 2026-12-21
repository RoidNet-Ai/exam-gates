// Gate: every question in the bank has an Arabic explanation.
//
// The app renders `map[question.id] ?? question.explanation`, so a question with
// no entry in assets/questions/i18n/ar.json shows the English explanation inside
// an Arabic screen, with nothing telling the reader. That is silent and it comes
// back the moment anyone adds a question, so it fails the build instead.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('every question id has an Arabic explanation', () {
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
    expect(ids, isNotEmpty, reason: 'no questions found in assets/questions');

    final arFile = File('assets/questions/i18n/ar.json');
    expect(arFile.existsSync(), isTrue, reason: 'assets/questions/i18n/ar.json is missing');
    final translated = (jsonDecode(arFile.readAsStringSync()) as Map).keys.cast<String>().toSet();

    final missing = ids.where((id) => !translated.contains(id)).toList();
    expect(
      missing,
      isEmpty,
      reason: '${missing.length} of ${ids.length} questions have no Arabic explanation '
          '(first ten: ${missing.take(10).join(', ')}). The app falls back to the English '
          'explanation for these without saying so.',
    );
  });
}
