# WanderNest development log

## 2026-12-10 (IST)
- `8316113` — Homepage: mobile grid containment, swipe scroll snapping, accessible pause/resume, reduced-motion autoplay disabled by default, removed unrelated page-click rotation. Preserved hover previews and destination links.
- Test: inline JavaScript parsed successfully before commit. Browser, image accuracy, live weather and PDF output remain unverified.
- No manual production publishing, paid services or Lovable changes.

- 2026-12-10: `93bcf8e` — NOVA explicit microphone consent, unsupported-browser notice, preserved typed request and offline itinerary button, stop guard for pending audio. All inline scripts parsed successfully; browser microphone, service availability and visual tests pending. Existing remote service retained; no new paid service or publishing.

- 2026-12-10: `18f6e2c` — Journey narration now uses browser speech synthesis instead of remote audio requests; prefers available UK English voices, synchronizes day selection, supports pause/resume/stop, cancels on manual navigation and page exit. Syntax checks and three voice-selection assertions passed. Actual browser audio, device voice availability, scene accuracy and PDF output remain unverified. Planner remote chat unchanged; no new paid service or manual publishing.

- 2026-12-10 IST — `6398846`: Journey dashboard now rebuilds stored itinerary article headings, day labels and activity slots using textContent rather than adopting parsed HTML nodes. This reduces stored-markup injection risk and preserves narration selectors. Both inline scripts passed JavaScript syntax compilation; browser rendering, adversarial DOM tests and PDF output remain unverified. No deployment or paid service changes.
