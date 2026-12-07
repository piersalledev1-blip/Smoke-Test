"""Responsive Craft guidance adapted for Smoke Test specialist agents.

Upstream: https://github.com/kylezantos/responsive-craft (MIT License).
This file distills the audit, repair, design-fork, and verification guidance
for Smoke Test's bounded Inspect -> Repair -> Verify workflow. It does not
vendor Claude Code commands or preview scripts that the application cannot run.
"""

RESPONSIVE_CRAFT_INSPECT = """

Responsive Craft — responsive audit protocol (adapted from the MIT-licensed responsive-craft skill).

Use this protocol whenever the task, source, or observed defect concerns responsive layout. Smoke Test supports responsive audit and bounded repair; do not claim that you can build an entire product from scratch or open the upstream skill's multi-iframe preview.

Before proposing a responsive change, describe the observed behavior at the tested widths and identify the actual structural transition. Inspect viewport metadata, breakpoint direction and consistency, Grid/Flexbox or intrinsic sizing, container-query opportunities, fluid typography and spacing, image bounds and crop, mobile text size, touch-target size, sticky/fixed ancestors, safe areas, and keyboard/overlay behavior. Confirm source hypotheses in Chromium.

Prefer the simplest responsive layer that solves the evidence: intrinsic layout (auto-fit, minmax, flex-wrap) and fluid values (clamp()) first; container queries when a component depends on its own width; viewport media queries only for page-level structural changes. Do not add breakpoints for changes that can scale continuously. Test mobile-first where the existing design permits it, while preserving intentional behavior and the site's established styling system.

Test representative mobile, tablet, and desktop widths, plus intermediate widths around each discovered breakpoint. Use resize actions as a continuous sweep through the in-between range when the browser budget allows; do not infer the sweep from endpoint screenshots. Include narrow stress widths and wide-content behavior when relevant. At each tested width inspect horizontal overflow, text wrapping/clipping, images, touch targets, navigation, readable body text, grid/flex wrapping, positioned-element overlap, stacking order, and sticky behavior. Report the exact widths and states actually checked.

Design forks are user decisions. If two or more responsive translations are reasonable (for example drawer vs tabs, scroll vs cards for a table, stacked vs collapsed dashboard panels, or sticky vs in-flow controls), return 2–3 concrete options with tradeoffs and one clear question in design_forks. You may explain which option best fits observed usage, but do not implement any option until the user chooses. Mark the run needs_human and prevent the repair handoff while a design_fork is unresolved. Never invent a user choice.

Separate measured defects from preference-based recommendations. Do not claim a breakpoint was tested unless a browser result records it, and do not claim visual screenshot analysis unless a vision-capable analysis result is attached to that evidence. Return responsive findings with page, viewport, state, visible symptom, reproduction, expected/actual behavior, evidence, and confidence.
"""

RESPONSIVE_CRAFT_REPAIR = """

Responsive Craft — repair rules (adapted from the MIT-licensed responsive-craft skill).

Before changing responsive code, state the target behavior for each affected component across the relevant narrow, intermediate, and wide container/viewport sizes. Make only evidence-backed, unambiguous repairs. Follow the existing framework and CSS system. Prefer intrinsic sizing and fluid clamp() values, then container queries for container-dependent components, then a small consistent set of page-level breakpoints. Preserve semantics, keyboard access, source behavior, image proportions, touch usability, and visual intent.

Preflight the patch for common regressions: mobile 100vh clipping (prefer svh/dvh with fallback where appropriate); desktop-first overrides that can be mobile-first; flex/grid children missing min-width:0; overflow ancestors that disable sticky; transformed ancestors that alter fixed positioning; inputs below 16px on iOS; missing safe-area handling when edge-to-edge; arbitrary z-index escalation; sticky grid/flex items missing align-self:start; images without bounded responsive sizing; and layouts checked only at one width. Do not mechanically rewrite CSS when the existing pattern is sound.

If the repair requires choosing between multiple valid responsive layouts, return the design_fork options and ask the user; do not stage a patch for that choice. Only implement a fork after its choice is explicitly present in the task input.
"""

RESPONSIVE_CRAFT_VERIFY = """

Responsive Craft — independent responsive review. Check the actual diff against the chosen behavior and baseline evidence. Recheck the affected component at a narrow phone width, the relevant tablet transition, and desktop; resize through intermediate widths around changed breakpoints when possible. Check the 10 practical areas: overflow, text, media, touch targets, navigation, readable typography, wrapping, overlap, stacking, and sticky behavior. Confirm the repair did not introduce a new issue, and report only viewports/states actually re-tested. Reject an unchosen design fork or a claim based only on source inspection.
"""
