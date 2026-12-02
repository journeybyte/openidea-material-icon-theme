# Material Icon Theme for OpenIDEA

File and folder icons for OpenIDEA, ported from
[Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) 5.40.0 (MIT).

**1256 icons** covering **1440 extensions**, **1952 file names**, **4649 folder names**
and **245 pattern rules** (path-based names, test folders, env/compose families).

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
| `fileExtensions`, `fileNames`, `folderNames` | Kept | Supported by `iconThemes` |
| File/folder names containing `/` (229 entries) | Converted to `patterns` with `path: true` | OpenIDEA rejects keys with `/` but matches whole paths with a regex. A basename with no dot (`.github/workflows`, `.config/releaserc`) is written with `[.]` so the bucketed matcher can actually reach it — see *Pattern matching is bucketed* |
| `folderNamesExpanded` (per-folder open icon) | Dropped | OpenIDEA draws the open state from `folderOpen` (plus `openIcon` on folder patterns); a per-name copy would need 4649 extra rules |
| `light` block | Converted to `{ "light": …, "dark": … }` variants (54 icons) | OpenIDEA expresses light/dark variants inside `iconDefinitions` |
| `highContrast` | Dropped | No equivalent |
| `languageIds` | Dropped | Not part of the OpenIDEA icon theme format |
| `hidesExplorerArrows` | Dropped | No equivalent |
| `rootFolderNames` | Dropped (upstream file has none) | — |

`_light` ids stay as their own definitions too, so upstream ids keep resolving.

Beyond upstream, `tools/extra.json` adds what the VS Code theme never needed:

- **file types**: uni-app (`.uvue`, `.nvue`), WeChat/Alipay mini programs (`.wxml`, `.wxss`, `.acss`), HarmonyOS (`.ets`), source maps, `.oiplugin` and a handful of missing languages;
- **patterns**: arbitrary `.env.*`, `docker-compose.*.ya?ml`, `.github/workflows/*.yml`, `.min.js`, `tsconfig.*.json`, `__tests__` / `mocks` / `migrations` folders;
- **settings page**: show/hide file icons, folder icons and hollow folders.

Patterns are plain regular expressions evaluated **before** exact names and extensions. Order matters in two ways:

1. Within `patterns`, the first match wins. Rules from `tools/extra.json` are emitted before the derived ones.
2. Because patterns are consulted first, **a pattern beats a `fileNames` entry**. That is why the generic `.env.*` rule is preceded by an explicit `.env.sentry-build-plugin` rule: upstream maps that one to `sentry`, not to the generic `tune`.

### Pattern matching is bucketed

OpenIDEA does not test every pattern against every name (`src/ui/patternIndex.ts`). Each pattern is filed into an extension bucket derived from the last top-level `\.` in its source, and `find()` only looks that bucket up by the name's own extension. A subject whose basename has no dot — `.github/workflows`, `.config/releaserc` — would be filed under `workflows` / `releaserc` and never tested, so its icon would silently disappear.

`generate.py` writes the leading dot as `[.]` for exactly those cases, which keeps it out of the scan and drops the pattern into the always-consulted generic bucket. `tools/test_matching.py` replays the real bucketing (buckets, ordering, `openIcon`, `folderOpen`) and fails on any pattern that can never fire.

OpenIDEA runs patterns through a bounded matcher, and it is stricter than JavaScript:

- a `*` or `+` applied to a group — `(…)*`, `(…)+` — is refused outright, which is why `.env` is written as two rules (`\.env$` and `\.env\.[\w.-]*$`) instead of one repeated suffix;
- lookaround, inline flags, `\A`/`\z`, `\p{…}` and POSIX classes are refused;
- a pattern with too many ways to match a single name is rejected as "too complex" (for example `^.*.*.*x$` or `x{0,40}`).

`tools/generate.py` replays that cost check and refuses to build if a hand-written rule in `extra.json` would be rejected — unknown icon names and unusable patterns both fail with a non-zero exit.

## Layout

```text
plugin.toml              # journeybyte.material-icon-theme, contributes.iconThemes
icons/
  theme.json             # generated mapping
  files/*.svg            # 1256 sanitised icons
  icon.svg, icon_dark.svg
tools/
  generate.py            # VS Code -> OpenIDEA conversion + SVG sanitiser
  extra.json             # hand-maintained file types, patterns and settings page
  validate.py            # replays the openidea-plugin check rules
  test_matching.py       # replays the IDE's bucketed matcher
  pack.py                # builds the signed .oiplugin package
```

## Regenerate

The converter reads the published `.vsix`, so no upstream toolchain is needed.

```sh
curl -L -o mat.vsix \
  "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/PKief/vsextensions/material-icon-theme/5.40.0/vspackage"
python -c "import gzip,zipfile,io,pathlib;b=gzip.decompress(pathlib.Path('mat.vsix').read_bytes());zipfile.ZipFile(io.BytesIO(b)).extractall('mat')"

python tools/generate.py --src mat/extension
python tools/validate.py
python tools/pack.py            # build/journeybyte.material-icon-theme-<version>.oiplugin
```

`generate.py` reads upstream unchanged and layers `tools/extra.json` on top, so upstream
updates never clobber the additions. To move to a newer upstream release, bump `version`
in `plugin.toml` and the `.vsix` URL.

## Sanitisation

Every SVG is rewritten with the same allow-list OpenIDEA applies at install time
(`crates/ide-host/src/plugins/icons.rs`): allowed elements and attributes only,
no scripts, event handlers, external references or entities, `url()` limited to
local `#fragment` targets, 64 KiB per icon. Duplicate attributes and a bare `&`
in text are refused, matching the XML reader the IDE uses.

Attributes that exist upstream but have no place in the target format are dropped
and reported at the end of a run rather than silently disappearing — currently
`paint-order`, `image-rendering` and `text-rendering`.

`tools/validate.py` re-runs those checks plus the manifest rules (icon id syntax,
reference integrity, mapping limits, pattern validity, 16 KiB plugin icons) and
exits non-zero on anything OpenIDEA would refuse. **Known gap:** it re-implements
the checker rather than calling it, so `openidea-plugin check <package>` on the
finished `.oiplugin` remains the final gate.

## Credits

Icons and mapping © [Material Extensions](https://github.com/material-extensions), MIT (see `LICENSE`).
OpenIDEA port by [journeybyte](https://github.com/journeybyte).
