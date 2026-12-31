# Paper Wall: blueprint

A local research workspace. Every source file is a column on one wall: cover on top, key points under it,
then clips (cropped parts of pages) that you draw and type over. Originals are NEVER modified, moved or renamed.

Runs on macOS and Linux: Python 3.10+ (stdlib only), poppler, Chrome or Chromium.
On Linux also ImageMagick for images and, optionally, LibreOffice. On macOS sips, textutil and qlmanage do those jobs.

## Files (owner)
- server.py, wall (launcher script), README.md, tests/ : BACKEND
- web/index.html, web/app.js, web/style.css : FRONTEND (vanilla JS, no build step, no CDN, works offline)
- data/ : runtime, created by server. state.json, cache/<id>/...

## Launcher
`./wall`            start server if not running, open http://127.0.0.1:8770/
`./wall add PATH..` add files, folders or symlinks (server running or not)
`./wall stop`       stop only our own server (pid file, verify it is ours)

## Sources and files
- A source is a file or a folder, either may be a symlink. Folders are scanned recursively, following symlinks,
  with cycle protection (visited realpaths). Skip hidden files, .DS_Store, broken links; no crash on unreadable ones.
- The same realpath reached twice appears once.
- Rescan at startup and every 5 s (stat only; hash only when new or changed), so dropped-in files just appear.
- Doc id: random/hash token, stable. Registry maps path -> id. Content changed at same path: same id, cache rebuilt,
  notes and clips kept. A new path whose content hash equals that of a now-missing doc takes over its id (rename/move).
  A missing file keeps its notes and clips, flagged missing:true.
- ANY file type is accepted. Everything is normalised to a paged PDF in cache when possible:
  - pdf: used as is. Encrypted/corrupt: status "error" with a readable message, still a column.
  - image (png jpg jpeg gif webp heic tiff bmp): one page, via sips to PNG.
  - docx doc rtf odt: textutil to html, then headless Chrome print to PDF.
  - md txt csv tsv json tex html code and other decodable text: escaped as plain text, headless Chrome to PDF.
    HTML is shown as text (textutil -convert txt), never executed.
  - pptx xlsx: text extracted from the zip XML with stdlib, to PDF the same way; cover from qlmanage.
  - anything else: cover from qlmanage thumbnail or none, pages 0, still gets notes.
  Generated print HTML must have a CSP blocking scripts and network. Use a temporary Chrome profile dir. Cap text at 2 MB.
- Subprocesses: argument lists, never a shell; guard file names starting with "-" (absolute paths); timeouts.

## Summaries (local model only: nothing leaves the Mac)
- Through ./ask (qwen3:8b through Ollama, ~15 tok/s, ~12k token input limit). One job at a time,
  background queue. Never block HTTP. If Ollama is down: summary.status "error" + message; retry on demand.
- Input: page-tagged text ("[p3] ..."), cut to fit: the opening pages plus the conclusion, references dropped.
- Output: tldr (one sentence, max 25 words) and 3-5 points {text (max 20 words), quote (short verbatim)}.
  Cover problem, method, result, limitation. Validate the JSON; retry once.
- The SERVER finds the page by searching for the quote in the page text (normalise whitespace, hyphenation, ligatures).
  Found: page = N, verified true. Not found: page null, verified false. Never trust a page number from the model.
- Regenerating replaces only points with origin "ai" and edited false and an empty note. Your text is never overwritten.

## State and safety
- data/state.json: atomic write (temp + fsync + rename), a lock, keep state.json.bak. Corrupt state: fall back to .bak,
  never silently start empty over it.
- Bind 127.0.0.1:8770 only. Reject Host other than 127.0.0.1:8770 / localhost:8770 (DNS rebinding). For every
  non-GET require JSON content type and an Origin that is absent or our own. No CORS headers. Body limit 20 MB.
  Static files only from web/, no traversal. Docs are addressed by id, never by path.

## API (JSON unless noted) - the contract, do not deviate
GET  /api/wall -> {rev, sources:[{path,kind:"file"|"folder",ok}], docs:[Doc]}   docs in saved order
Doc = {id, title, filename, path, ext, pages, status:"processing"|"ready"|"error", error, missing, hidden,
       summary:{status:"none"|"queued"|"running"|"ready"|"error", tldr, error},
       points:[Point], clips:[Clip]}
Point = {id, text, note, page|null, verified, origin:"ai"|"me", edited}
Clip = {id, page, rect:{x,y,w,h}, caption, ink:[Stroke], texts:[TextBox], w_px, h_px}
   rect is in fractions 0..1 of the page, origin top-left
