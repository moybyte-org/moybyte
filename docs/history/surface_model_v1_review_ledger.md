# The surface model's review ledger

Section 12 of `docs/surface_model_v1.md`, moved here: the architecture and performance reviews' findings (A1 to A10, F1 to F10) and where each was folded in, the traceability of the 2026-08 draft.

Arch review (verdict LOCK AFTER FIXES) → folded: A1 three-legged gate → §3
rewritten as three producer classes; A2 gen lifetime/sid aliasing → §2
monotonic mint + sid rules; A3 per-buffer last-seen + `end_frame()` → §4;
A4 wire compat self-contradiction + wrong wire shape → §6 versioned break +
corrected shapes; A5 the S3 gate + non-mechanical migration → §3 Class A
epoch rule, §5.1 gate wording; A6 delta safety net +
pixel-less L8 → §5.4 + L8 per-tier; A7 drop-recovery → §5.4 keyframe verb +
§6 scr invariant (b); A8 chrome/overlays/cursor → §5 preamble, §3 Class B/C
+ cursor note; A9 ledger deletions → §7, each row's standing +
grep-tests; A10 resize/L1, frameskip/L9, Stage 9 re-partition, windowed
goldens, P4 buffer ownership → L1, L9, §2, §5.3/§9, §5.2.

Perf review (verdict STANDS WITH FIXES) → folded: F1 drag claim/baseline →
§5.4 PREDICTED + the web baseline-first gate + skip-draw stated; F2 the web
scroll retention's drop hazard → §6 invariant (b); F3 device wrong-tier arithmetic → §5.4
device bullet rewritten + bytes-AND-ms gate; F4 L8 perf direction → L8 +
the make-group drag gate (§5.2); F5 producer audit / "mechanical" retracted → §3;
F6 S3 gate wording + arithmetic → L6/§5.1; F7 GC contradiction → §5.4 A/B;
F8 L8 cost/per-tier definition → L8; F9 compositor memory/"for free" →
§5.4 ESTIMATED + phone gate + banked 8× blit win; F10 number wording →
§5.4/§6 corrected.
