#!/usr/bin/env python3
"""A pinned --roadmap-only area is strictly prioritized: unknown-area PRs are kept, but come last."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tauceti_tools import survey_facts as shared

from tauceti_worker import survey_facts
from tauceti_worker.survey import AUTO_STAGES, Candidate, PRInfo, Survey, cascade, unknown_area_prs


def pr(number, labels=(), head_ref="feature", targets=(), bump=False):
    return PRInfo(
        number=number,
        head_oid="b" * 40,
        head_ref=("bump-mathlib/" + "c" * 40) if bump else head_ref,
        head_owner="TauCetiProject",
        head_repo="TauCeti",
        is_draft=False,
        mergeable="MERGEABLE",
        author="tauceti-review-bot[bot]" if bump else "someone",
        build_success=True,
        build_failed=False,
        author_is_bot=bump,
        labels=list(labels),
        target_focuses=tuple(targets),
    )


def main():
    fails = 0

    def check(message, actual, expected):
        nonlocal fails
        ok = actual == expected
        print(f"[{'OK ' if ok else 'XX '}] {message}: {actual!r} (want {expected!r})")
        fails += not ok

    # Scope: the worker uses the shared reduction, which keeps unknown areas in every scope.
    check("worker scope is the shared reduction", survey_facts.in_scope is shared.in_scope, True)
    check("roadmap/Unknown stays in a pinned scope", survey_facts.in_scope(["roadmap/Unknown"], (), "", "PDE"), True)
    check("another area stays excluded", survey_facts.in_scope(["roadmap/Topology"], (), "", "PDE"), False)

    def survey(scope):
        sv = Survey(worker_id="test", roadmap_only=scope)
        sv.open_prs = [
            pr(1, ["roadmap/Unknown"], "roadmap/x"),
            pr(2, ["roadmap/PDE"], "roadmap/y"),
            pr(3),  # non-roadmap maintenance
            pr(4, (), "roadmap/work"),  # unlabeled roadmap branch, no target marker
            pr(5, (), "roadmap/work", targets=("PDE",)),  # placed by its target marker
            pr(6, ["roadmap/PDE", "roadmap/Unknown"], "roadmap/z"),  # known label outranks Unknown
            pr(9, bump=True),
        ]
        sv.rebaseable.actionable += [Candidate(1, "b" * 40, "conflicting"), Candidate(3, "b" * 40, "conflicting")]
        sv.needs_fix.actionable += [Candidate(4, "b" * 40, "blocking"), Candidate(9, "b" * 40, "blocking")]
        sv.reviewable.actionable += [Candidate(n, "b" * 40, "ready") for n in (2, 5, 6)]
        return sv

    pinned = survey("PDE")
    check("unknown-area PRs under a pinned area", unknown_area_prs(pinned), {1, 4})
    check(
        "pinned cascade: bumps, then in-area and maintenance in stage order, then unknown areas",
        [(stage, c.pr) for stage, c in cascade(pinned, AUTO_STAGES)],
        [("fix", 9), ("rebase", 3), ("review", 2), ("review", 5), ("review", 6), ("rebase", 1), ("fix", 4)],
    )
    # Upstream's landing tiers: a re-review (tier 1) of an unknown-area PR still waits behind
    # in-area first reviews, also when review-first ordering moves reviews ahead.
    sv = survey("PDE")
    sv.reviewable.actionable.append(Candidate(1, "b" * 40, "re-review", rereview=True))
    for review_first in (False, True):
        order = [(stage, c.pr) for stage, c in cascade(sv, AUTO_STAGES, review_first=review_first)]
        check(
            f"unknown-area re-review stays behind in-area work (review_first={review_first})",
            order.index(("review", 1)) > max(order.index(("review", n)) for n in (2, 5, 6)),
            True,
        )
    # Listed-PR promotion swaps only within the same stage, tier and area class.
    sv = survey("PDE")
    sv.me_login = "someone"
    order = [(stage, c.pr) for stage, c in cascade(sv, AUTO_STAGES, frozenset({1}))]
    check("a listed unknown-area PR is not promoted over in-area work", order[-2:], [("rebase", 1), ("fix", 4)])
    order = [(stage, c.pr) for stage, c in cascade(sv, AUTO_STAGES, frozenset({6}))]
    check("a listed in-area PR is still promoted within its stage", order[2], ("review", 6))

    for scope in ("", "any", "auto"):
        sv = survey(scope)
        check(f"unpinned scope {scope!r} ranks nothing as unknown", unknown_area_prs(sv), set())
        check(
            f"unpinned scope {scope!r} keeps plain stage order",
            [(stage, c.pr) for stage, c in cascade(sv, AUTO_STAGES)],
            [("fix", 9), ("rebase", 1), ("rebase", 3), ("fix", 4), ("review", 2), ("review", 5), ("review", 6)],
        )

    print(f"\n{'PASS' if not fails else 'FAIL'}: {fails} assertion failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
