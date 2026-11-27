# Default Nobita animation

`sprites-clean.png` is the selected runtime artwork: a transparent 4×4 atlas, generated with
the built-in image_gen tool and then edited for edge cleanup.
The exact generation and edit prompts are in `generation-prompts.txt`.

Rows, top to bottom: idle/blink/wave, four walking poses, happy reaction, disappointed reaction.
Columns are sequential frames. The renderer uses proportional grid boundaries, so dimensions
need not divide evenly by four. The character faces right and is mirrored while leaving.

Run `.venv/Scripts/python.exe scripts/embed_characters.py` after replacing artwork. The script
compiles `assets/characters/characters.qrc` into `companion/character/resources_rc.py`; this generated
module is included in the app. Runtime loads `:/characters/nobita.png` from the embedded resource,
not from this folder. The Windows build runs the embedding step automatically.

This default is shared built-in artwork. User-uploaded images continue to use the private
account-owned Storage bucket and disposable local cache from migration 007. No new database
migration is needed for the built-in animation.
