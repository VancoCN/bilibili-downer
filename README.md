# B 站音视频下载器（图形界面版）

一个纯 Python + PySide6 的桌面小工具：**粘贴链接 → 解析 → 选清晰度 → 下载视频/音频**，全程图形界面，不需要命令行。
思路参考了 [astrbot_plugin_bili_player](https://github.com/57Darling02/astrbot_plugin_listen_music) 的扫码登录与清晰度选择，但这里是独立桌面程序。

## 下载（免安装，开箱即用）

| 版本 | 体积 | 说明 |
| --- | --- | --- |
| [完整版](https://github.com/VancoCN/bilibili-downer/releases/download/v1.3.0/BiliDownloader-win64-full.zip) | ~195 MB | 内置 ffmpeg，视频/MP3 全部功能开箱可用 |
| [精简版](https://github.com/VancoCN/bilibili-downer/releases/download/v1.3.0/BiliDownloader-win64-lite.zip) | ~69 MB | 只有 exe；视频/MP3 需点右上角联网安装 ffmpeg |

解压后双击 `BiliDownloader.exe` 即可，不需要安装 Python。发布页：<https://github.com/VancoCN/bilibili-downer/releases>

## 功能

| 能力 | 说明 |
| --- | --- |
| 粘贴链接 | 支持整段分享文案、`bilibili.com/video/BVxxx`、`av` 号、`b23.tv` 短链；可直接把链接拖进窗口 |
| 解析 | 显示封面、标题、UP 主、时长、BV 号、简介，列出**每一个分 P** 的可用清晰度 |
| 下载视频 | 选择 1080P / 720P / … + 编码（H.264 / H.265 / AV1），自动合并音视频为 MP4 |
| 下载音频 | 原音质 M4A（不转码、无需 ffmpeg），或转成 320k MP3 |
| 登录提升清晰度 | 扫码登录（B 站手机客户端）或粘贴浏览器 Cookie；登录后可取 1080P+，大会员可解锁 4K / HDR / 杜比 / 无损音轨 |
| 小窗预览 | 解析后点「▶ 小窗预览」直接在窗口里看片（取最低清晰度、前 2 分钟，约 3 秒出画面）；双击队列任务也能预览已下载文件 |
| 下载队列 | 多任务排队、实时进度/速度/剩余时间、取消、双击预览 / 右键打开文件 |
| 多 P 批量 | 勾选「下载全部分 P」即可一次把整部多 P 视频加入队列 |
| 收藏夹 / 合集 | 直接粘 `space.bilibili.com/xxx/favlist?fid=…` 或 `medialist/detail/ml…`，列出收藏夹内全部视频并可勾选批量下载（需登录才能读自己的私密收藏夹） |
| 手机版 | 另有 Kivy 版可打包成 Android APK，见 [`mobile/`](mobile/README.md)（共用同一份 core） |

## 安装

需要 Windows + **Python 3.10 ~ 3.13 正式版**。

> ⚠️ **不要用 3.14 预览版 / alpha 版**：PySide6 在这些版本上能装上，但一创建窗口就崩溃（段错误）。
> `setup.bat` 会自动检测并拒绝这类解释器，优先选 3.13 / 3.12 / 3.11。

1. 双击 `setup.bat`：自动创建 `.venv`、安装依赖（PySide6、yt-dlp、requests、qrcode、pillow），最后会做一次界面自检。
2. 双击 `run.bat` 启动。

> 两个 `.bat` 的提示文字是英文：cmd 控制台默认是 GBK 代码页，批处理里放中文会导致**乱码甚至命令被截断执行**，所以这里只用 ASCII，中文界面在程序里看。

手动安装也可以：

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

### 关于 ffmpeg

- **下载视频**（DASH 音视频分离，需要合并）和**转 MP3** 需要 ffmpeg；**下载 M4A 原音质不需要**。
- 程序启动时会在 PATH、项目 `data/ffmpeg/bin`、`ffmpeg/` 目录里查找。
- 找不到时右上角会出现「缺少 ffmpeg · 点击安装」，点一下即可自动下载官方静态版（约 190 MB，解压到 `data/ffmpeg/bin`）。
- 也可以自己把 `ffmpeg.exe`、`ffprobe.exe` 放进 `data/ffmpeg/bin/`。

## 使用

1. 复制 B 站视频链接（或分享文案），在左上角输入框粘贴，点「粘贴」会自动解析，回车或点「解析链接」也可以。
   解析后可点左侧「▶ 小窗预览」先看片：会用 ffmpeg 从直链裁出前 2 分钟（最低清晰度，约 5–10MB，缓存到 `data/preview/`），之后再看同一视频秒开。
2. 左侧看到封面与视频信息；多 P 视频用「分 P」下拉框切换（或选「全部 P」批量加入）。
3. 右上选模式：**视频 MP4** / **音频 M4A** / **音频 MP3**；视频模式再选清晰度和编码，音轨可选不同码率。
4. 选保存目录（默认 `downloads/`），点「加入下载队列」。
5. 队列里能看到进度；完成后双击任务可直接打开文件。

### 登录说明

- 点右上角「未登录」→「扫码登录」用 B 站手机客户端扫二维码。
- 扫码接口不可用时，点「用 Cookie 登录」，把浏览器里 bilibili.com 的 Cookie 请求头整段粘贴进去即可。
- 凭证只保存在本机 `data/account.json`（并生成 `data/cookies.txt` 给 yt-dlp 用），不上传任何服务器。
- 未登录也能下载，但通常最高只有 480P/720P；登录后清晰度列表会明显变长。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 双击 `run.bat` 一闪而过 / 没反应 | 用命令行运行 `run.bat` 或 `.venv\Scripts\python main.py` 看报错；多半是依赖没装全或 Python 版本不对 |
| 界面能开但鼠标一动就闪退 | `.venv` 建在了 Python 3.14 预览版上 → 删掉 `.venv`，装 3.13 正式版后重跑 `setup.bat`（`setup.bat` 的自检会提前拦住这种情况） |
| 解析报「请求被风控拦截（412）」 | 等几分钟再试，或登录账号；频繁解析会触发风控 |
| 报「代理连接失败」 | 程序会自动切直连重试；若仍失败，检查 VPN/加速器是否拦截了 `bilivideo.com` |
| 清晰度只有 360P/480P | 未登录或该视频本身受限；登录后再点「重新解析」 |
| 下载完没有画面只剩声音 | 视频流选了纯视频 DASH 但没有合并 → 确认 ffmpeg 已就绪（右上角应显示「ffmpeg 就绪」） |
| 启动报缺 PySide6 | 依赖没装好，重新运行 `setup.bat`；或手动 `pip install -r requirements.txt` |
| `setup.bat` 卡在下载 | 国内网络可用镜像：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple` |

## 目录结构

```
bili-downloader/
├─ main.py            # 桌面版启动入口
├─ bili_core.py       # 链接解析 / 二维码登录 / yt-dlp 下载（桌面与手机共用）
├─ bili_ui.py         # 桌面版 PySide6 界面、队列、线程调度
├─ requirements.txt
├─ setup.bat          # 一键安装环境（ASCII 提示，避免控制台乱码）
├─ run.bat            # 启动桌面版
├─ mobile/            # 手机版（Kivy）+ buildozer.spec，见 mobile/README.md
├─ .github/workflows/android.yml   # 云端打包 APK
├─ data/              # 账号凭证、ffmpeg（运行后生成）
└─ downloads/         # 默认下载目录（运行后生成）
```

## 核心逻辑单独使用

不启动界面也能调：

```python
import bili_core as core

info = core.probe("https://www.bilibili.com/video/BV1xx411c7mD")
page = info.pages[0]
print(info.title, [(s.label, s.size_text) for s in page.videos])

spec = core.DownloadSpec(
    title=info.title, url=page.url, outdir=core.DEFAULT_DOWNLOAD_DIR,
    mode="audio", audio_id=page.audios[0].fmt_id,
)
core.Downloader(spec, lambda d: print(d["pct"])).run()
```

## 免责声明

仅供个人学习、离线备份使用。请遵守 B 站用户协议与版权规定，不要用于二次分发或商业用途。
