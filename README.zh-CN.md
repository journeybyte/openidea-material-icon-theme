# Material Icon Theme（OpenIDEA 移植版）

把 [Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) 5.40.0（MIT）的文件与文件夹图标移植到 OpenIDEA。

**1256 个图标**，覆盖 **1391 个扩展名**、**1952 个文件名**、**4649 个文件夹名**。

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
| `fileExtensions`、`fileNames`、`folderNames`、`patterns` | 保留 | `iconThemes` 支持 |
| `folderNamesExpanded`（按目录的展开图标） | 丢弃 | OpenIDEA 只有一个全局 `folderExpanded`，展开的文件夹统一用通用展开图标 |
| `light` / `highContrast` 块 | 丢弃 | OpenIDEA 的浅色/深色变体写在 `iconDefinitions` 里（`{ "light": …, "dark": … }`） |
| `languageIds` | 丢弃 | 不属于 OpenIDEA 图标主题格式 |
| `hidesExplorerArrows` | 丢弃 | 无对应设置 |
| 含 `/` 的文件名 | 丢弃 204 条 | OpenIDEA 拒绝含 `/` 的键 |
| 含 `/` 的文件夹名 | 丢弃 25 条 | 同上 |

上游以独立 SVG 提供的 `_dark` 变体，本移植版保留为独立图标定义，深浅两套配色都能正常显示。

## 目录结构

```text
plugin.toml              # journeybyte.material-icon-theme，contributes.iconThemes
icons/
  theme.json             # 生成的映射（258 KiB）
  files/*.svg            # 1256 个已净化图标
  icon.svg, icon_dark.svg
tools/
  generate.py            # VS Code → OpenIDEA 转换 + SVG 净化
  validate.py            # 复刻 openidea-plugin check 的校验规则
```

## 重新生成

转换脚本直接读已发布的 `.vsix`，不需要上游构建环境。

```sh
curl -L -o mat.vsix \
  "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/PKief/vsextensions/material-icon-theme/5.40.0/vspackage"
python -c "import gzip,zipfile,io,pathlib;b=gzip.decompress(pathlib.Path('mat.vsix').read_bytes());zipfile.ZipFile(io.BytesIO(b)).extractall('mat')"

python tools/generate.py --src mat/extension
python tools/validate.py
```

升级上游版本：改 `plugin.toml` 的 `version` 和上面 `.vsix` URL 里的版本号。

## 净化规则

每个 SVG 都按 OpenIDEA 安装时的同一份白名单重写
（`crates/ide-host/src/plugins/icons.rs`）：只保留允许的元素与属性，无脚本、事件处理器、外部引用或实体，`url()` 只允许本地 `#fragment`，单个图标 ≤ 64 KiB。
`tools/validate.py` 复跑同一套规则，提前发现会被 `openidea-plugin check` 拒绝的图标。

## 致谢

图标与映射版权归 [Material Extensions](https://github.com/material-extensions) 所有，MIT 许可（见 `LICENSE`）。
OpenIDEA 移植由 [journeybyte](https://github.com/journeybyte) 完成。
