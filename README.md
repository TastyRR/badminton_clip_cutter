# 羽毛球视频剪辑

标记比赛中的回合，预览或导出单个回合，也可将已标记的回合拼接为视频。

## 功能

- 记录发球、回合结束时间和得分方，保存或加载 JSON 标记。
- 点击回合数预览、导出单个回合，可选择是否叠加记分牌。
- 将已标记的回合拼接导出，可设置记分牌位置、大小和视频质量。
- 支持撤销上一回合、修改得分方和修正比分。

## 运行

当前尚未发布安装包。源码已在 Windows、Python 3.12 环境下使用。

1. 安装 Python 3.12，并在项目目录中安装依赖：

   ```powershell
   python -m pip install -e .
   ```

2. 准备可在 Windows 上运行的 `ffmpeg.exe` 和 `ffprobe.exe`，放入项目的 `bin` 目录。
   这两个文件不包含在 Git 仓库中；使用及分发时请核对其许可证。
3. 在项目目录启动程序：

   ```powershell
   python main_gui.py
   ```

## 构建 Windows 安装包

项目版本和 Python 依赖维护在 `pyproject.toml`；发布新版本时修改其中的
`version`。PyInstaller 将程序及依赖打包，Inno Setup 6 将其制作为安装程序。
各版本的变化见 [版本记录](CHANGELOG.md)。

1. 在 Windows x64 安装 Python 3.12 和 [Inno Setup 6](https://jrsoftware.org/isinfo.php)。
2. 在项目目录创建虚拟环境并安装构建依赖：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[build]"
   ```

3. 将经过验证的 `ffmpeg.exe` 和 `ffprobe.exe` 放到 `bin` 目录。
4. 构建安装包：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\packaging\build-installer.ps1
   ```

安装包位于 `dist`，默认安装到当前用户目录，不需要安装 Python 或联网。
如 Inno Setup 不在默认位置，可加 `-Iscc "完整路径\ISCC.exe"`。
构建不会覆盖已有的同版本安装包；请先移走旧文件。安装包体积取决于
FFmpeg 构建，必须在真实 Windows 环境中验证功能。
目前只固定了直接 Python 依赖及 PyInstaller 版本，间接依赖和 FFmpeg
构建未由配置锁定；准备正式发布时还需固定并核验完整构建环境。

**注意：生成安装包不等于已满足分发要求。** 对外发布前仍须完成
[第三方许可证及源码检查](THIRD_PARTY_NOTICES.md)，并测试无 NVIDIA 显卡的电脑。

## 使用方法

1. 点击“选择源视频”，或将单个 MP4、MKV、MOV 文件拖入主窗口，填写队名和比赛日期。
2. 播放视频，在发球时按 `S` 或点击“记录发球”；回合结束时按 `1` / `2`
   或点击“A得分” / “B得分”。按此方式依次标记回合。
3. 点击“保存标记”保存 JSON；下次可通过“加载标记”继续。
4. 点击表格中的“回合数”预览回合，选择记分牌设置后可点击“导出回合”。
5. 如需导出全部已标记回合，点击“选择输出”，然后点击“开始渲染”，
   在导出设置中选择是否启用记分牌。

主窗口可用空格播放 / 暂停，方向键左右跳转；点击表格中的开始或结束时间可跳转
到对应位置，点击“得分方”可切换该回合得分方。双击比分可修正比分，
会对该队全部回合比分同步平移。

## 注意事项

- 请经常保存并备份标记 JSON。重新选择或拖入源视频会重置当前回合，
  不要用它来为已加载的标记更换视频。拖入新视频时，如果当前已有标记，
  程序会先要求确认。
- JSON 记录的是源视频路径，并不包含视频。视频被移动、改名，或标记在其他电脑
  使用时，需要先备份 JSON，再用文本编辑器修改其中的 `video_path`，指向
  **同一份比赛视频**，然后通过“加载标记”打开。确保视频内容和时间轴一致，
  否则回合时间可能错位。例如 Windows 路径中的反斜杠在 JSON 中需要写成两个：

  ```json
  "video_path": "D:\\Videos\\match.mp4"
  ```

- 如果路径不存在，标记可能仍可加载，但视频无法正常播放或导出；共享 JSON
  也会暴露其中记录的本地路径。
- 没有 NVIDIA 显卡时，导出会尝试回退到 CPU 编码，可能较慢；请确保有足够磁盘空间。
- 输出路径不要选择源视频。预览中的记分牌为模拟效果，导出结果可能略有差异。

## 许可证

项目采用 [GNU GPL v3](LICENSE)。第三方组件许可及发布前待办见
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)；安装包尚未完成第三方合规核对。
