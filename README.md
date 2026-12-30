# ScrolleR Studio

Desktop editor for building photo collages and carousels for social media (side-by-side pages that scroll).

Videos can go on the canvas too: a page that contains a video is exported as an MP4
(H.264 + AAC, 30 fps), with the rest of the page around it. Each video can be trimmed,
muted and given a cover frame; shorter videos on the same page loop until the longest one ends.
A video always stays inside one page (it cannot straddle two).
In the carousel preview (F5) the videos of the page in view play by themselves and loop, exactly as in the
exported MP4: they start muted, with buttons to pause (Space) and to turn the sound on (the choice is remembered).

Videos can have **subtitles**, written by hand (no automatic transcription): select a video and choose
**Subtitles…**. Write or paste the whole text, one phrase per line (pasted text is split into short phrases, at most
two balanced lines on screen), while the video plays with its sound (Ctrl+Space, even while typing; also at 0.75× or
0.5×). The timing is set automatically from the audio: the phrases are spread over the stretches of speech in
proportion to their length, with the cuts on the pauses. A timeline with the waveform lets you drag the phrase edges
to fix them; a phrase fixed by hand stays put and the others rearrange around it. Each phrase can have a
hand-written translation, drawn smaller under it.
Subtitles are moved and styled like a text (default: bold white with a soft shadow, yellow italic translation, in the
reel safe zone), change frame by frame in the exported MP4, and can be imported or exported as `.srt` files.

A new project is either a **carousel** (one or more pages; videos up to 60 s, the limit of an Instagram carousel
slide) or a **reel** (a single page, 9:16 suggested; videos up to 5 minutes): in **File → New project** the page
formats are grouped by type, so one click picks both. In a reel, the Guides switch also
shows the safe zone that Instagram's interface does not cover. A project can be converted later from the File menu.

At launch a **start window** asks what to work on: recent projects with a thumbnail of their first page (one click
opens them), **Open project…**, and the same formats as File → New project. Closing it without a choice leaves an
empty carousel. It does not appear when the app is opened by double-clicking a project or after recovering unsaved
work. Thumbnails are kept in the app's data folder (`miniature`), not in the `.scrlproj` file: they are written
when a project is saved or opened (at most once a minute while autosaving).

Once a project has a file, **autosave** writes it back to its `.scrlproj` a few seconds after the last change (never
in the middle of a drag or while a dialog is open), and closing or switching project saves the last changes without
asking. It is on by default and can be turned off in **File → Autosave** (*Salvataggio automatico*). A project that
was never saved is not written anywhere on its own: it is covered by the recovery copy, written every minute to the
app's data folder (one copy per open window) and offered at the next launch after an unexpected close. A project file
that is damaged, or whose opening is cancelled, leaves the open project as it was. The status bar shows whether the
project is saved, waiting to be saved or has unsaved changes, and turns red if an autosave fails (the file is written
to a temporary file first and then swapped, so a failed save never damages the project).

Everything about exporting is in one **Export** window (Ctrl+E, or the Export button): **Separate pages** (click the
thumbnails to choose which) or **Whole collage** (all pages in a single image), PNG or JPG (with its quality),
standard (1×) or high definition (2×), the file name and the folder. The choices are remembered for the next time,
and right-clicking a page → *Export page N* opens the same window with only that page chosen.

Photos can be cut out by hand: in the crop window, **Shape** mode lets you click points around the subject
(or drag to draw freehand) and everything outside becomes transparent, with a soft edge. The cut-out keeps the
original photo untouched, can be edited again at any time, and makes the photo's border and shadow follow the
subject like a sticker. **Save shape as PNG** writes the subject alone, at full resolution, with a transparent background.

