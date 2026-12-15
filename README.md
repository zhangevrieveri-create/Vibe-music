# Maple Cello Studio · 暗夜大提琴交互式原创音乐工作室

一套面向无实体乐器创作者的本地化、零电子味、多轨真实采样编曲与原创工程工作台。

## 核心特性

1. **真实采样引擎（零电子合成味）**
   - 底层直连 **FluidSynth 2.6.4** 内存引擎，延迟低至毫秒级；
   - 钢琴采用 **1.2 GB 雅马哈 C5 音乐会三角钢琴（Salamander Grand Piano V3, 16 层力度采样）**；
   - 独奏大提琴、中提琴、交响弦乐、古典尼龙吉他、电贝司与原声鼓采用 **206 MB MuseScore_General.sf2** 录音棚交响音色库。
2. **9 轨可视化自由注入调音台（Web UI）**
   - 实时开关、独立音量（0–150%）、独奏（S）、大提琴零打架长音模式 + 16 步余弦弓压柔滑淡入（CC11）；
   - **6 段落独立自动化（前奏 / 主歌 / 预副歌 / 副歌 / 桥段 / 尾声）**：任意乐器与「深夜秋雨氛围」均支持按段落开关与音量平滑淡入淡出；
   - **自定义本地音频注入**：支持拖入/上传 `.wav / .mp3 / .flac` 作为独立音轨对齐任意拍数混音；
   - 全局空间混响、低音情绪厚重度与高音柔和度实时调节。
3. **专业音乐人级原创分轨与版权证明工作流**
   - 一键导出完整创作手稿（`.md` / `.json`）、7 条独立分乐器 MIDI + 完整多轨 MIDI（保留 CC64 踏板与 CC11 表情曲线）、对齐分轨干声 Stems（`.wav`）、14 轨 REAPER 编曲工程（`.rpp`）与 OpenUTAU 人声精修工程（`.ustx`）。
4. **AI 歌声协同与 SOTA48k 歌手换声管线**
   - `scripts/acestep_co_produce.py`：基于骨架 MIDI/WAV 的 ACE-Step 1.5 编曲与演唱扩写；
   - `scripts/render_jay_and_jj_sota48k.py` & `scripts/produce_jay_jj_locked_mix.py`：结合 BS-Roformer 人声分离与 Clean SOTA48k EMA RVC 的高保真透明母带混音。

## 目录结构

```text
maple-cello-studio-git/
├── chord_studio/                    # 交互式 Web 编曲与 9 轨调音台主程序
│   ├── server.py                    # 本地 HTTP 服务 (http://127.0.0.1:8765)
│   ├── audio_player.py              # FluidSynth 真实采样渲染 + 分段自动化 + 母带 EQ
│   ├── song_preset.py               # 《不再喜欢你》C小调64BPM 完整曲式(含桥段)与分轨导出器
│   └── index.html                   # 交互式调音台、和弦工作台与 85 键钢琴前端
├── scripts/                         # 多轨 MIDI / ACE-Step 扩写 / SOTA48k RVC 换声脚本
├── projects/
│   └── 不再喜欢你_暗夜大提琴版/       # 轻量原创手稿、多轨 MIDI、REAPER/OpenUTAU 工程模板与版权指南
├── requirements.txt
└── .gitignore                       # 自动忽略超大音频/SF2/模型权重，可直接推送 GitHub
```

## 快速启动

1. 安装依赖：
   ```bash
   pip install -r requirements.txt
   ```
2. 准备本地真实采样库（放入 `soundfonts/` 目录，不随 Git 仓库提交）：
   - FluidSynth 2.6.4 Win64 (`libfluidsynth-3.dll`)
   - `SalamanderGrandPiano-V3+20200602.sf2`（Public Domain 雅马哈 C5 三角钢琴）
   - `MuseScore_General.sf2`（MIT 交响与常规乐器音色库）
3. 启动工作室：
   ```bash
   python chord_studio/server.py
   ```
4. 浏览器打开 `http://127.0.0.1:8765` 即可交互编曲与导出工程。

## 后续上传 Git 提示

本仓库已在本地完成 `git init` 与首次提交（未关联远程、未推送）。需要上传 GitHub / Gitee 时，只需执行：

```bash
git remote add origin <你的仓库地址>
git branch -M main
git push -u origin main
```
