# DDNET-MapConvertTool

DDNet **主页背景主题（themes）** map 的批处理转换工具。
输入 图片 / 视频，输出可直接放进 `%APPDATA%\DDNet\themes\` 的主题 `.map`（+ 同名 .png 主题列表图标）。

```
python convert.py <图片|视频|目录> -o out
python validate.py out/xxx.map
```

## 两个分辨率类

| 分辨率类  | 画布（4K）    | map 坐标                                      |
| ----- | --------- | ------------------------------------------- |
| 16:9  | 3840×2160 | (715,402) (-715,402) (715,-402) (-715,-402) |
| 16:10 | 3840×2400 | (715,446) (-715,446) (715,-446) (-715,-446) |

## 用法

```plain
python convert.py "视频地址" -o out --fps 30 --seconds 1
python convert.py cover.png -o out --aspect 16:9
python convert.py 图片目录/ -o out --recursive
python validate.py out/覆盖名.map --json
```

| 参数              | 默认   | 说明                                         |
| --------------- | ---- | ------------------------------------------ |
| `--aspect`      | 16:9 | 分辨率类：16:9（1920×1080 类）/ 16:10（1920×1200 类） |
| `--size`        | auto | auto=按类的 4K 画布；也可显式 1920x1080 等（四角点与倍数同）   |
| `--fps`         | 30   | 动态抽帧帧率                                     |
| `--seconds`     | 1.0  | 动态循环时长                                     |
| `--max-frames`  | 30   | 动态帧数上限                                     |
| `--static-only` | 关    | 视频只出首帧静态                                   |
| `--no-png`      | 关    | 不写同名主题图标 png                               |
| `--recursive`   | 关    | 目录递归                                       |

依赖：Python 3 + Pillow；ffmpeg。核心写 map 用 `ddmap.py`。
输入：图片 png/jpg/webp/avif；视频 mp4/mkv/gif/webm/mov/avi。

## 成品使用

主题界面修改：把 `xxx.map` 和同名 `xxx.png` 拷进 `%APPDATA%\DDNet\themes\`，游戏里 **设置 → 常规 → 主题** 选 `xxx` 即可。主题名不能为 none / auto / rand；
实体层背景修改：把 `xxx.map` 拷进 `%APPDATA%\DDNet\maps\auto\`，游戏里 **设置 → DDNET → 背景 → 地图** 选 `xxx` 即可。
可用 `_day` / `_night` 后缀做昼夜配对。

## 原理

参考教程：
- BV1DateziE5S
- BV14hAkeYEvG

代码级依据（DDNet 官方源码）：
- `src/engine/shared/datafile.cpp`：DATA v4 头（m_Size = FileSize−16，m_Swaplen…）与 zlib 压缩数据块；
- `src/game/mapitems.h`：CMapItemGroup / LayerTilemap / LayerQuads / CQuad / CMapItemEnvelope / CEnvPoint(时间=毫秒, 值 22.10 定点)；
- `src/game/map/render_layer.cpp`：quad 的 `EnvelopeEval(pQuad->m_ColorEnvOffset, pQuad->m_ColorEnv, Color, 4)`，`Color.a > 0` 才画；
- `src/game/map/render_map.cpp`：`RenderEvalEnvelope` 用 `TimeNanos % MaxPointTime` 循环、`CURVETYPE_STEP` 即阶梯跳变；
- `src/game/editor/mapitems/map.cpp` `NewEnvelope(COLOR)`：4 通道(color)包络，默认值 f2fx(1.0)。

注意：
- 4K 4 字节/像素 → 1 帧 33 MB 纹理：默认 30 帧（=1 秒 30fps）约 1GB 显存；想更长请降 `--fps/--seconds` 或 `--max-frames`。
- 视频抽帧依赖 ffmpeg；图片 AVIF 依赖 Pillow 的 AVIF 支持。

## 许可

本仓库是 DDNet 地图格式工具链的底座：用纯 Python 实现 DDNet DATA v4 地图的读写与转换。

本仓库中的代码（`convert.py`、`ddmap.py`、`validate.py`）为本项目自行编写，以 [MIT 许可](LICENSE) 发布。

本项目**不是 DDNet 官方项目**，与 DDNet 官方及其贡献者没有隶属关系，也未获其背书。文中提及的 DDNet 源文件路径与教程仅作为地图格式的依据与参考；DDNet 本身的版权归其作者与贡献者所有，适用 DDNet 自身的 zlib 风格许可，本项目不包含 DDNet 源代码。
