# video-factory

Turns a link to a tool into a short walkthrough video: smooth zooms, cursor, captions and a staged click. Runs on GitHub's servers.

## Make a video

**With Claude:** share a public link and who will watch. Claude adds a shot list to `shots/`, and the video is made automatically.

**Without Claude:** open **Actions > Make a video > Run workflow**, paste the link and a short name. Gemini writes the shot list.

The finished MP4 is on a branch called `video/<name>`, with stills and a report of what Gemini said.

## How it works

1. `factory/capture.py` opens the page, reads its headings and text, and photographs it.
2. `factory/render.py` moves a camera over the photos and draws the cursor, captions and click.
3. `factory/gemini.py` has Gemini watch the video. Simple problems are fixed and it is rendered once more.

## Shot list

```json
{
  "name": "my-tool",
  "url": "https://...",
  "audience": "an online coach hiring an assistant",
  "as_of": "2026-12-17T09:00",
  "scenes": [
    {"caption": "Your whole day, in one place", "focus": {"top": true}},
    {"caption": "Today: what's due", "focus": {"section": "Today"}, "zoom": 1.2,
     "highlight": {"text": "Finish presentation", "in": "Today", "row": true}},
    {"caption": "Tick it, and it's gone", "focus": {"section": "Today"},
     "click": {"target": {"text": "Confirm dentist", "in": "Today"}, "then": "remove"}}
  ]
}
```

Point at things with `{"section": "Heading"}`, `{"text": "words", "in": "Heading"}`, `{"selector": "css"}`, or a list of these to frame them together.
Optional per scene: `seconds`, `zoom`, `highlight`, `cursor`, `pan_to`, `caption_at: "top"`.

Clicks are staged on a picture of the page and never change the real tool. `"effect": "real"` presses a button or toggle on the public page instead.

Everything is pinned to exact versions, so nothing updates by itself. Caption font: Inter (SIL Open Font License).
