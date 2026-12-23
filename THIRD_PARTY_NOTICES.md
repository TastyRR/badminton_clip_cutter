# 第三方组件与发布检查

本文记录当前开发环境中使用的第三方组件，供准备 Windows 安装包时核对。
它不是完整的安装包组件清单或法律意见。本项目采用 [GNU GPL v3](LICENSE)。
实际发布时必须根据安装包内的确切版本、构建选项和依赖重新检查。

## 当前使用的 FFmpeg 构建

本地 `bin/ffmpeg.exe` 与 `bin/ffprobe.exe` 不在 Git 仓库中。当前文件报告版本
`9.1-full_build-www.gyan.dev`，构建选项包括 `--enable-gpl`、
`--enable-version3` 和 `--enable-libx264`；`ffmpeg -L` 报告 GPL 版本 3 或更高版本。
构建提供方也将其构建标记为 GPLv3。当前文件的 SHA-256：

- `ffmpeg.exe`: `3AB4A9C404504EBFF6662D6A48661DB952F88EE7FB7D5949A711CAD7A763B2CF`
- `ffprobe.exe`: `FF181A5B52664AAE7A9F673C3A718440706B33511E8A3E38064FF4F21F1A7BED`

参考：[构建提供方](https://www.gyan.dev/ffmpeg/builds/)、
[FFmpeg 许可说明](https://ffmpeg.org/legal.html)。
FFmpeg 包含的外部库也需要分别核对其许可证。H.264 等编码格式的专利许可可能
涉及额外问题，须结合发布地区和用途另行评估。

## Python 与 Qt 组件

当前开发环境的包元数据包括：

| 组件 | 当前版本 | 元数据中的许可标识 |
| --- | --- | --- |
| PySide6、PySide6 Addons、PySide6 Essentials、shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| Pillow | 13.0.0 | MIT-CMU |
| annotated-types | 0.8.0 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |

这不是依赖锁定文件。Qt 模块、插件、Qt Multimedia 使用的多媒体组件、Python
运行时和打包工具可能包含其他许可证及第三方代码；应以最终安装包为准。
参考：[Qt 许可说明](https://doc.qt.io/qt-6/licensing.html)、
[Qt 开源许可义务](https://www.qt.io/development/open-source-lgpl-obligations)。

## 发布前必须完成

- 确定使用的 Qt 授权方案；不得将本文件当作 Qt 授权选择。
- 固定最终依赖和 FFmpeg 版本，对安装包实际包含的每个组件及其第三方依赖
  收集许可证全文、版权声明和必要的通知，并随安装包提供。
- 为分发的 FFmpeg 构建及其相关组件准备与二进制**完全对应**的源代码、
  构建脚本、修改和获取方式；不能仅凭版本号假定上述哈希对应某个源码快照。
- 核对 Qt/PySide6 所选许可及实际包含模块的要求，包括相应源码获取方式、
  用户替换或重新链接相关库的能力，以及第三方通知。
- 确保下载页面与安装包指向有效的许可证和对应源码获取方式；核对分发方式、
  用户协议和适用地区的专利事项。
- 在最终安装包而非开发环境中重新验证上述内容；必要时寻求专业法律意见。

目前仅生成过供本机测试的安装包，尚未收集完整的许可证文本、对应源码及分发材料，
因此以上事项仍是公开分发的阻塞项。
