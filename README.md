# Material Icon Theme for OpenIDEA

File and folder icons for OpenIDEA, ported from
[Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) 5.40.0 (MIT).

**1256 icons** covering **1391 extensions**, **1952 file names** and **4649 folder names**.

## Install

### From the marketplace

Settings › Plugins › Marketplace → search **Material Icon Theme** → Install → **Apply**.

### From disk

1. `Ctrl+Alt+S` → **Settings › Plugins**
2. Gear ⚙ → **Install Plugin from Disk…**
3. Pick the `openidea-material-icon-theme` folder
4. Select **Material Icon Theme** in the icon theme list → **Apply**

Switch back with **Use Default Icons**, or in **Settings › Appearance › Appearance › File icon theme**.

### Development

Copy the folder to `<project>/.openidea/plugins/journeybyte.material-icon-theme/`, then **Reload Plugins**.

## Differences from the VS Code version

The theme is data only: no WebAssembly, no capabilities, no build step.

| VS Code feature | In this port | Why |
|---|---|---|
| `fileExtensions`, `fileNames`, `folderNames`, `patterns` | Kept | Supported by `iconThemes` |
| `folderNamesExpanded` (per-folder open icon) | Dropped | OpenIDEA only has one global `folderExpanded` icon; expanded folders show the generic open folder |
| `light` / `highContrast` blocks | Dropped | OpenIDEA light/dark variants live in `iconDefinitions` as `{ "light": …, "dark": … }` |
| `languageIds` | Dropped | Not part of the OpenIDEA icon theme format |
| `hidesExplorerArrows` | Dropped | No equivalent |
| `rootFolderNames` | Dropped (upstream file has none) | — |
| File names containing `/` | Dropped (204 entries) | OpenIDEA rejects keys with `/` |
| Folder names containing `/` | Dropped (25 entries) | Same |

`_dark` variants shipped by upstream as separate SVGs are kept as their own icon definitions, so both palettes render correctly.

## Layout

```text
plugin.toml              # journeybyte.material-icon-theme, contributes.iconThemes
icons/
  theme.json             # generated mapping (258 KiB)
  files/*.svg            # 1256 sanitised icons
  icon.svg, icon_dark.svg
tools/
  generate.py            # VS Code -> OpenIDEA conversion + SVG sanitiser
  validate.py            # replays the openidea-plugin check rules
```

## Regenerate

The converter reads the published `.vsix`, so no upstream toolchain is needed.

```sh
curl -L -o mat.vsix \
  "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/PKief/vsextensions/material-icon-theme/5.40.0/vspackage"
python -c "import gzip,zipfile,io,pathlib;b=gzip.decompress(pathlib.Path('mat.vsix').read_bytes());zipfile.ZipFile(io.BytesIO(b)).extractall('mat')"

python tools/generate.py --src mat/extension
python tools/validate.py
```

To move to a newer upstream release, bump `version` in `plugin.toml` and the `.vsix` URL.

## Sanitisation

Every SVG is rewritten with the same allow-list OpenIDEA applies at install time
(`crates/ide-host/src/plugins/icons.rs`): allowed elements and attributes only,
no scripts, event handlers, external references or entities, `url()` limited to
local `#fragment` targets, 64 KiB per icon. `tools/validate.py` re-runs the same
checks and reports any icon that would fail `openidea-plugin check`.

## Credits

Icons and mapping © [Material Extensions](https://github.com/material-extensions), MIT (see `LICENSE`).
OpenIDEA port by [journeybyte](https://github.com/journeybyte).
