// The arrival rule, as the walker in every exam-prep repo must carry it.
//
// This file is NOT distributed by sync_gates.py. The code below lives inside each
// repo's own .github/ci/shots_test.dart, which carries that repo's pre-state work,
// so it cannot be replaced wholesale. What is distributed is the test that holds it
// (tools/dart/walker_stack_test.dart -> test/walker_stack_test.dart): that test
// imports the walker and fails to compile when these three names are absent, and
// fails on the depth-two case when the predicate is a canPop boolean.
//
// Why the rule exists: capture run 48723059914 in learnarabic lost the quiz screen.
// Standing on the lesson page the stack is two deep, so every push is canPop-true
// before and after the tap, and a correct tap read as no navigation. The screen
// became unphotographable and the set came back with six rows instead of seven.
//
// Arrival is the top of the stack changing: the depth grew, or the page on top is a
// different page (a replace keeps the depth and swaps the screen). It is never
// "depth plus one", and where the navigator has no pages there is no fallback to
// canPop: the caller records a named gap saying arrival is unmeasured there.
//
// Paste these three declarations into the walker, unchanged.

class StackTop {
  const StackTop(this.depth, this.top);
  final int depth;
  final String top;
  @override
  String toString() => 'depth $depth, top $top';
}

// The pages-based navigator's stack, or null when this navigator does not use the
// pages API. Null is not "no navigation": it means this walker cannot judge arrival
// here, and the caller records a named gap instead of guessing from a boolean that
// means something else.
StackTop? stackTop(WidgetTester t) {
  final f = find.byType(Navigator);
  if (f.evaluate().isEmpty) return null;
  try {
    final pages = t.state<NavigatorState>(f.first).widget.pages;
    if (pages.isEmpty) return null;
    final last = pages.last;
    final name = last.name == null ? '' : ':${last.name}';
    final key = last.key == null ? '' : '#${last.key}';
    return StackTop(pages.length, '${last.runtimeType}$name$key');
  } catch (_) {
    return null;
  }
}

// Which arrival fact fired, or null when neither did. Pure, so the test suite can
// hold the cases: a push at depth one, a push from depth two, a replace that keeps
// the depth, and a tap that changed nothing.
String? arrivalReason(StackTop? before, StackTop? after) {
  if (before == null || after == null) return null;
  if (after.depth > before.depth) return 'depth ${before.depth} -> ${after.depth}';
  if (after.top != before.top) return 'the top of the stack changed to ${after.top}';
  return null;
}