Stroke = {color, width, points:[[x,y],...]}   x,y in 0..1 of the clip; width as a fraction of clip width
TextBox = {id, x, y, text, color, size}       size as a fraction of clip width
GET  /api/rev -> {rev}      rev increases on any change; the page polls it every 2 s
GET  /api/doc/ID/cover            PNG, about 480 px wide (404 if none)
GET  /api/doc/ID/page/N           PNG of page N (1-based), about 1400 px wide, rendered on demand and cached
GET  /api/doc/ID/page/N/thumb     PNG about 200 px wide
GET  /api/clip/CID/image          PNG crop, rendered at 300 dpi and cached. Never contains the ink.
GET  /api/doc/ID/file             the original (inline for pdf/images only, else attachment; nosniff)
GET  /api/search?q=               [{doc, page, snippet}] full text over all docs, max 50
POST   /api/sources {path}        add (expands ~); 400 with a readable message if missing
DELETE /api/sources {path}        stop watching; its docs become missing-from-wall, notes stay in state
POST   /api/order {ids:[...]}
PATCH  /api/doc/ID {title?, hidden?, pos?}      pos = {x,y,w} on the canvas, or null for the default place
POST   /api/doc/ID/summarize
POST   /api/doc/ID/points {text, note?, page?} -> Point
PATCH  /api/point/PID {text?, note?}      DELETE /api/point/PID
POST   /api/doc/ID/points/order {ids}
POST   /api/doc/ID/clips {page, rect} -> Clip
PATCH  /api/clip/CID {caption?, ink?, texts?}     DELETE /api/clip/CID
Errors: {error:"readable"} with a 4xx/5xx status. Image GETs send ETag; page adds ?v= only if it needs to.

## Interface
The sketch: covers in a row; under each cover its points as a short list; under those, a cropped piece of a page
with handwriting over it. Minimal UI: icons over words, no hint text; every icon button gets aria-label + title.
- Wall: columns about 300 px wide, side by side, horizontal scroll, all covers aligned on one row so every PDF is seen at once.
  A zoom control shrinks columns until all fit. Drag a cover to reorder.
- Under the cover: title, tldr, then points. Click a point: it expands to an editable note. Text editable in place.
  Page chip (p3) opens the reader there. verified false shows a subtle "unchecked" mark. "+" adds a point.
  Summary states (queued, running, error + retry) shown quietly.
- Clips below the points. Pen, highlighter, text, eraser, colours, undo; pointer events with pressure where available, so
  mouse, trackpad and stylus all work. Click enlarges a clip into a large editor. Caption line. Page chip back to the source.
- Reader: clicking a cover opens a side panel (wall stays visible) with page thumbnails and scrollable pages. Drag a box
  on a page = clip, it lands in that doc's column at once. Esc closes.
- Search box across all docs, results open the reader at the page. Add-source control: a path field.
- Autosave (debounced; flush on pagehide with fetch keepalive), small saved/failed indicator; keep unsaved edits and retry
  on failure. Polling must never overwrite a field being edited or a stroke in progress.
- Deleting a clip or point gives an undo toast. Any file-derived or model-derived text goes in with textContent, never innerHTML.
- Light and dark by system preference, keyboard focus visible, reduced motion respected.

## Canvas (2026-12-31, replaces the fixed row, zoom slider and drag-to-reorder above)
- The wall is a free canvas like Session Graph: drag the background or two-finger scroll to pan, pinch or cmd-scroll to zoom,
  buttons for 100%, fit everything and default arrangement (with undo).
- Drag a card by its cover, header or margin to place it anywhere. Cards never overlap: a dropped card takes the nearest free
  spot (dashed outline while dragging). A card that grows pushes the ones below it down; they return when it shrinks.
- Drag the right edge to change a card's width; neighbours on the right move along. Keyboard, on a focused cover:
  Alt+arrows move, Alt+Shift+left/right resize.
- Doc also has pos:{x,y,w}|null and cover:bool. The camera is per browser (localStorage).

## Workspace file (2026-12-31)
- workspace.py packs the wall into one zip and merges such a zip back in. Its header lists the contents.
- Merging is three-way and per item (point, clip, stroke, text box), against the newest download both walls know (data/exchanges).
  Two rewrites of one note are both kept. Edited beats deleted. The same file added on two machines becomes one document.
- A download this wall already contains is a backup: what is gone comes back, newer work stays.
- Documents that come in live in data/library; local originals are never written. data/state-before-restore.json is the wall before.
- Previews of non-PDFs travel along, because each system converts them differently and clips must line up.
- Everything in a zip is checked (shape, ids, hashes, space) before anything changes; members nobody names are ignored.
- POST /api/export {} -> {url}, GET url once; POST /api/import with the zip as body (application/zip) -> {files, added}.
