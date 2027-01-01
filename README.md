# Video Factory

Turns a link to a web page into a short, captioned walkthrough video: smooth zooms, a moving cursor and captions. It can also open tabs, type in a new task and drag things around, with soft sounds to match. It runs on GitHub's servers, so there's nothing to install.

[![A 27-second walkthrough of a sample planning dashboard, made by this project](docs/walkthrough.gif)](https://youtu.be/SR44DIOgRCo)

The first video, a walkthrough of a [sample dashboard](https://conscious-scapula-0c6.notion.site/4394b0c399c981419e2ceb964e7a79fb) (all tasks in it are made up). [Watch it on YouTube](https://youtu.be/SR44DIOgRCo) or [download it](https://github.com/Nqile/video-factory/raw/main/docs/walkthrough.mp4).

## More videos

These are short clips without sound. Each link has the whole video, with sound.

### Small Business OS

[![A new task gets its date by itself, shows up on the calendar, and another task is dragged to a new day](docs/small-business-os.gif)](https://youtu.be/lKvU32O6Rxg)

A made-up design studio run from one page: adding a task, moving work around a calendar and a board, and end-of-day reports. [Watch the 45-second video on YouTube](https://youtu.be/lKvU32O6Rxg), [download it](https://github.com/Nqile/video-factory/raw/main/docs/small-business-os.mp4) or [open the page](https://conscious-scapula-0c6.notion.site/43b4b0c399c9817bbac9c20afbc523b7).

### Customer Service Coordinator OS

[![A visit is dragged to a later date on the calendar, and its late-equipment warning clears](docs/customer-service-coordinator.gif)](https://youtu.be/L96ob5BvKV8)

A made-up equipment installer serving two areas. It follows one late delivery from the first warning to the new date. [Watch the 41-second video on YouTube](https://youtu.be/L96ob5BvKV8), [download it](https://github.com/Nqile/video-factory/raw/main/docs/customer-service-coordinator.mp4) or [open the page](https://conscious-scapula-0c6.notion.site/4474b0c399c981f3ba0dfc990d872d2f).

### Remittance App Comparison

[![A comparison table of three money transfer services, then notes on their screenshots](docs/remittance-app-comparison.gif)](https://youtu.be/UObiWlv7xl4)

A research report on sending $500 to the Philippines with three services, using prices from December 30, 2026. [Watch the 32-second video on YouTube](https://youtu.be/UObiWlv7xl4), [download it](https://github.com/Nqile/video-factory/raw/main/docs/remittance-app-comparison.mp4) or [open the report](https://conscious-scapula-0c6.notion.site/4464b0c399c98198b0c3ff0ce40a7fbc).

### Founder Command Center

[![The evening report asks about the packaging, a decision comes with a recommendation, then the task is ticked off and leaves the list](docs/founder-command-center.gif)](https://youtu.be/b0jSg6ThXxw)

A made-up e-commerce founder's week on one page: calls in both time zones, late suppliers being chased, and decisions that only need a yes or no. [Watch the 45-second video on YouTube](https://youtu.be/b0jSg6ThXxw), [download it](https://github.com/Nqile/video-factory/raw/main/docs/founder-command-center.mp4) or [open the page](https://conscious-scapula-0c6.notion.site/43a4b0c399c98174a346ce5c730911e1).

### Life Dashboard Template

[![A project shows its progress, important dates count down, then a new idea is typed into the inbox](docs/life-dashboard-template.gif)](https://youtu.be/uwRO5T1E_Gg)

A planning page for people who are new to Notion, with a setup guide and made-up examples. [Watch the 30-second video on YouTube](https://youtu.be/uwRO5T1E_Gg), [download it](https://github.com/Nqile/video-factory/raw/main/docs/life-dashboard-template.mp4) or [open the page](https://conscious-scapula-0c6.notion.site/4484b0c399c98109aaa7ccae9af1274d).

The typing, ticking and dragging in these videos are acted out on a picture of the page ([more on that](#good-to-know)). The customer service, remittance and founder videos were filmed from saved copies of their pages.

## Why I made it

I build sample dashboards for job applications, and a short video shows them better than a link. The first video was edited with AI frame by frame, which was slow and used up most of a session.

I wanted something simpler: give it a link, get a good video back.

## Who did what

| | |
| --- | --- |
| **Elian** (me) | Set the goal and the requirements, turned down a first plan that needed too many tools, created the repository and the Gemini key, and limited the AI's access to this one repository |
| **Claude** | Wrote the code and the shot lists |
| **Gemini** | Watches each video and reports problems. It can also write the shot list |

I don't claim to have written the code. This project shows how I use AI to build a system: decide what's needed, set the limits, and check the result.

## How it works

```mermaid
flowchart TD
  A[Link or shot list] --> B[Capture the page]
  B --> C[Render the video]
  C --> S[Add sound]
  S --> D[Gemini reviews it]
  D -->|simple problem| C
  D -->|done| E[MP4 and report]
```

1. **Capture** (`factory/capture.py`) opens the page, reads its headings and text, acts out each step, and photographs it.
2. **Render** (`factory/render.py`) moves a camera over the photos and draws the cursor, captions, typing and dragging.
3. **Sound** (`factory/sound.py`) adds a soft click, key press, drag or whoosh at the moment each thing happens.
4. **Review** (`factory/gemini.py`) has Gemini watch and listen to the video. Simple problems, like small text or a caption that's too fast, are fixed and the video is rendered once more.

The steps are always the same, so this is an automated workflow with AI steps, not an AI agent.

## How to use it

### Set it up once

1. Fork this repository, then open the **Actions** tab and enable workflows.
2. Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
3. In your copy, go to **Settings > Secrets and variables > Actions > New repository secret**. Name it `GEMINI_API_KEY` and paste the key. Never put the key in a file.

### Option 1: just a link

1. Open **Actions > Make a video > Run workflow**.
2. Paste a public link and a short name. You can also say what the page is and who will watch.
3. Gemini writes the shot list, and the video is made from it.

### Option 2: your own shot list

This gives you control over every scene. Add a file to `shots/` on the `main` branch, and the video is made automatically.

If you use Claude, share the link and who will watch, and it can write this file for you. Its instructions are in [CLAUDE.md](CLAUDE.md).

### Get the video

It's saved on a branch called `video/<name>`, with still frames (`stills.jpg`) and a report of what Gemini said (`report.md`). Making it again under the same name replaces the old one.

## Writing a shot list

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
     "do": [{"tick": {"text": "Confirm dentist", "in": "Today"}, "then": "remove"}]}
  ]
}
```

### Pointing at things

| To point at | Write |
| --- | --- |
| The top of the page | `{"top": true}` |
| A section | `{"section": "Heading"}` |
| Just its heading | `{"section": "Heading", "heading": true}` |
| Some text | `{"text": "words", "in": "Heading"}` |
| The whole row or card it's in | add `"row": true` or `"item": true` |
| One column of its row | add `"column": "Date"` |
| Only its words, when the line is much wider | add `"words": true` |
| A view tab | `{"tab": "Board", "in": "Heading"}` |
| A day on a calendar | `{"day": "2026-12-23", "in": "Heading"}` |
| Anything else | `{"selector": "css"}` |
| Several things together | a list of these |

### Acting things out

Give a scene a `do` list. The steps happen in order, and each one can have its own `caption`.

| To | Write |
| --- | --- |
| Open a tab or toggle | `{"open": {"tab": "Board", "in": "Schedule"}}` |
| Tick something off | `{"tick": {"text": "Confirm dentist", "in": "Today"}, "then": "remove"}` |
| Add a task | `{"add": "Order flowers", "in": "Tomorrow", "fills": {"Date": "December 19, 2026"}}` |
| Drag to another day | `{"drag": {"text": "Photo shoot", "in": "Calendar"}, "to": {"day": "2026-12-23"}}` |
| Drag to another column | `{"drag": {"text": "Holiday email", "in": "Schedule"}, "to": {"column": "In progress"}}` |
| Outline something | `{"mark": {"text": "Holiday email", "in": "Schedule", "item": true}}` |
| Pause | `{"wait": 1}` |

- `fills` is what the other columns of a new task show. Add `"calendar": {"in": "Calendar", "day": "2026-12-19"}` to put it on a calendar too.
- `changes` is what a drag changes on the item, like `{"Jan 6": "Jan 14"}`.
- `open`, `drag` and `mark` can move the camera with their own `focus`.

Adding, dragging and view tabs were built for Notion pages. Everything else should work on other sites too.

### Options

**For the video:**

| Option | What it does |
| --- | --- |
| `as_of` | Films the page as if it were that date, which helps with pages that show due dates |
| `timezone` | The time zone for that date. It's `Asia/Manila` if you leave it out |
| `widths` | Makes columns wider in the video, so words aren't cut off: `{"Date": 160}` |
| `replace` | Swaps words in the video, like a company's name: `{"Acme": "Sample"}` |
| `auto_fix` | `false` keeps your timing and zoom, whatever Gemini says |
| `sound` | Effects and quiet music are on by default. `{"music": false}` keeps only the effects, and `false` makes the video silent |

To make the music or effects quieter or louder, use numbers: `{"music": 2, "effects": 0.5}` doubles the music and halves the effects. If `sound` is the only thing you change, the finished picture is kept and only the sound is made again.

**For each scene:** `seconds`, `zoom`, `highlight`, `cursor`, `pan_to`, and `caption_at: "top"`.

Five to seven scenes with captions under 48 characters works well. A tool with tabs, a calendar and a board needs up to nine. For full examples, see the shot lists for [the first video](shots/accountability-dashboard.json) and [a small business dashboard](shots/small-business-os.json), which uses most of the steps above.

## Good to know

- **Public pages only.** It can't sign in to anything.
- **Some sites check for bots.** If a "Just a moment..." page comes up instead of the real one, nothing is filmed and the last good video is kept. The code doesn't try to get past these checks.
- **Don't film private information.** The page's text or image and the finished video are sent to Gemini, and videos are saved in the repository.
- **Only `open` presses anything for real.** Use it for tabs and toggles, which just change the view.
- **Ticking, adding and dragging are staged.** They happen on a picture of the page and never change the real tool. That means a video can show anything, so only act out what the tool really does.
- **Every sound is made in code,** from sine waves and noise. There are no sound files or AI models, so there's nothing to license.
- **Gemini's score is only a guide.** It gave the first video 9/10, but a person should still watch every video before sending it.
- **Nothing updates by itself.** The Python packages and the checkout action are pinned to exact versions.

## Not built yet

- Joining a walkthrough to a recorded intro
- A voice-over

## Files

| Path | What it is |
| --- | --- |
| `.github/workflows/make-video.yml` | The automation that runs everything |
| `factory/` | The code for capturing, rendering, sound and reviewing |
| `shots/` | Shot lists, one per video |
| `docs/` | The sample videos for this page |
| `CLAUDE.md` | Instructions for Claude |

Caption font: Inter (SIL Open Font License).

Making the sounds in code was inspired by [product-demo-video](https://github.com/amrtawfik160/product-demo-video), and the loudness limits by [ai-motion-studio](https://github.com/gmidave/ai-motion-studio).
