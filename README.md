# VideoEditor4YWJ

带界面的简易视频编辑器。不自己实现编解码，只把 ffmpeg 的命令行能力包装成「拖进来、点一下」的操作。

## 设计取向

一句话：**一个窗口、一次拖入、一键出片**。

- 不做多步向导，五个操作是一排互斥选项，切换只替换参数区，页面不跳转。
- 参数全部「可拖可打」：时间轴滑块与时间输入框双向联动；裁剪直接在画面上画框。
- 能流拷贝就流拷贝（无损、秒级），必须重编码时才重编码，并且提前告诉你预计耗时。
- 输出路径自动生成，不用为「存哪儿」做决定；完成后按钮变「打开文件夹」。
- 底部可展开真实 ffmpeg 命令行，高级用户可核对甚至复制出去自己改。

## 功能

| 操作 | 说明 | 是否重编码 |
|---|---|---|
| 截取 | 取一段，滑块选范围 | 默认流拷贝；勾「精确剪切」则重编码 |
| 仅视频 | 去音轨 | 否 |
| 仅音频 | 去画面，容器按原音轨编码自动选 | 兼容时拷贝，否则转 AAC |
| 变速 | 0.25×–4×，音画同步 | 是 |
| 裁剪 | 画面画框或填数值 | 是 |

## 运行

推荐双击 `run.bat`。它会先自检环境，缺什么装什么：

1. **定位 Python**：探测 `py -3` 与 `python`，要求 ≥ 3.9；**优先选已经装好 PySide6 的那个**，避免为另一个解释器重复安装一份依赖。都不满足则给出官网链接并退出。
2. **检查 PySide6**：导入失败就用 `pip` 安装 `requirements.txt`，默认源失败时自动切清华镜像重试；若连 pip 都没有，先 `ensurepip`。
3. **检查 ffmpeg**：看 PATH、`C:\ffmpeg\bin`、WinGet 链接目录。找不到时提示，并询问是否用 `winget install Gyan.FFmpeg` 安装；不装也行，程序启动后会引导你指定路径。
4. **启动**：`main.py` 退出码非 0 时窗口停留，方便看报错。

`run.bat --check` 只做前三步检查然后退出，不启动界面，适合排查环境。

手动运行也可以：

```bash
pip install -r requirements.txt
python main.py
```

可带文件参数启动：`python main.py "D:\video\a.mp4"`；或直接把文件拖到窗口里。

## ffmpeg

- 不内置、不自动下载。首次启动自动探测：`PATH` → 常见安装目录 → 各包管理器链接目录。
- 探测失败才弹设置框，可手动指定或用「自动探测」，旁边有官网下载链接。
- 路径存于 `%APPDATA%\VideoEditor4YWJ\config.json`，之后不再询问；点标题栏右侧的版本号可随时修改。
- 官方下载：<https://ffmpeg.org/download.html>（Windows 建议 gyan.dev 或 BtbN 的 full 构建，需含 ffprobe）。

## 目录

```
main.py                 入口
config.py               配置持久化（%APPDATA%）
core/ffmpeg.py          定位、ffprobe 探测、执行与进度解析、抽帧
core/ops.py             五种操作 → ffmpeg 参数（唯一需要懂 ffmpeg 的地方）
core/utils.py           资源管理器定位、目录可写性等
ui/theme.py             配色与全局样式
ui/main_window.py       主窗口与状态机
ui/setup_dialog.py      ffmpeg 路径设置
ui/job.py               后台线程（执行任务 / 抽帧）
ui/widgets/timeline.py  时间轴双滑块
ui/widgets/preview.py   预览画布与裁剪框
assets/icon.svg         图标源文件（预览画面 + 裁剪时间轴）
assets/icon.ico/.png    由 svg 生成的多尺寸图标，程序运行时读取
tools/make_icon.py      图标生成脚本
tests/                  自检脚本
```

## 图标

图标以 `assets/icon.svg` 为源，运行时读取 `assets/icon.ico`（含 16–256 共 7 档尺寸）。改完 svg 后重新生成：

```bash
python tools/make_icon.py
```

只依赖 PySide6 自带的 QtSvg，不需要额外装任何东西。

## 自检

```bash
python tests/test_core.py     # 五种操作的命令构造 + 真实执行
python tests/test_ui.py       # 离屏构建界面、切换操作
python tests/test_run.py      # 通过界面跑真实任务（单文件 + 批量）
python tests/test_regress.py  # 历史缺陷回归：兜底探测、不覆盖、批量不中断、参数同步等
```

测试产物都落在 `.runtime/`（已忽略）。

## 打包（可选）

```bash
pyinstaller -F -w --name VideoEditor4YWJ --icon assets/icon.ico --add-data "assets;assets" main.py
```

`--add-data` 是必需的，否则打包后找不到图标文件。

## 已知取舍

- **绝不覆盖已有文件**。输出路径若已存在，会自动改名为 `name_2.mp4` 并回写到输出框——这样取消或失败时清理半成品才不会误删你的旧成片。
- 截取的流拷贝模式会**对齐到最近关键帧**，起止时间可能有零点几秒到数秒的偏差；需要帧级精确就勾「精确剪切」。
- 批量任务中单个文件失败**不会中断**其余文件，结束后汇总弹一次报告。
- 没有 ffprobe 也能工作：会退回解析 `ffmpeg -i` 的输出获取时长、分辨率与编码信息。
- 队列串行执行，不并发——ffmpeg 本身会吃满 CPU。
- 编码统一用 `libx264 + crf 20 + veryfast`，不提供画质选项；需要精细控制请直接改底部命令行。
- 未做「撤销」与时间轴多片段剪辑，定位是快速处理工具，不是非线性编辑器。
