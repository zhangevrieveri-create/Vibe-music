# Maple Cello Studio · 暗夜大提琴交互式原创音乐工作室

一套面向无实体乐器创作者的本地化、零电子味、9 轨自由注入真实采样编曲与原创版权工程工作台。

> **无需安装任何大型 DAW、无需独立显卡！** 只要有 Python 3.10+，Windows 用户双击 `双击启动工作室.bat` 即可自动拉取 33 MB 免安装音频引擎与 261 种真实采样乐器，30 秒打开浏览器开始调音创作。

## 核心特性

1. **真实采样引擎（零电子合成味）**
   - 底层直连 **FluidSynth 2.6.4** 内存引擎，点击琴键毫秒级出声；
   - 支持两档音色库一键自动下载：
     - **极速体验版（~33 MB，约 10 秒）**：FluidSynth 2.6.4 + GeneralUser-GS（261 种真实乐器，9 轨功能 100% 完整）；
     - **旗舰录音棚版（~1.4 GB）**：1.2 GB 雅马哈 C5 音乐会三角钢琴（Salamander Grand Piano V3，16 层力度采样）+ 206 MB MuseScore 交响大提琴与管弦乐库。
2. **9 轨可视化自由注入调音台（Web UI）**
   - 钢琴 / 独奏大提琴（含「极简和谐长音」模式 + 16 步余弦弓压柔滑淡入 CC11）/ 温暖弦乐 / 古典尼龙与钢弦吉他 / 电贝司 / 抒情原声鼓 / 9 种导唱乐器 / 深夜秋雨氛围 / 自定义本地音频注入；
   - **6 段落独立自动化（前奏 / 主歌 / 预副歌 / 副歌 / 桥段 / 尾声）**：任意乐器与秋雨均支持按段落独立开关和音量调节，段落之间自动平滑淡入淡出；
   - **自定义本地音频注入**：直接选择本地 `.wav`（无需额外依赖）或 `.mp3/.flac`（可选装 `torchaudio`），自由控制切入拍数、循环和音量，与全曲一起混音导出；
   - 全局空间混响、低音情绪厚重度与高音柔和度实时母带滑块。
3. **专业音乐人级原创分轨与版权证明工作流**
   - 一键导出完整创作手稿（`.md` / `.json`）、7 条独立分乐器 MIDI + 完整多轨 MIDI（保留 CC64 踏板与 CC11 表情曲线）、完全对齐的分轨干声 Stems（`.wav`）、14 轨 REAPER 编曲工程（`.rpp`）与 OpenUTAU 人声工程（`.ustx`）。
4. **可选进阶：AI 歌声协同与 SOTA48k 歌手换声管线**
   - `scripts/` 目录保留了可选的 ComfyUI + ACE-Step 1.5 与 RVC 换声脚本（仅需生成 AI 歌手人声时使用，核心编曲调音台完全不依赖它们）。

## 零门槛快速启动（Windows）

1. 下载本仓库后，直接双击根目录的 **`双击启动工作室.bat`**；
2. 首次运行会自动安装 3 个轻量依赖（`numpy / scipy / PyYAML`）并自动下载 **33 MB 极速版音色**，随后自动打开浏览器 `http://127.0.0.1:8765`。
3. 想要升级到 **1.4 GB 旗舰录音棚音色（雅马哈 C5 三角钢琴 + 206 MB 交响大提琴）**，运行一句即可：
   ```bash
   python setup_assets.py --tier studio
   ```

## 目录结构

```text
maple-cello-studio-git/
├── 双击启动工作室.bat                # Windows 一键启动脚本（自动装依赖+拉音色+开网页）
├── setup_assets.py                  # 自动音色库安装器 (--tier lite 33MB / --tier studio 1.4GB)
├── chord_studio/                    # 交互式 Web 编曲与 9 轨调音台主程序（100% 相对路径）
│   ├── server.py                    # 本地 HTTP 服务 (http://127.0.0.1:8765)
│   ├── audio_player.py              # FluidSynth 真实采样渲染 + 6段自动化 + 自定义音频注入 + 母带 EQ
│   ├── song_preset.py               # 《不再喜欢你》C小调64BPM 完整曲式(含桥段)与分轨证明包导出器
│   └── index.html                   # 交互式调音台、和弦工作台与 85 键钢琴前端
├── scripts/                         # 多轨 MIDI 与可选 AI 歌声/RVC 换声扩展脚本
├── projects/
│   └── 不再喜欢你_暗夜大提琴版/       # 原创手稿、多轨 MIDI、REAPER/OpenUTAU 工程模板与版权指南
├── requirements.txt                 # 仅 3 个轻量包 (numpy / scipy / PyYAML)
└── .gitignore                       # 自动忽略超大音色与音频，可直接上传 GitHub
```

## 后续上传 Git

本仓库已在本地完成初始化与提交（未关联远程、未推送）。需要上传 GitHub / Gitee 时执行：

```bash
git remote add origin <你的仓库地址>
git branch -M main
git push -u origin main
```
