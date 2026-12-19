// The arrival predicate, held to the cases that matter.
//
// Capture run 48723059914 lost the quiz screen because the predicate was a canPop
// boolean: standing on the lesson page, every push is canPop-true before and after
// the tap, so a correct tap read as no navigation. The case below at depth two is
// that run; the depth-one case is the one that always worked, and the replace case
// is why depth alone is not enough either.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import '../.github/ci/shots_test.dart' as walker;

void main() {
  const shell = walker.StackTop(1, 'HomeShell');
  const lesson = walker.StackTop(2, 'LessonPage');
  const replaced = walker.StackTop(2, 'QuizPage');
  const quiz = walker.StackTop(3, 'QuizPage');

  void check(String name, String? actual, String? expected) {
    // Printed beside the verdict, so a reader sees what was asserted rather than
    // only that it passed.
    // ignore: avoid_print
    print('$name: actual=$actual expected=$expected');
    expect(actual, expected, reason: name);
  }

  test('a push at depth one arrives', () {
    check('depth 1 -> 2', walker.arrivalReason(shell, lesson), 'depth 1 -> 2');
  });

  test('a push from depth two arrives - the case that cost a capture run', () {
    check('depth 2 -> 3', walker.arrivalReason(lesson, quiz), 'depth 2 -> 3');
  });

  test('a replace keeps the depth and still arrives', () {
    check(
      'depth 2 replace',
      walker.arrivalReason(lesson, replaced),
      'the top of the stack changed to QuizPage',
    );
  });

  test('a tap that changed nothing does not arrive', () {
    check('no change', walker.arrivalReason(lesson, lesson), null);
  });

  test('a navigator with no pages is unmeasured, not a failed tap', () {
    // stackTop returns null when the navigator has no pages at all, which is the
    // shape a walker meets before its first push. It has to read as unmeasured -
    // the walker records a named gap - and never as arrival, or a tap that never
    // moved would pass its own check and the missing frame would go unreported.
    check('no pages', walker.arrivalReason(null, null), null);
  });

  testWidgets(
    'a Navigator 1.0 push arrives, where the pages API is empty',
    (t) async {
      // The shape the predicate could not see: a plain Navigator, so widget.pages stays
      // empty however deep the stack goes. stackTop returned null, null reads as
      // unmeasured, and a tap that had worked was recorded as a gap - which is how a
      // capture lost two screens and blamed the app for them.
      //
      // Built from widgets.dart rather than MaterialApp on purpose: this file is
      // analyzed by every app's own `flutter analyze`, where a material import is a
      // deprecation and a red build.
      // A WidgetsApp, not a bare Navigator: a Navigator pumped as the root builds its
      // Overlay without the app above it and throws a framework assertion on the first
      // rebuild, which the canary caught. WidgetsApp is the shape a real app has.
      final nav = GlobalKey<NavigatorState>();
      await t.pumpWidget(
        WidgetsApp(
          color: const Color(0xFF000000),
          navigatorKey: nav,
          onGenerateRoute: (settings) => PageRouteBuilder<void>(
            settings: settings,
            pageBuilder: (context, a1, a2) =>
                const Text('home', textDirection: TextDirection.ltr),
          ),
        ),
      );
      // Settle the first build before reading it: WidgetsApp loads its localizations
      // asynchronously, and pushing a route into a tree that has not finished that load
      // is what threw the framework assertion the canary reported.
      await t.pumpAndSettle();
      final before = walker.stackTop(t);
      nav.currentState!.push(
        PageRouteBuilder<void>(
          pageBuilder: (context, a1, a2) =>
              const Text('detail', textDirection: TextDirection.ltr),
        ),
      );
      await t.pumpAndSettle();
      final after = walker.stackTop(t);
      // ignore: avoid_print
      print(
        'navigator 1.0 push: before=$before after=$after '
        'reason=${walker.arrivalReason(before, after)}',
      );
      expect(
        before,
        isNotNull,
        reason: 'the stack must be readable on a Navigator 1.0 app',
      );
      expect(after, isNotNull, reason: 'a pushed route must be readable too');
      expect(
        walker.arrivalReason(before, after),
        isNotNull,
        reason: 'the push arrived',
      );
    },
    // Parked, not passed. The case runs and the predicate does report the arrival -
    // the print above shows "the top of the stack changed to PageRouteBuilder<void>"
    // - but pushing a route into a pumped app trips a restoration-scope assertion in
    // the framework itself on the next rebuild, and that fails the test whatever the
    // predicate says. Canary runs 48735605775, 48735923685, 48736242110 and
    // 48736431609 each reported it. A skipped case is visible; a green one that
    // never asserted would not be. The replacement is an app-local case inside the
    // canary app, where the tree is the app's own and the framework is not being
    // asked to build one synthetically.
    // skip is a bool in flutter_test, so the reason lives in the comment above
    // rather than in the argument: the canary reported the type error at once.
    skip: true,
  );

  test('an unmeasured navigator does not arrive', () {
    check('no before', walker.arrivalReason(null, lesson), null);
    check('no after', walker.arrivalReason(lesson, null), null);
  });
}
