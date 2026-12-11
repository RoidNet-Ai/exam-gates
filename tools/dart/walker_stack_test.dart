// The arrival predicate, held to the cases that matter.
//
// Capture run 48723059914 lost the quiz screen because the predicate was a canPop
// boolean: standing on the lesson page, every push is canPop-true before and after
// the tap, so a correct tap read as no navigation. The case below at depth two is
// that run; the depth-one case is the one that always worked, and the replace case
// is why depth alone is not enough either.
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
    check('depth 2 replace', walker.arrivalReason(lesson, replaced),
        'the top of the stack changed to QuizPage');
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

  test('an unmeasured navigator does not arrive', () {
    check('no before', walker.arrivalReason(null, lesson), null);
    check('no after', walker.arrivalReason(lesson, null), null);
  });
}
