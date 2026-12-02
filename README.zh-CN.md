# Material Icon Theme（OpenIDEA 移植版）

把 [Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) 5.40.0（MIT）的文件与文件夹图标移植到 OpenIDEA。

**1256 个图标**，覆盖 **1440 个扩展名**、**1952 个文件名**、**4649 个文件夹名**，以及 **244 条模式规则**（按路径的文件名、测试目录、`.env.*` / `docker-compose.*` 家族）。

## 安装

### 从插件市场

设置 › 插件 › 插件市场 → 搜索 **Material Icon Theme** → 安装 → **应用**。

### 从本地安装

1. `Ctrl+Alt+S` → **设置 › 插件**
2. 齿轮 ⚙ → **Install Plugin from Disk…**
3. 选中 `openidea-material-icon-theme` 文件夹
4. 在图标主题列表选中 **Material Icon Theme** → **应用**

恢复默认：点 **使用默认图标**，或在 **设置 › 外观与行为 › 外观 › 文件图标主题** 里切换。

### 开发调试

把目录复制到 `<项目>/.openidea/plugins/journeybyte.material-icon-theme/`，然后 **Reload Plugins**。

## 与 VS Code 版的差异

纯数据插件：无 WebAssembly、无权限、无构建步骤。

| VS Code 特性 | 本移植版 | 原因 |
|---|---|---|
| `fileExtensions`、`fileNames`、`folderNames` | 保留 | `iconThemes` 支持 |
| 含 `/` 的文件名 / 文件夹名（204 + 25 条） | 转成 `path: true` 的 `patterns` | OpenIDEA 拒绝含 `/` 的键，但支持按整条路径做正则匹配，所以 `.config/releaserc.yml`、`.github/workflows` 的图标都回来了 |
| `folderNamesExpanded`（按目录的展开图标） | 丢弃 | OpenIDEA 的展开态来自 `folderOpen`（以及 folder 规则上的 `openIcon`）；按名字逐条复制要再加 4649 条规则 |
| `light` 块 | 转成 `{ "light": …, "dark": … }` 变体（54 个图标） | OpenIDEA 的深浅色变体写在 `iconDefinitions` 里 |
| `highContrast` | 丢弃 | 无对应 |
| `languageIds` | 丢弃 | 不属于 OpenIDEA 图标主题格式 |
| `hidesExplorerArrows` | 丢弃 | 无对应设置 |

`_light` 的 id 同时保留为独立定义，上游的 id 引用不会失效。

在上游之外，`tools/extra.json` 补了 VS Code 版不需要（或没覆盖）的部分：

- **文件类型**：uni-app（`.uvue`、`.nvue`）、微信/支付宝小程序（`.wxml`、`.wxss`、`.acss`）、鸿蒙（`.ets`）、source map（`.map`）、`.oiplugin` 等；
- **模式规则**：任意 `.env.*`、`docker-compose.*.ya?ml`、`.github/workflows/*.yml`、`.min.js`、`tsconfig.*.json`、`__tests__` / `mocks` / `migrations` 目录；
- **设置页**：显示/隐藏文件图标、文件夹图标、空心文件夹。

规则都是锚定的（`^…$` 或 `(?:^|/)…$`），不会把更具体的文件名抢走。

OpenIDEA 的正则引擎比 JavaScript 严格，写规则时要注意：

- **分组不能加 `*` / `+`**：`(…)*`、`(…)+` 一律被拒，所以 `.env` 拆成两条（`\.env$` 和 `\.env\.[\w.-]*$`），而不是写成 `(?:\.[\w-]+)*`；
- 不支持 lookaround、内联标志、`\A`/`\z`、`\p{…}`、POSIX 字符类；
- 一个文件名匹配方式过多的规则会被判 "too complex"（例如 `^.*.*.*x$`、`x{0,40}`）。

`tools/generate.py` 复刻了这套成本校验，`extra.json` 里写了 OpenIDEA 会拒绝的规则时，生成阶段就直接失败，不会拖到安装时才报错。

## 目录结构

```text
plugin.toml              # journeybyte.material-icon-theme，contributes.iconThemes
icons/
  theme.json             # 生成的映射（285 KiB）
  files/*.svg            # 1256 个已净化图标
  icon.svg, icon_dark.svg
tools/
  generate.py            # VS Code → OpenIDEA 转换 + SVG 净化
  extra.json             # 手工维护的文件类型、模式规则与设置页
  validate.py            # 复刻 openidea-plugin check 的校验规则
  pack.py                # 生成签名包 .oiplugin
```

## 重新生成

转换脚本直接读已发布的 `.vsix`，不需要上游构建环境。

```sh
curl -L -o mat.vsix \
  "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/PKief/vsextensions/material-icon-theme/5.40.0/vspackage"
python -c "import gzip,zipfile,io,pathlib;b=gzip.decompress(pathlib.Path('mat.vsix').read_bytes());zipfile.ZipFile(io.BytesIO(b)).extractall('mat')"

python tools/generate.py --src mat/extension
python tools/validate.py
python tools/pack.py            # 生成 build/journeybyte.material-icon-theme-<version>.oiplugin
```

`generate.py` 原样读取上游，再叠加 `tools/extra.json`；升级上游不会覆盖这些补充。
升级上游版本时改 `plugin.toml` 的 `version` 和上面 `.vsix` URL 里的版本号。

## 净化规则

每个 SVG 都按 OpenIDEA 安装时的同一份白名单重写
（`crates/ide-host/src/plugins/icons.rs`）：只保留允许的元素与属性，无脚本、事件处理器、外部引用或实体，`url()` 只允许本地 `#fragment`，单个图标 ≤ 64 KiB。
`tools/validate.py` 复跑同一套规则，提前发现会被 `openidea-plugin check` 拒绝的图标。

## 致谢

图标与映射版权归 [Material Extensions](https://github.com/material-extensions) 所有，MIT 许可（见 `LICENSE`）。
OpenIDEA 移植由 [journeybyte](https://github.com/journeybyte) 完成。
