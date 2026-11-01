[app]

# 应用名（安卓桌面显示）
title = B Zhan Downloader
# 包名 = package.domain + package.name
package.name = bilidl
package.domain = org.vancocn

source.dir = .
source.include_exts = py,png,jpg,jpeg,otf,ttf,atlas,json
source.exclude_dirs = .venv,__pycache__,assets/ffmpeg,bin,.buildozer

version = 1.0.0

# 纯 Python 依赖都能直接带上；不能有 C 扩展需要交叉编译的包
# kivy 不锁版本：让 p4a 用它自带 recipe 的默认版本，避免版本号对不上导致打包失败
requirements = python3,kivy,requests,urllib3,chardet,idna,certifi,yt-dlp

orientation = portrait
fullscreen = 0
android.entrypoint = org.kivy.android.PythonActivity

# 网络 + 存储权限（Android 10 以下直接写公共 Download 目录）
android.permissions = INTERNET,ACCESS_NETWORK_STATE,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.ndk_api = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True
android.debug_artifact = apk

# 想支持视频合并 / MP3，把 arm64 的 ffmpeg 放到 assets/ffmpeg/ffmpeg，
# 并在首次启动时复制到应用私有目录（main.py 会自动读取 $BILI_FFMPEG_DIR）
# android.add_assets = assets/ffmpeg/ffmpeg:ffmpeg

[buildozer]

log_level = 2
warn_on_root = 1

# 安卓打包需要 Linux 构建机（Windows 不支持），推荐 GitHub Actions
