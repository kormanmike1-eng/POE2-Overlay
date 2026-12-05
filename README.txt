POE2 Notes v17 | Auto-Updating Campaign Overlay
================================================

WINDOWS PORTABLE VERSION
1. Close the old overlay completely.
2. Extract all files into the SAME folder as v15 (keep your notes.json and
   campaign_state.json). Do not overwrite your own notes files.
3. If Python/PySide6 is not installed, run Install.bat once.
4. Double-click Start_v17.vbs. Startup uses pyw.exe: no console window.
5. Click the campaign icon (▤) for the independent, movable guide.
6. The guide checks the upstream speedrun route shortly after opening and
   every 6 hours. Force Update ↻ checks immediately.
7. If necessary, click Log file to select POE2's logs/Client.txt.

IMPORTANT ABOUT DECEMBER 11, 2026 POE2 1.0
* Acts 5 and 6 replace the older Interludes. The v15 campaign.json provided
  as OFFLINE FALLBACK was written for 0.5.5. It is NOT a verified v1.0 route.
* The app reads fresh route data from:
  https://poe2speedrun.malura.de/overlay/guide.json
* When this independent provider publishes a 1.0 guide, Force Update or
  the 6-hour check will import it automatically. If the provider has not
  published a 1.0 guide, the app displays NOT VERIFIED FOR 1.0.
* A source patch number is not proof of the mathematically fastest route.
  Zone layouts are random and optimal choices depend on your build.
* Patch news is also read from the official Path of Exile RSS feed:
  https://www.pathofexile.com/news/rss
  Patch notes are used as alerts, not automatically rewritten into routes.

SAVED LOCALLY
notes.json                 - personal notes + overlay settings (never updated)
campaign_state.json        - completed steps + position (never overwritten)
campaign_live.json         - automatically downloaded guide (updated)
campaign_live.bak          - last downloaded copy (rollback)
campaign.json              - legacy offline backup only

GitHub mirror: https://github.com/kormanmike1-eng/POE2-Overlay
Direct upstream is preferred for fresh updates; GitHub is the fallback.

Main notes overlay: drag the visible bottom-right resize handle.

V28: default 8pt text; automatic campaign window on recognized zones. Existing custom font settings retained.

V29: checks both route feeds, rejects older patches, and probes independent reference sources. Reference availability does not establish route accuracy or speed.