Every page has its own photos and its own **layout**: Grid, Mosaic, **Justified** (full-width rows that keep each
photo's real proportions), **Tree** (the page split in two, then each half again, until every photo has a box close
to its own shape; the *Golden* style turns it into a golden-ratio spiral), **Bento** (boxes of different sizes on a
grid: big, wide, tall and small), Rows, Columns, Polaroid, Film strip and **Cover** (one photo alone, edge to edge;
the page's other photos move to the next page). Click a page to make it the current one (it is outlined): the
**Page** panel on the left changes only that page (layout, style, spacing, margin, straddle with the next page,
clear the page), and **Apply to all** gives its settings to every page that is not locked. Photos stay on their page
until you drag them to another one. The sections of the left panel open and close with a click on their title.
Under **Whole project**, Straddle (one run of photos flowing across all the pages) and
**Stair** (overlapping photos stepping down diagonally, the last one of each page spilling into the next) span every
page (switch them off and every photo goes back to the page it was on), and **Redistribute** splits all the photos
again among the pages, in equal parts or N per page.
The **Background** (solid, gradient or blurred photo) also belongs to the current page (*Background* in the Page
panel, or right-click the page), with *Apply to all pages*.

Pages are managed right on the canvas. Under every seam there is a **+**, which adds a page there, and just below
it a **chain**, which joins the two pages "straddled" (each page keeps its own photos and layout, and the photos
along the edge reach into the next page) or splits them again (a + also sits under the outer edge of the
first and last page); in the grid view both sit in the gap between pages. Next to the label of the current page, and
of the page under the mouse, small buttons move it left or right, duplicate it, lock it or delete it (no
confirmation: Ctrl+Z brings it back). The last one opens the page's **note**, a reminder such as "add that photo" or
"fix the colours": it stays visible on pages that have one, hovering it shows the text, and notes are saved in the
project but never exported. Hovering any of these buttons explains it at once. Clicking a page, or its
label, makes it the current one; it is outlined a few pixels outside its edge.

*View > Mostra fluidità (fps)* shows a frame counter above the canvas: frames per second and time per frame of the
last pan or zoom, handy to see how a heavy project runs on your computer.

Selecting photos, texts or shapes shows a small **bar** next to them, outside the page when it fits: rotate 90°,
straighten, bring to front, send to back, crop or cut out, free photo, **Swap** (with two photos selected), lock,
duplicate and delete. *Undo*, *Redo*, *Text* and *Shape* are in the top bar, *Shuffle* in the Page panel; the
right-click menu keeps
the less frequent actions (flip, reset framing, copy and paste style, move to another page) and everything is also in
the Edit, Insert and Pages menus.

The **Properties** panel on the right appears only while something is selected and disappears when nothing is; the
pages stay still on screen, and if the selected item would end up under the panel the view scrolls just enough to
show it. The panel is as tall as the open tab, so it scrolls only when that tab needs it. Every slider's value can
also be typed: click the number, type, press Enter. Colour sliders stay smooth while dragged (the preview is worked out
on a small copy of the photo and redone at full quality on release). In the Colour and Style tabs, **Apply to…**
copies the settings to the photos of the same page or to every photo in the project, colour and style separately.
Every colour (texts, outlines, labels, shapes, photo borders, backgrounds) is chosen in the same **colour window**: a
wheel with the hue on the ring and vividness and lightness in the square, three sliders with − and + for the smallest
possible change (hold *Shift* while dragging to go ten times slower), an eyedropper that picks from anywhere on the
screen with a magnifier, the hex code, red, green and blue values, and opacity where it applies. The page shows each
colour while you try it, *Cancel* puts the old one back, and undo only records the colour you confirm. Choosing the
colour of an outline or border that is still at zero turns it on, so you see it at once. The star saves a
colour to your **favourites**, which stay for every project even after closing the app; below them are the quick
colours and those already used in the project.
A selected video gets an extra **Video** tab: a strip of its frames where you drag the edges to trim it and click
a frame to make it the cover (the still shown before the video plays), plus audio and subtitles. The Colour tab
works on videos too: the adjustments apply to every frame on the canvas, in playback and in the exported MP4
(auto levels and contrast are worked out once on the cover frame, so they do not flicker from frame to frame).

The library can follow a **folder**: *Folder…* next to *Add photos* links one, the library shows all its photos and
videos (not those in subfolders) in the order they arrived, and files added to the folder later appear by themselves,
in the library only. The link is saved with the project.

**AI assistant (experimental).** An AI assistant on your computer, such as Claude Desktop or Claude Code, can work inside the
project you have open: look at the photos, choose and arrange them, write texts, change backgrounds, trim videos, add
subtitles, copy the style of another project and export. *File → Assistente AI → Come funziona e come si collega…* is a
short illustrated guide that connects it (once) and gives requests to copy. The link is off every time the app starts;
you turn it on, and you choose the folders it may take photos from and export to. Each of its requests is one undo step,
locked items stay untouched and exported files are never overwritten. The photos and texts it looks at are sent to the
assistant's own service. It uses the Model Context Protocol over a local channel, with no network port
([details, in Italian](docs/assistente-ai.md)).

## Download

Open the [latest release](https://github.com/Michelo1927/ScrolleR-Studio/releases/latest) and, under **Assets**, download:

- **Windows:** `ScrolleR-Studio-Setup-<version>.exe` and run it.
  If Windows shows a warning, click "More info" → "Run anyway".
- **Mac** (Apple Silicon, macOS 11 or later): `ScrolleR-Studio-<version>-mac.dmg`, open it and drag
  ScrolleR Studio into Applications. The app is not signed by Apple, so the first time macOS blocks it:
  open **System Settings → Privacy & Security** and click **Open Anyway**.

## Mobile app (Android)

ScrolleR Studio Mobile is the phone version, built with Flutter in [`mobile/`](mobile/). It uses the same
`.scrlproj` project format as the desktop app, so a project made on either one opens on the other
(**Share project** on the phone writes a `.zip` the desktop opens; the desktop's "Collect project" zip opens on the phone).

- One page at a time, tools that rise from the bottom; photos from the gallery are linked, never copied or deleted.
- Common commands have their own button (swap two photos in two taps, delete, select more, paste, history); press and hold
  is only a shortcut. **Reorder pages** shows every page in a grid: hold and drag to move one.
- Layouts, photo tools, texts and shapes, videos, page and carousel actions, export to PNG / JPG / MP4: the same
  results as the desktop app.
- Shape cut-out on the phone too: in **Crop → Shape** you draw around the subject with your finger (a magnifier shows
  what your finger covers, two fingers zoom in); **Save PNG** puts the subject alone in the gallery, with a transparent
  background (read from the original at up to 4096 px on the long side).
- Accessible: labels for screen readers (TalkBack) on every command, AA contrast, text that follows the system size up to 1.3×,
  and it respects "remove animations". **Settings → Gestures** explains the gestures.
- No ads, no tracking, no accounts. The network is only used to look for a new version once a day (it can be turned off in
  Settings). Unexpected errors go to a local log that is only shared if you choose to.

**Download:** on the [Releases](https://github.com/Michelo1927/ScrolleR-Studio/releases) page, pick the release tagged
`mobile-v<version>` ("ScrolleR Studio Mobile <version>") and install `ScrolleR-Studio-Mobile-<version>.apk`.
Mobile releases are never marked as "latest", so the **latest release** above stays the desktop one and the desktop app's
update check is not affected; the mobile app only looks at `mobile-v*` tags. An iPhone version is not available yet.

```
cd mobile/app
flutter pub get
flutter run
```

Checks before a commit: `flutter analyze --fatal-infos` and `flutter test` in `mobile/app` (plus `dart analyze` and
`dart test` in `mobile/packages/scrl_engine`). The app icon is drawn from the desktop logo:
`python mobile/tools/genera_icona.py`. Mobile releases use their own workflow, `.github/workflows/mobile.yml`, which runs only on `mobile-v*`
tags; write the release notes (in Italian) in `release-notes/mobile-v<version>.md` before tagging. The full plan is in
[`docs/piano-app-mobile.md`](docs/piano-app-mobile.md).

## Running from source

```
pip install -r requirements.txt
python main.py        # or: python -m scrollr
```

## Windows app (exe and installer)

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pillow-heif pyinstaller
.venv\Scripts\python packaging\build.py
```

- `dist\ScrolleR Studio\ScrolleR Studio.exe`: the ready-to-run app, no Python needed.
- `dist\ScrolleR-Studio-Setup-<version>.exe`: the installer (Start menu, desktop icon, double-click to open `.scrlproj` files).
  Requires Inno Setup 6 (`winget install JRSoftware.InnoSetup`); with `--no-setup` only the folder is built.

## Mac app (.app and .dmg)

On a Mac the same script builds `dist/ScrolleR Studio.app` and `dist/ScrolleR-Studio-<version>-mac.dmg`:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pillow-heif pyinstaller
.venv/bin/python packaging/build.py
```

## Releases (GitHub Actions)

`.github/workflows/build.yml` builds both versions on GitHub's Windows and Mac machines:

- push a tag like `v1.1.0` → the release is created with the Windows installer and the Mac `.dmg` attached;
- **Actions → Build → Run workflow** → test build only; the files are downloadable from the run page.

Before tagging, set the same version in `__version__` (`scrollr/__init__.py`) and write the release notes
(in Italian) in `release-notes/v<version>.md`: the release is titled "ScrolleR Studio <version>" and uses that
file as its description, which the app also shows in its new-version notice.
Do not change the `AppId` in `packaging/scrl_studio.iss`: Windows updates rely on it.

## Structure

```
main.py                 quick launcher (F5 in VS Code); `main.py mcp` starts the link for AI assistants
mcp_server.py           MCP server: passes an AI assistant's requests to the open app
.github/workflows/      automatic Windows + Mac builds and releases
packaging/              app build (PyInstaller; Inno Setup installer on Windows, .dmg on Mac)
mobile/                 Flutter app for Android (and iOS): app/ (UI), packages/scrl_engine (pure-Dart engine),
                        packages/scrl_video (video plugin), tools/ (reference data and icon generated from the desktop)
scrollr/
  __main__.py           creates the QApplication and the window, opens double-clicked projects
  config.py             supported extensions, project format, optional HEIC
  crashlog.py           error log (errori.log in the app data folder) and error notice instead of a crash
  keys.py               shortcut texts per platform (Ctrl on Windows, ⌘ on Mac)
  theme.py              palette, fonts, QSS stylesheet, Fusion style
  icons.py              code-drawn icons, thumbnails, badges
  shapes.py             graphic shapes: list and geometry (used by the canvas and the icons)
  imaging.py            photo loading (EXIF, ICC → sRGB), color adjustments, cache
  video.py              videos with PyAV: info, frames, audio, MP4 writing
  video_timeline.py     strip of a video's frames in the Video tab: trim handles and cover frame
  widgets.py            ToggleSwitch, DropZone, library delegate, the bar that follows the selection
  dialogs.py            new project formats, carousel preview, page order, Export window, background dialog
  color_dialog.py       colour window: wheel, eyedropper, hex code, favourites, colours used in the project
  assistant_link.py     command and settings that connect Claude to the app
  assistant_dialog.py   illustrated guide to connecting and using an AI assistant
  start_dialog.py       start window at launch: recent projects with thumbnails, new project, open project
  crop_dialog.py        "Crop photo" window: crop area with handles and aspect ratios, or a hand-drawn cut-out shape
  captions.py           subtitles without Qt: phrases, splitting the text, balanced lines, .srt, pauses, auto timing
  caption_dialog.py     "Subtitles" window: player with sound, full text, phrase list, timeline
  cutout.py             cut-out shapes: masks with a soft edge, tight crop, point simplification
  canvas/
    photo_item.py       photos on the canvas (crop, cut-out, inner zoom, borders, sticker outline, snapping)
    video_item.py       videos on the canvas: a photo item with trim, cover frame, colours, mute and playback
    text_item.py        text boxes
    caption_item.py     subtitles of a video: a text item whose phrase changes with the video's time
    shape_item.py       shapes, lines and arrows (resize handles, rotate handle, endpoints)
    snap.py             magnetic snapping shared by photos and shapes
    scene.py            pages, background, guides, page buttons drawn on the canvas (+, move, lock, note, chain…)
    view.py             zoom, pan, scroll bars, file drag & drop
    page_grid.py        pages shown as a grid (one view per page of the same canvas, + and chain in the gaps)
  window/
    main_window.py      MainWindow: state, canvas format, drag & drop
    ui.py, panels.py    UI construction
    library.py          photo library, linked folder
    layouts.py          automatic layouts (grid, mosaic, justified, tree, bento, polaroid, film strip, cover, straddle,
                        stair…), per-page settings and the Page panel
    inspector.py        editing selected items, align and distribute
    text.py, pages.py   carousel texts and pages
    colors.py           choosing a colour with the live preview, saved favourites, colours used in the project
    shapes.py           inserting shapes and editing their fill, border and opacity
    history.py          undo / redo
    project.py          save / open, recent files and their thumbnails, start window, autosave
    missing.py          missing photos: placeholders, relinking, collect project into a folder
    export.py           high-resolution export; pages with a video become MP4 files
    video_page.py       a page with videos drawn one frame at a time (MP4 export and preview)
    video.py            Video tab of the inspector, playback, keeping videos inside one page
    captions.py         subtitles: blocks on the canvas, their properties, the Subtitles window, .srt files
    assistant.py        AI assistant: local channel, reading the project, layouts, texts, pages, photos, shapes
    assistant_files.py  … new project, photos from a folder, page notes, export
    assistant_video.py  … watching and trimming videos, subtitles
    assistant_model.py  … copying the style of another project
    updates.py          new-version notice (checks the latest GitHub release)
```

`MainWindow` is composed of mixins, one per area: each method lives in the file for its feature,
but they all share the same `self`.

## License

[MIT](LICENSE)
