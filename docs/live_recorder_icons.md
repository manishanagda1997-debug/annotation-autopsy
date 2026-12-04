# Live recorder icons

The Recorder_Extension uses the ghost drawing of `src/annotation_autopsy/app/web/static/ghost.svg` as its icon. Chrome needs PNG files at four sizes. The four files are committed in `extension/live-recorder/icons/`:

- `icon-16.png`
- `icon-32.png`
- `icon-48.png`
- `icon-128.png`

The files are square, RGBA PNG with a transparent background. They carry no Kiro or other brand artwork. The generation step is a one-time manual step. It is not part of the app, of any script the app runs, or of any test, and it adds no Python dependency to `requirements.txt` or `requirements-lock.txt`.

## Source

| Item | Value |
|---|---|
| Source file | `src/annotation_autopsy/app/web/static/ghost.svg` |
| SHA-256 of the source file | `8a0f015cc53c008729ebe709666d6f2148cb2fc75a36f6845126cfa48e129187` |
| Repository commit at generation (`main`) | `cb2127a87f022b7864782f1a1b1ef503df92eae8` |

The commit is the branch head read from `.git/refs/heads/main` when the files were generated. It is not necessarily the commit that last changed `ghost.svg`, because Git was not run. The SHA-256 identifies the exact drawing used. Compare it with the current hash of the SVG to see whether the icons are out of date.

## Option 1: the one-time command (needs `cairosvg`)

Install `cairosvg` in a throwaway environment, not in the project `.venv`. Then run from the project root:

```
python -c "import cairosvg; [cairosvg.svg2png(url='src/annotation_autopsy/app/web/static/ghost.svg', write_to=f'extension/live-recorder/icons/icon-{s}.png', output_width=s, output_height=s) for s in (16,32,48,128)]"
```

## Option 2: no-dependency browser alternative

This path needs only Chrome, which the owner already has. For each size `S` in 16, 32, 48 and 128, create a temporary HTML file outside the project folder:

```
<!doctype html><html><body style="margin:0;background:transparent"><img src="file:///PATH/TO/ghost.svg" width="S" height="S" style="display:block"></body></html>
```

Then run Chrome headless with a transparent background:

```
chrome.exe --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000 --window-size=S,S --force-device-scale-factor=1 --screenshot=extension\live-recorder\icons\icon-S.png file:///PATH/TO/icon.html
```

The committed files were produced with this option on Windows with Google Chrome. Delete the temporary HTML files afterwards.

## Check

`tests/extension/test_icons.py` checks that the four files exist, are valid PNG and are square at the required sizes. It does not regenerate them from the SVG.
