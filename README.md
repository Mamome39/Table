# Paper Wall

A research desk in the browser. Every document is a card on a free canvas: cover, key points, your notes, and clips
cut out of its pages that you can draw and write on. Everything runs on your own machine.

## Install

| | macOS | Debian / Ubuntu |
|---|---|---|
| Needed | `brew install poppler`, Google Chrome | `sudo apt install python3 git poppler-utils imagemagick` and Chrome or Chromium |
| Better Word previews | built in | `sudo apt install libreoffice-writer` |
| Summaries (optional) | [Ollama](https://ollama.com), then `ollama pull qwen3:8b` | the same |

Python 3.10 or newer, nothing from pip.

    git clone https://github.com/Mamome39/Table.git paper-wall
    cd paper-wall
    ./wall                  # start and open http://127.0.0.1:8770/
    ./wall add PATH...      # show files, folders or symlinks; folders are watched
    ./wall stop

Your files are only ever read. Notes, clips and layout live in `data/`, which git ignores.

## The same workspace on several machines

Make an empty **private** repository (not this one), then on each machine:

    ./wall sync git@github.com:YOU/my-wall.git

From then on it syncs by itself: about 15 seconds after a change, and every 2 minutes to pick up changes from elsewhere.
The cloud button shows the state and syncs now when clicked; `./wall sync` does the same, `./wall sync off` disconnects.

- The documents travel too, along with cards, notes, clips, ink and summaries. The other machine needs no copy of your folders.
- You can work offline on both. Changes are merged item by item; if both rewrote the same note, both versions are kept.
- A file changed on both machines between two syncs: the version of the machine that syncs last is shown, the other stays in the git history.
- Files over 95 MB are not sent (GitHub refuses them). Each machine needs its own git access to the private repository.
- Public GitHub repositories are refused. On other hosts, check the visibility yourself.

## Using it

Drag the background or scroll to pan, pinch or Ctrl/Cmd+scroll to zoom. Drag a card by its cover to place it, by its right edge
to change its width; cards never overlap. Click a cover to read, then drag a box on a page to clip it. Click a clip to draw or type on it.

Summaries come from a small local model: check them. A page number on a point means its quote was found there, not that the point is right.

Overrides: `PAPER_WALL_DATA`, `PAPER_WALL_PORT`, `PAPER_WALL_CHROME`, `PAPER_WALL_ASK`, `LOCAL_LLM_MODEL`. Tests: `tests/run`.
