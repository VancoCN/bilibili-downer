# 手机版（Android · Kivy）

和桌面版**共用同一份 `bili_core.py`**（解析 / 清晰度 / 登录 / 下载逻辑完全一致），只把界面换成了 Kivy，
这样能打进 APK。桌面版仍在项目根目录，两者互不影响。

![手机版界面](preview.png)

## 功能对照

| 能力 | 手机版 | 说明 |
| --- | --- | --- |
| 粘贴链接 / BV 号 / b23 短链 | ✅ | 有「粘贴」按钮直接读剪贴板 |
| 解析 + 分 P + 清晰度 / 编码 / 音轨选择 | ✅ | 与桌面版同一套解析 |
| 音频 M4A 下载 | ✅ | **不需要 ffmpeg**，装完就能用 |
| 视频 MP4 / 音频 MP3 | ⚠️ 需要 ffmpeg | 手机系统没自带 ffmpeg，见下方「加 ffmpeg」 |
| 账号登录 | ⚠️ 仅 Cookie | 手机端没做扫码（手机上本来就有 B 站 App），粘贴浏览器 Cookie 即可 |
| 下载进度 / 日志 | ✅ | 前台显示进度条与速度、剩余时间 |

## 桌面调试（不用打包）

```bash
python mobile/sync_core.py       # 把根目录 bili_core.py 同步到 mobile/
python -m pip install kivy yt-dlp requests
python mobile/main.py
```

改代码只改**根目录**的 `bili_core.py`；改完跑一次 `sync_core.py` 即可（`mobile/bili_core.py` 是自动副本）。

## 打 APK：为什么不在本机构建

`buildozer` / `python-for-android` **只支持 Linux 和 macOS 作为构建机**，Windows 上无法直接打 APK。
本机又没有 WSL（被安全策略禁用）和 Docker，所以走**云端 Linux 机器**最省事。

### 方式一：GitHub Actions（推荐，全程免费）

1. 在 GitHub 新建一个仓库（Public / Private 都行）。
2. 把整个 `bili-downloader` 目录推上去，注意要用 `-A` 带上隐藏目录，`.github/` 别漏：
   ```bash
   cd bili-downloader
   git init -b main
   git add -A
   git commit -m "feat: android build"
   git remote add origin https://github.com/<你的账号>/<仓库名>.git
   git push -u origin main
   ```
3. 打开仓库的 **Actions → Build Android APK → Run workflow**，架构选 `arm64-v8a`（现在手机基本都是这个）。
4. 首次约 **40–60 分钟**（要下载 Android SDK/NDK 并编译 Python），之后有缓存会快很多。
5. 跑完在运行的页面底部下载 artifact **`bili-downloader-apk`**，解压得到 `bilidl-1.0.0-*-debug.apk`。
6. 传到手机安装（需允许「未知来源应用」）。装的是 **debug 签名**包，自己用没问题，不能上架商店。

### 方式二：任意 Linux 机器 / 云服务器

```bash
sudo apt install -y git zip unzip openjdk-17-jdk python3-pip autoconf libtool pkg-config \
     zlib1g-dev libncurses5-dev libncursesw5-dev libtinfo6 cmake libffi-dev libssl-dev
pip install "buildozer==1.5.0" "cython<3" virtualenv
cd mobile
python sync_core.py
buildozer android debug          # 产物在 mobile/bin/*.apk
```

## 加 ffmpeg（解锁视频合并 / MP3 转码）

手机端默认没有 ffmpeg，所以**视频和 MP3 会提示缺少依赖**，音频 M4A 不受影响。两种补法：

1. **运行时放入**（不需要重新打包）：把 arm64 版 `ffmpeg`（无扩展名的可执行文件）放到
   `/sdcard/Android/data/org.vancocn.bilidl/files/ffmpeg/`，重开 App 即可，启动日志会打印识别到的路径。
2. **打进 APK**：把二进制放到 `mobile/assets/ffmpeg/ffmpeg`，并打开 `buildozer.spec` 里这行：
   ```ini
   android.add_assets = assets/ffmpeg/ffmpeg:ffmpeg
   ```
   注意 APK 会因此增大 60–80MB。

## 已知限制

- **下载期间别切到后台太久**：Android 可能冻结进程，建议保持前台（暂未接前台 Service）。
- Android 11+ 若无法写公共 `Download/BiliDL`，会自动退回应用私有目录，路径显示在界面「保存到」一行。
- 视频/MP3 依赖 ffmpeg，见上。
- 首次启动会解压 Python 运行时，可能要等 3–5 秒。
