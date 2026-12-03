# Packaging

桌面端分两层打包：

1. `packaging/build_backend.sh` 用 PyInstaller 把 `src/main.py` 做成单文件
   `evateam-server`，并准备 `cl100k_base` 的 tiktoken 缓存；
2. `frontend` 里 `electron-builder` 把 Electron 应用和这个二进制一起放进
   `.app` / `.dmg`。

## 一条命令

```bash
cd frontend
pnpm dist
```

输出在仓库根目录 `release/`：

```
release/EvaTeam-0.2.0-arm64.dmg
release/mac-arm64/EvaTeam.app
```

只构建未压缩的 `.app`（调试更快）：

```bash
pnpm dist:dir
```

## 首次启动

打包后的应用不含 workspace，也不知道 Python 在哪。第一次打开会弹出原生
“Choose an EvaTeam workspace”文件夹选择框；选择后路径记在
`~/Library/Application Support/EvaTeam/workspace.txt`。之后从 Runtime 面板或
命令面板可以换 workspace。

Provider / model / API key 仍然读取 `~/.evateam/config.toml`；应用的 Runtime
面板会显示它，但不会写入。

运行时环境变量：

| 变量 | 用途 |
|---|---|
| `EVATEAM_WORKSPACE` | 跳过选择框，指定 workspace |
| `EVATEAM_CAPTURE` | 开发用：启动后截图到该路径并退出 |
| `EVATEAM_PYTHON` | 仅开发模式：覆盖 Python 路径 |

## 打开

```bash
open ../release/EvaTeam-0.2.0-arm64.dmg
```

把 EvaTeam 拖到 Applications，然后从启动台打开。第一次启动会要求选择一个
workspace；EvaTeam 不修改那个目录之外的文件（沙箱策略仍是 `workspace-write`）。

## 签名与分发

- 当前构建是 **arm64 + ad-hoc 签名、未公证**。`codesign --verify --deep --strict`
  能通过，所以文件本身没有损坏；但没有 Developer ID，Gatekeeper 仍可能拦住
  从网络下载的副本。
- 本地构建的 dmg 不受 quarantine 影响，直接打开即可。
- 给别人时，对方需要右键 → 打开，或在“系统设置 → 隐私与安全性”里放行；
  真要正式分发，需要 Developer ID 证书与 notarize。
- 没有自动更新、没有 Intel 版本。
- 后端是单文件 PyInstaller 二进制（约 23MB），启动时解压到临时目录，所以第一次
  启动会比后续稍慢。
- `tiktoken` 的词表随包携带，断网也能启动；不需要用户第一次运行时有网络。
- 如果改了 Python 端，必须重跑 `pnpm dist`；只改渲染层可以用 `pnpm build` 后
  `pnpm preview` 快速验证。
- 构建消耗：PyInstaller 产物约 23MB，dmg 约 149MB；首次启动会解压后端，通常多
  一到两秒。
- macOS 图标由 `resources/icon.png` 生成 `resources/icon.icns`；DMG 背景是
  `resources/dmg-background.png`。
