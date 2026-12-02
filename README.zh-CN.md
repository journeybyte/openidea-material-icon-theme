# Material Icon Theme（OpenIDEA 移植版）

把 [Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) 5.40.0（MIT）的文件与文件夹图标移植到 OpenIDEA。

**1256 个图标**，覆盖 **1440 个扩展名**、**1952 个文件名**、**4649 个文件夹名**，以及 **245 条模式规则**（按路径的文件名、测试目录、`.env.*` / `docker-compose.*` 家族）。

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
| 含 `/` 的文件名 / 文件夹名（229 条） | 转成 `path: true` 的 `patterns` | OpenIDEA 拒绝含 `/` 的键，但支持按整条路径做正则匹配。basename 没有点的情况（`.github/workflows`、`.config/releaserc`）要用 `[.]` 写前导点，否则匹配器到不了这条规则——见下文「模式匹配是分桶的」 |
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

模式的优先级有两点，顺序影响结果：

1. `patterns` 内部先命中先赢；`tools/extra.json` 的规则排在派生规则之前。
2. 因为 pattern 先于 `fileNames` 求值，**通配规则会盖掉上游的具体文件名映射**。所以 `.env.*` 这条通配前面单独放了一条 `.env.sentry-build-plugin`：上游把它映射到 `sentry`，不是通用的 `tune`。

### 模式匹配是分桶的

OpenIDEA 并非拿每个 pattern 去试每个文件名（`src/ui/patternIndex.ts`）。每条 pattern 按源码里**最后一个顶层 `\.`** 切成扩展名桶，`find()` 只按文件名自身的扩展名查对应的桶。basename 没有点的目标（`.github/workflows`、`.config/releaserc`）会被分到 `workflows` / `releaserc` 桶，而这类名字永远查不到那个桶——规则等于死代码，图标静默消失。

`generate.py` 对这种情况把前导点写成 `[.]`：`scanTopLevel` 不认它，pattern 落进每次都会查询的 generic 桶。`tools/test_matching.py` 复刻了真实的分桶与排序（含 `openIcon`、`folderOpen`），任何永远无法触发的规则都会让它失败。

OpenIDEA 的正则引擎比 JavaScript 严格，写规则时要注意：

- **分组不能加 `*` / `+`**：`(…)*`、`(…)+` 一律被拒，所以 `.env` 拆成两条（`\.env$` 和 `\.env\.[\w.-]*$`），而不是写成 `(?:\.[\w-]+)*`；
- 不支持 lookaround、内联标志、`\A`/`\z`、`\p{…}`、POSIX 字符类；
- 一个文件名匹配方式过多的规则会被判 "too complex"（例如 `^.*.*.*x$`、`x{0,40}`）。

`tools/generate.py` 复刻了这套成本校验：`extra.json` 里写了 OpenIDEA 会拒绝的规则（无法使用的 pattern、不存在的图标名）时，生成阶段直接以非零码退出，不会拖到安装时才报错。

## 目录结构

```text
plugin.toml              # journeybyte.material-icon-theme，contributes.iconThemes
icons/
  theme.json             # 生成的映射
  files/*.svg            # 1256 个已净化图标
  icon.svg, icon_dark.svg
tools/
  generate.py            # VS Code → OpenIDEA 转换 + SVG 净化
  extra.json             # 手工维护的文件类型、模式规则与设置页
  validate.py            # 复刻 openidea-plugin check 的校验规则
  test_matching.py       # 复刻 IDE 的分桶匹配器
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
（`crates/ide-host/src/plugins/icons.rs`）：只保留允许的元素与属性，无脚本、事件处理器、外部引用或实体，`url()` 只允许本地 `#fragment`，单个图标 ≤ 64 KiB。重复属性、文本里的裸 `&`、指向外部的 `href` 一律拒绝（与 IDE 的 XML 解析器一致）。

上游有、但目标格式没有的属性会被丢弃，并在生成结束时列出，而不是悄悄消失——目前是 `paint-order`、`image-rendering`、`text-rendering`。

`tools/validate.py` 复跑上述检查，外加清单规则（图标 id 合法性、引用完整性、映射上限、模式规则有效性、插件图标 16 KiB），任何 OpenIDEA 会拒绝的输入都以非零码退出。**已知缺口**：它是重新实现而非直接调用 `openidea-plugin check`，所以最终关卡仍应是对成品 `.oiplugin` 跑一次 `openidea-plugin check <package>`。

## 致谢

图标与映射版权归 [Material Extensions](https://github.com/material-extensions) 所有，MIT 许可（见 `LICENSE`）。
OpenIDEA 移植由 [journeybyte](https://github.com/journeybyte) 完成。
