# 第三方离线运行组件

本工具自身只使用 Python 标准库。完整离线包包含以下未修改的第三方组件：

## Python 3.8.10 Windows embeddable package (64-bit)

- 来源：https://www.python.org/ftp/python/3.8.10/python-3.8.10-embed-amd64.zip
- 官方发布页：https://www.python.org/downloads/release/python-3810/
- MD5：`3acb1d7d9bde5a79f840167b166bb633`
- 许可证：完整运行目录内的 `runtime/LICENSE.txt`
- 用途：Windows 7 SP1仍需使用Python 3.8系列；不安装pip或第三方Python包。

Python 3.8已经停止安全维护。该运行时仅用于受控厂内网中的离线抽帧服务，不应开放到公网，也不应用作通用Python环境。

## FFmpeg 7.0 full build (Windows 64-bit, Gyan)

- 来源：https://github.com/GyanD/codexffmpeg/releases/download/7.0/ffmpeg-7.0-full_build.zip
- 构建说明：https://www.gyan.dev/ffmpeg/builds/
- SHA-256：`a162d801bc2a7859e64bda8146d336be33243556b43bacfbe84749cd06a31417`
- 许可证：客户端包内的 `bin/LICENSE`
- 构建说明：客户端包内的 `bin/README.txt`
- 用途：仅携带 `ffmpeg.exe` 和 `ffprobe.exe`，用于读取视频元数据及抽取JPEG。

Gyan的构建说明将release 7.0列为最后支持Windows 7/8的full build之一。仍必须在现场那台Windows 7 SP1电脑实测；系统若缺少必要的Windows运行库更新，程序会在环境检查阶段直接失败。
