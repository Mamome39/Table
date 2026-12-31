# Paper Wall

A research desk in the browser. Every document is a card on a free canvas: cover, key points, your notes, and clips
cut out of its pages that you can draw and write on. Everything runs on your own machine.

## Install

| | macOS | Debian / Ubuntu |
|---|---|---|
| Needed | `brew install poppler`, Google Chrome | `sudo apt install python3 poppler-utils imagemagick` and Chrome or Chromium |
| Better Word previews | built in | `sudo apt install libreoffice-writer` |
| Summaries (optional) | [Ollama](https://ollama.com), then `ollama pull qwen3:8b` | the same |

Python 3.10 or newer, nothing from pip.

Download or clone this repository, then in its folder:

    ./wall                  # start and open http://127.0.0.1:8770/
    ./wall add PATH...      # show files, folders or symlinks; folders are watched
    ./wall stop

Your files are only ever read. Notes, clips and layout live in `data/`, which git ignores.

## Taking your workspace with you

The **download** button saves the whole workspace as one zip: the documents, their cards and places, notes, clips, ink and summaries.
On another machine, click **restore** and pick that zip, or drop it on the wall. That machine needs none of your folders.

- Restoring never wipes a wall. Work from both sides is combined, so you can carry the zip back and forth. If both rewrote the
  same note, both versions are kept.
- An older download brings back what has been deleted since, and leaves newer work in place.
- If a document itself was changed on both machines, the wall you restore onto keeps its own version.
- The zip has no passwords, accounts or folder paths in it, but it does hold your documents and notes: share it accordingly.
- From a terminal: `./wall export [FILE]` and `./wall import FILE`.

## Using it

Drag the background or scroll to pan, pinch or Ctrl/Cmd+scroll to zoom. Drag a card by its cover to place it, by its right edge
to change its width; cards never overlap. Click a cover to read, then drag a box on a page to clip it. Click a clip to draw or type on it.

Summaries come from a small local model: check them. A page number on a point means its quote was found there, not that the point is right.

Overrides: `PAPER_WALL_DATA`, `PAPER_WALL_PORT`, `PAPER_WALL_CHROME`, `PAPER_WALL_ASK`, `LOCAL_LLM_MODEL`. Tests: `tests/run`.
