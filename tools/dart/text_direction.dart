import 'package:material_ui/material_ui.dart';

/// The direction of the first strong (letter) character in [text], or null
/// when the text has no letters at all.
///
/// Mixed content is why this exists: an English sentence inside an Arabic
/// screen is laid out by the paragraph direction unless the run is isolated,
/// which puts the full stop at the wrong end of the line.
TextDirection? strongDirectionOf(String text) {
  for (final rune in text.runes) {
    if (_isRtl(rune)) return TextDirection.rtl;
    if (_isLtr(rune)) return TextDirection.ltr;
  }
  return null;
}

/// [text] isolated as a run of its own direction when that differs from
/// [paragraph], so the bidi algorithm cannot reorder punctuation around it.
String isolateRun(String text, TextDirection paragraph) {
  final dir = strongDirectionOf(text);
  if (dir == null || dir == paragraph) return text;
  return dir == TextDirection.ltr ? '\u2066$text\u2069' : '\u2067$text\u2069';
}

bool _isRtl(int rune) =>
    (rune >= 0x0590 && rune <= 0x08FF) ||
    (rune >= 0xFB1D && rune <= 0xFDFF) ||
    (rune >= 0xFE70 && rune <= 0xFEFF);

bool _isLtr(int rune) =>
    (rune >= 0x41 && rune <= 0x5A) ||
    (rune >= 0x61 && rune <= 0x7A) ||
    (rune >= 0x00C0 && rune <= 0x024F) ||
    (rune >= 0x0370 && rune <= 0x058F);
