# OmniTrans — 全引擎游戏自动机翻汉化

[English](README.md) | **简体中文**

一键游戏汉化：把游戏目录拖进来——RPG Maker MV/MZ、VX Ace/VX/XP、SRPG Studio、
Kirikiri、Ren'Py、TyranoScript、Unity——或拖入整季字幕文件（.srt/.ass/.vtt）、
无字幕的音视频（本地 Whisper 听译）——自动识别格式，提取文本 → 机翻 → 回写，
全程自动备份（Kirikiri/Ren'Py 为非破坏覆盖补丁）。也支持直接翻译 MTool 导出的
`ManualTransFile.json`。默认走内置免费端点（公开、无需密钥、不审查内容），也可在
界面里填入**你自己的 DeepL/LLM 翻译接口**（保存在本机 `.env`，绝不入库）。

> [MTool](https://mtool.app/) —— **他人开发的**第三方游戏翻译修改工具（非开源，
> > 官网 mtool.app），与本仓库作者无关。本项目的起点只是自动机翻它导出的 JSON 文件；
> > 后来的全引擎独立支持让本项目长过了旧名字 AutoMT，遂更名为 OmniTrans。

实弹验证：7 万+条 MTool 语料；Kirikiri 在 3 个真实游戏上验证（17 封包 / 22,806 文件 /
单游戏最多 44,296 段）；Ren'Py 与 SDK 官方法语翻译交叉验证（788/788 语句标识符全中）；
Ruby Marshal 编解码器通过字节级规范字节串、300 轮 fuzz 与 `rubymarshal` 双向交叉验证。
11 套自测覆盖每个引擎的全链路。

## 下载

到 [**Releases**](https://github.com/luckyfun10086/OmniTrans/releases) 页面下载 `OmniTrans.exe`
——Windows 独立可执行文件（约 11MB），无需安装 Python。v2.0.0 起提供引擎支持
（最初包含 8 个游戏引擎、字幕、音视频听译和漫画）及暗色模式。
`.env`、`names.txt`、`mt_work/` 全部生成在 exe 同目录。

## 隐私与安全设计

- **代码零密钥**：仓库中不含任何 API Key、个人路径
- **个人配置隔离**：接口 URL / Key / 请求头保存在 `.env`（`.gitignore` 已排除）
- **本地数据隔离**：`mt_work/` 工作目录、`names.txt` 人名表、`ManualTransFile*.json`
  游戏文本全部被 `.gitignore` 排除——你的游戏内容和专有名词不会上传
- 上传仓库前建议检查：`git status` 不应看到 `.env` / `mt_work/` / 任何 json 文本

## 翻译接口（机翻 / AI 翻译两类）

在 GUI「翻译接口」栏选择 **Type（接口类型）**，填好信息后「保存到 .env」。

### 类型一：机翻（`MT · GET` 模板）

GET 模板端点，URL 用 `{sl}`（源语言）`{tl}`（目标语言）`{q}`（原文）占位符：

```
https://api.example.com/translate?source={sl}&target={tl}&text={q}
```

支持 / 实测过的接口：

| 服务 | 用法 |
|------|------|
| **内置免费端点**（谷歌） | 保持默认 URL 即可——无需 Key，批量 8 条/请求，基础质量 |
| **LibreTranslate**（自建/公共） | `https://libretranslate.com/translate?q={q}&source={sl}&target={tl}`，Key 填请求头 `X-api-key` |
| **MyMemory** | `https://api.mymemory.translated.net/get?q={q}&langpair={sl}|{tl}` |
| **DeepLX**（自建 DeepL 代理） | `http://localhost:1188/translate?text={q}&source_lang={sl}&target_lang={tl}` |
| 其它任意 GET 接口 | 按占位符拼 URL 即可；响应格式自动识别（谷歌列表 / `translations[]` / `translatedText` / 纯文本） |

### 类型二：AI 翻译（`AI · OpenAI` 兼容）

OpenAI 兼容的 **chat/completions** 端点（POST + JSON）。填完整 URL、API Key 和
模型名——质量远超机翻，按量计费：

| 服务 | URL | 模型示例 |
|------|-----|----------|
| **DeepSeek** | `https://api.deepseek.com/chat/completions` | `deepseek-chat` |
| **OpenAI** | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |
| **Kimi（月之暗面）** | `https://api.moonshot.cn/v1/chat/completions` | `moonshot-v1-8k` |
| **智谱 GLM** | `https://open.bigmodel.cn/api/paas/v4/chat/completions` | `glm-4-flash` |
| **OpenRouter**（Claude/Gemini/…） | `https://openrouter.ai/api/v1/chat/completions` | `anthropic/claude-3.5-haiku` |
| **Gemini**（OpenAI 兼容入口） | `https://generativelanguage.googleapis.com/v1beta/openai/chat/completions` | `gemini-2.0-flash` |
| **Ollama**（本地部署，免 Key） | `http://localhost:11434/v1/chat/completions` | `qwen2.5:7b` |

**错误提示与敏感词兜底**：接口问题按三类给出清晰双语提示——**致命**（401 Key
无效 / 402 余额配额不足 / 404 模型名错误：立即弹窗终止，不再白白重试）；**跳过**
（内容被服务方安全策略拦截/敏感词）；**重试**（429 限流 / 网络抖动：自动退避）。
被拦截的条目会自动**改用内置免费机翻端点重译**（免费端点不审查内容）——质量不如
AI 但好过留英文，结束汇总里报告兜底条数。`.env` 里 `MT_FALLBACK=0` 可关闭。

AI 模式**一次请求批量翻 24 条**（带 id 对齐的 JSON、等长校验、失败分级降级到逐条），
并默认附带前后各 2 句作为只读上下文，改善人称/语气一致性（`MT_CONTEXT=0` 关闭省 token）。

等价的 `.env` 写法见 [`.env.example`](.env.example)。

> **质量与使用须知**：内置免费端点为基础机翻质量——看懂剧情足够，追求文采不行；
> 想要更好效果，请在下方接口栏配置 DeepL/LLM 端点。免费端点为非官方接口，随时
> 可能变更或限流；届时换任意自定义接口即可继续使用。请仅翻译你有权使用的内容。

## 桌面工作台

运行 `启动机翻上位机.bat` 或 `python mt_gui.py`。左侧可切换八个页面。

1. **快速翻译**。拖入 MTool 导出的 JSON 或引擎提取的 JSON，也可点击「选择文件」。设置源语言和目标语言后点击「开始翻译」。
2. **游戏汉化**。选择游戏目录或 EXE，识别后可提取文本、翻译、导入游戏或导出 MTool JSON。导入时可使用当前译文或选择已有译文。
3. **音视频听译**。可打开视频、音频、字幕或素材目录。可直接加载 SRT、VTT、ASS 或 SSA。音视频优先复用同名 SRT，缺少字幕的文件用本地 faster-whisper 听译。校对后点「导出字幕」，在原字幕旁生成带语言后缀的文件。
4. **漫画翻译**。可打开图片文件夹或 CBZ。CBR 和 CB7 可先解包为图片。OCR 提取气泡文字，翻译后点「嵌字并导出」，生成同级的 `名称.zh/` 或 `名称.zh.cbz`。
5. **感兴趣**。每次翻译入馆时按标签规则自动打标签（规则词表保存在本地 `interest_tags.json`，仓库不预置内容；点「候选标签」可从素材名和译文中采纳高频词）。选中标签可查看同类作品和素材库里还没翻译的内容；再点「站点推荐」按标签读取 DLsite 的纯文字检索结果（默认全年龄楼层，「包含成人向目录」开关可切换）。视频类不抓列表：在浏览器用 YouTube / Bilibili 检索（成人向目录 FANZA 需打开开关后手动选择）。推荐列表只有文字和链接，不含封面。
6. **设置**。配置翻译接口和投放区背景图。背景图使用 Pillow。
7. **图书馆**。翻译完成后自动收录（含类型与标签列），可查看导入状态、打开游戏或译文所在目录。
8. **译文微调**。搜索原文或译文，双击条目或按 Enter 编辑，再保存到原译文文件。

底部进度和日志在八个页面都可查看。翻译可取消并断点续翻。游戏译文生成后会提示是否导入。侧栏的语言和主题偏好保存到 `.env`，首次启动默认浅色。

按 Ctrl+1 至 Ctrl+8 切换页面，Ctrl+O 选择文件，Ctrl+Shift+O 选择文件夹。源码运行时可安装 `tkinterdnd2` 启用拖放。

> 重新打包（引擎脚本以数据文件形式打入 exe，`--add-data` 各项不可省略）：
```powershell
pip install pyinstaller tkinterdnd2
pyinstaller --onefile --windowed --name OmniTrans --collect-all tkinterdnd2 `
  --add-data "mt_config.py;." `
  --add-data "engines/rpg_extract.py;engines/" --add-data "engines/rpg_apply.py;engines/" `
  --add-data "engines/rva_extract.py;engines/" --add-data "engines/rva_apply.py;engines/" `
  --add-data "engines/rvdata.py;engines/" `
  --add-data "engines/srpg_extract.py;engines/" --add-data "engines/srpg_apply.py;engines/" `
  --add-data "engines/krkr_extract.py;engines/" --add-data "engines/krkr_apply.py;engines/" `
  --add-data "engines/krkr_xp3.py;engines/" `
  --add-data "engines/renpy_extract.py;engines/" --add-data "engines/renpy_apply.py;engines/" `
  --add-data "engines/renpy_rpyc.py;engines/" `
  --add-data "engines/tyrano_extract.py;engines/" --add-data "engines/tyrano_apply.py;engines/" `
  --add-data "engines/unity_extract.py;engines/" --add-data "engines/unity_apply.py;engines/" `
  --add-data "engines/wolf_extract.py;engines/" --add-data "engines/wolf_apply.py;engines/" `
  --add-data "engines/ain_extract.py;engines/" --add-data "engines/ain_apply.py;engines/" `
  --add-data "engines/subtitle_extract.py;engines/" --add-data "engines/subtitle_apply.py;engines/" `
  --add-data "engines/subtitle_lib.py;engines/" `
  --add-data "engines/media_extract.py;engines/" `
  --add-data "engines/comic_extract.py;engines/" --add-data "engines/comic_apply.py;engines/" --add-data "engines/comic_lib.py;engines/" `
  --add-data "engines/mtool_export.py;engines/" mt_gui.py
```

> 打包后可用 `python tests/_smoke_exe.py dist/OmniTrans-Interests.exe` 做启动冒烟：
> exe 在不可见的私有桌面上启动并自动结束，不会弹窗；输出「SMOKE PASS」即启动正常，
> 同时确认窗口没有出现在你的桌面上。（新增 `interest.py` / `catalog.py` 会作为普通模块自动打入，无需 --add-data。）

输出：输入文件同目录 `xxx_translated.json`（键=英文原文精确匹配，MTool 可直接用）。

## 人名保护

### names.txt（可选，永远优先）

一行一个词条，两种写法：

```
Alice=爱丽丝       掩码后还原成中文译名（推荐）
Wonderland=仙境
Bob               不写 = 号则保持英文原样
```

掩码词不经过机翻——**绝不会被乱译**，`=译名` 形式保证全篇统一。

### 自动人名识别（零配置，按语言分治，可关闭）

不写 names.txt 也行，工具按源语言自动识别专有名词并保持全文一致：

| 源语言 | 识别方法 | 说明 |
|--------|----------|------|
| 英语等拉丁文字 | 大小写形态统计 + 内置高频词库 | 人名几乎总是首字母大写、从不小写；普通词混现自动排除，thanks/doctor 等习惯大写词由词库滤掉 |
| **日语** | 片假名串重复检测 | 日式游戏人名几乎全是片假名（アリス、リチャード），这是硬特征；附带游戏术语停用表（ダメージ/スキル 等不误判） |
| 俄语等变格语言 | 大写前缀聚类 | 同一人名的各变格（Алиса/Алису/Алисе）聚为一簇，取最常见词形 |
| 中文/韩文 | 不自动识别 | 无大小写/假名特征，日志会提示改用 names.txt |

运行日志会列出识别到的词及出现次数，全程透明可复核。
**不想要这个行为？** GUI 顶部取消勾选「自动识别人名并保持一致」（随「保存到 .env」
持久化）；命令行用 `--no-auto-names` 或 `.env` 里 `MT_AUTO_NAMES=0`。关闭后人名按
普通文本交由机翻（更自然的译名，但一致性不保证），names.txt 人工词条在任何模式下都生效。

## 独立游戏汉化（无需 MTool）

**支持的引擎：**

| 引擎 | 数据位置 | 支持状态 |
|------|----------|----------|
| **Wolf RPG Editor**（ウディタ） | `Data.wolf` / `Data/` | ✅ 支持——桥接 UberWolf+WolfTL（MIT，自动下载）；Wolf 3.x 可完整回写中文；2.x（CP932 存储）自动用简体→JIS 字形映射重写（可读汉字体中文，无法映射的字逐个报告） |
| **AliceSoft**（.ain） | 游戏根目录 `*.ain` | ✅ 支持——桥接 [alice-tools](https://github.com/nunuhara/alice-tools)（GPL-2.0 命令行，首次运行自动下载、独立进程调用）；自动解密 AI2 加密、回写时保持加密头；中文经 CP932 存储，简体特有字形自动映射为 JIS 兼容字形（可读的汉字体中文），无对应者替换 `？` 并逐字报告 |
| RPG Maker **MZ** | `data/` | ✅ 完整支持 |
| RPG Maker **MV** | `www/data/`（部分发行版在 `data/`） | ✅ 完整支持 |
| **RPG Maker VX Ace / VX / XP** | `Data/*.rvdata2`（VX `.rvdata` / XP `.rxdata`） | ✅ 完整支持——纯 Python Ruby Marshal 4.8 编解码器，字节级还原 |
| **SRPG Studio** | `data.dts`（配 `runtime.rts`/`environment.evs`） | ✅ 完整支持（桥接 [SRPG-ToolBox](https://github.com/Sinflower/SRPG-ToolBox)，首次运行自动下载其命令行工具，MIT 开源） |
| **Kirikiri / KAG**（.xp3） | `data.xp3` + `patch*.xp3` | ✅ 完整支持——按挂载顺序解析全部封包；回写为**非破坏覆盖补丁** |
| **Ren'Py**（6.99+/7/8） | `game/*.rpa`、`game/*.rpyc` | ✅ 完整支持——生成官方 `game/tl/<语言>/` 翻译包（非破坏） |
| **TyranoScript** | `data/scenario/*.ks` | ✅ 完整支持 |
| **Unity**（TextAsset 剧本 / MonoBehaviour 内嵌文本 / Addressables・Localization 字符串表 Bundle） | `*_Data` + `StreamingAssets/**/*.bundle` | ✅ 支持（依赖 UnityPy，GUI 首次使用自动弹窗安装；不支持编译进 DLL 的字符串） |
| **字幕文件**（.srt / .ass / .vtt） | 任意含字幕文件的目录 | ✅ 支持——台词去重、时间轴完整保留，输出 `原名.zh.srt`（非破坏，不动原文件） |
| **音视频**（无字幕） | `.mp4` `.mkv` `.ts` 等 / `.mp3` `.m4a` 等 | ✅ 支持——本地 Whisper 听译（faster-whisper）先生成 `.srt` 再走字幕链路；已有同名 `.srt` 直接复用，绝不重复听译 |
| **漫画**（图片文件夹 / `.cbz`） | 页图文件夹（含 `ch_001/` 子目录结构）、`.cbz` | ✅ 支持——本地 OCR（[rapidocr-onnxruntime](https://github.com/RapidAI/RapidOCR)）→ 机翻 → Pillow 嵌字（竖长框自动竖排、字号自适应）；输出到同级 `原名.zh/` 文件夹或 `原名.zh.cbz`，原文件不动 |

可识别但暂不支持：SiglusEngine（Key 社）、ExHIBIT、
NScripter、EXSTIA——拖入即提示引擎名称与替代方案。

MV/MZ 的全部游戏文本都是明文 JSON（`Map*.json`、`CommonEvents.json`、
`Troops.json` 等），OmniTrans 直接读写，全程无需第三方工具。

```
python engines/rpg_extract.py <游戏目录>      # → game.extracted.json
python mt_clean.py game.extracted.json  # ① 掩码
python mt_translate.py                  # ② 机翻（断点可续）
python mt_apply.py game.extracted.json  # ③ 还原 → game.extracted_translated.json
python engines/rpg_apply.py <游戏目录> game.extracted_translated.json   # 回写游戏
```

提取范围：对话（401，连续行自动合并成整段，翻译质量更好）、滚动文本（405）、
选项（102）、角色改名（320/324）、地图显示名 —— 覆盖 `Map*.json`、
`CommonEvents.json`、`Troops.json`。

安全机制：回写前自动备份原文件到 `data_backup/`；只替换完全匹配的文本块；
译文行数与原文不齐的一律跳过保持原文——**坏翻译绝不会损坏游戏**。

### RPG Maker VX Ace / VX / XP 游戏

`.rvdata2` 是 Ruby Marshal 4.8 二进制序列化。OmniTrans 自带纯 Python 零依赖的
Marshal 编解码器（`rvdata.py`），读写**字节级还原**——经手工构造的规范字节串、
300 轮随机树模糊测试、与 `rubymarshal` 库的双向交叉验证。

```
python engines/rva_extract.py <游戏目录>     # 对话/选项/改名/地图名/技能·物品文本
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/rva_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

安全机制：只替换完全匹配的文本块（行数不齐保持原文）；`Scripts`/`System` 永不触碰；
改动文件备份到 `Data_backup/`；写回前重新解析校验 + 临时文件原子替换；译文就地修改
字符串节点——Marshal 链接表/符号表永不失效。

### Kirikiri（吉里吉里）游戏 —— ADV 视觉小说

全部 `*.xp3` 按挂载顺序解析（后挂载覆盖先挂载——`data.xp3` → `patch001.xp3` → …），
支持 v1/v2 头、二级索引、zlib 与 raw 索引，以及三种不同打包器布局（真实游戏实测）。
KAG `.ks` 剧本（CP932 / UTF-16LE / UTF-8）逐行提取：`[标签]` 外文本，跳过注释、
标签行、`@` 命令与内嵌 TJS（`iscript`/`macro`）块。

```
python engines/krkr_extract.py <游戏目录>    # → <游戏名>_extracted.json（真实游戏 44,296 段实测）
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/krkr_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

回写**非破坏**：只有改动的 `.ks` 打成 `patch_zz_omnitrans.xp3`（最后挂载、覆盖原文件），
删除该文件即卸载汉化。CP932 脚本装不下中文时自动升级为 UTF-16LE+BOM
（`--keep-enc` 改为跳过该文件）。

### Ren'Py 游戏

读取 `.rpa` 封包（RPA-2.0/3.0）与 `.rpyc` 字节码（Ren'Py 6.99+/7/8 的 RPC2 格式），
受限 Unpickler 绝不执行任意代码。对话取自 `TranslateSay`/`Say` 节点（**引擎自带的
翻译标识符**），菜单选项与 `_()` 界面字符串一并收集。

```
python engines/renpy_extract.py <游戏目录>   # → <游戏名>_extracted.json
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/renpy_apply.py <游戏目录> <游戏名>_extracted_translated.json [语言名]
```

`renpy_apply.py` 生成**官方格式翻译包** `game/tl/<语言>/omnitrans_script.rpy`（默认语言
`chinese`）——对话用 `translate <语言> <标识符>:` 块 + 选项/界面用
`translate <语言> strings:` 块。游戏内 偏好设置→语言 切换生效；删除目录即卸载。
游戏文件零改动。

已用 SDK 自带的教程官方法语翻译做交叉验证：788 个语句标识符全部匹配，
重新生成的翻译块与官方一致。

### TyranoScript 游戏

```
python engines/tyrano_extract.py <游戏目录>  # data/scenario/*.ks + 系统 json 角色名
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/tyrano_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

提取 `[标签]` 外文本段（跳过注释/标签行/说话人行/macro·eval 块，`[link]` 选项文本
包含），回写按段精确替换；原文件逐个备份为 `*.automt.bak`。

### Wolf RPG Editor（ウディタ）游戏

桥接两个 MIT 工具（首次运行自动下载到 `bin/wolf/`）：
[UberWolf](https://github.com/Sinflower/UberWolf) 解包 `.wolf` 封包（原包改名
`*.wolf.automt.bak`，引擎自动改读明文 `Data/` 目录——无需重打包），
[WolfTL](https://github.com/Sinflower/WolfTL) 负责事件/数据库二进制与 JSON 互转。

```
python engines/wolf_extract.py <游戏目录>   # 解包 → dump → <游戏名>_extracted.json
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/wolf_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

提取 Message/Choices 指令与数据库字段值；标签/事件名等逻辑引用绝不改动。
回写后自动重新解析验证，若译文字符被存档编码丢弃会明确警告——
**Wolf 3.x 文本存储支持中文、全链路可用；Wolf 2.x 为 CP932，简体字会被丢弃**
（日文兼容译文仍可回写）。2.x 的中文汉化请改用 MTool 导出路径。
已在官方 3.728 基本系统（全链路往返）与真实 2.x 封包游戏（Misao，548 条）上验证。

### AliceSoft（.ain）游戏

AliceSoft 社作品把全部剧本装在 AI2 加密的 `.ain` 里。引擎桥接
[alice-tools](https://github.com/nunuhara/alice-tools)（GPL-2.0；命令行工具首次运行
自动下载到 `bin/alice/`、独立进程调用，不进入本项目源码）：

```
python engines/ain_extract.py <游戏目录>   # 解密+导出 → <游戏名>_extracted.json
python engines/ain_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

- 非破坏：原 `.ain` 备份为 `*.ain.automt.bak`；重建文件保持 AI2 加密头
- 回写后自动 dump 回读、逐条验证命中
- **CP932 存储限制**：简体特有字形无法存储，译文自动映射为 JIS 兼容字形
  （这→這、为→為、说→説、你→君、她→伊…）——可读的汉字体中文；仍无对应者
  替换 `？` 并在回写报告逐字计数。完整简体显示需运行时方案（如 MTool）或字库补丁

### 字幕文件（.srt / .ass / .vtt）

拖入视频目录（或单个字幕文件）即识别为「Subtitle」引擎。时间轴、VTT 头、
ASS 样式完整保留在 sidecar 里；重复台词自动去重（只翻一次、处处替换）；
送翻前剥离行内标记（`<i>`、`{\an8}`、ASS 的 `{\...}`/`\N`）。回写**非破坏性**，
输出落在原文件旁边：

```
python engines/subtitle_extract.py <目录>       # → <名>_extracted.json + <名>_subs.json
python mt_clean.py <名>_extracted.json && python mt_translate.py && python mt_apply.py <名>_extracted.json
python engines/subtitle_apply.py <目录> <名>_extracted_translated.json   # ep01.srt → ep01.zh.srt
```

编码自动探测：BOM / UTF-8 / GBK / Big5 / Shift-JIS / cp1252，输出一律 UTF-8。
未翻译的条目自动保持原文（半成品也能安全输出）；加 `--bi` 参数生成双语字幕
（译文在上、原文在下）。

### 无字幕音视频（本地 Whisper 听译）

拖入音视频文件或目录即识别为「Video / Audio」引擎。每个文件用
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) **本地**听译
（CPU int8，音频绝不上传）生成同名 `.srt`，再走上面的字幕链路；已有同名
`.srt` 的媒体直接复用。听译进度实时流进 GUI 日志区。

- 打包版通过 PATH 中的 Python 3.10+ 运行听译和漫画 OCR。GUI 可在首次使用时安装 `faster-whisper`（约 150MB）。
- 模型：首次听译自动下载并缓存（默认 `small` ≈ 244MB）；`.env` 里 `MT_ASR_MODEL`
  可换 tiny～large-v3；HuggingFace 下载慢可设环境变量 `HF_ENDPOINT=https://hf-mirror.com`
- 在音视频听译页可选择「听译语言」。选择「日本語」时会保留稍长的语音边缘，帮助识别停顿附近的轻读音节。命令行可用 `python engines/media_extract.py "视频.mp4" --source-language ja`，省略语言选项时读取 `.env` 的 `MT_SL`（默认自动识别）。
- 要重新听译时，把媒体复制到没有同名 `.srt` 的目录再提取。桌面端输出独立字幕文件。

### 漫画（图片文件夹 / CBZ）

拖入页图文件夹或 `.cbz` 即识别为「Comics」引擎。检测用**整页 + 竖切放大双跑取并集**（高分页整页检测会把图缩到上限，漏掉整列小字），
再用**白色气泡连通域补扫 + manga-ocr 双读一致校验**兜住检测器完全失明的气泡
（幻觉短语黑名单拦假阳性）；OCR 行级框先**聚成气泡级
区域**（相邻竖列合并——按真实漫画标定的阈值：同气泡列间隙 ≈8px、跨气泡 ≈30px），
每只气泡一条完整句词条，而不是碎列；翻译后 `comic_apply.py` 嵌字回写：
圆角矩形按边缘取样底色填充（气泡≈白），译文自动收缩字号绘制——竖长气泡且
目标语言为中日文时自动竖排（列从右到左）。纯符号区域（♪ 等）不送翻也不改动。
输出非破坏性：文件夹 → 同级 `原名.zh/`，档案 → 同级 `原名.zh.cbz`。

- 依赖：`pip install rapidocr-onnxruntime Pillow`（GUI 首次使用弹窗自动安装）；
  字体自动取系统 CJK 字体，`.env` 里 `MT_FONT` 可指定
- **日漫（竖排）**：装 [manga-ocr](https://github.com/kha-white/manga-ocr)
  （`pip install manga-ocr`，含 PyTorch 约 700MB + 模型约 440MB）——检测仍用
  RapidOCR，日文候选气泡由 Manga OCR 复读。在漫画翻译页选择「日本語」可启用日文识别流程。命令行可用 `python engines/comic_extract.py "漫画.cbz" --source-language ja`。
  `.env` 的 `MT_COMIC_OCR=auto` 会在日文或自动语言模式下尝试已安装的 Manga OCR，也可指定 `manga` 或 `rapid`。专用模型无法运行时会记录原因并继续使用 RapidOCR。

### SRPG Studio 游戏专用流程

```
python engines/srpg_extract.py <游戏目录>      # 自动：下载工具→解包→生成补丁→收集文本
python mt_clean.py <游戏名>_extracted.json
python mt_translate.py                # 机翻或 AI（.env 配 MT_API_TYPE=openai+模型）
python mt_apply.py <游戏名>_extracted.json
python engines/srpg_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

安全机制：原 `data.dts` 自动备份为 `.automt.bak`；消息按原始行边界切回，行数不齐
一律跳过保原文；检测到 `localization.dat`（官方本地化）自动停用，否则会覆盖自定义
翻译。已实弹验证（943MB 游戏：6985 条文本提取→26 条标记翻译→回包→再解析确认）。

### Unity 游戏

```
pip install UnityPy                        # 仅 CLI 需要；GUI 首次使用会自动弹窗安装
python engines/unity_extract.py <游戏目录>      # 扫描 assets/level/bundle → 收集文本+位置清单
python mt_clean.py <游戏名>_extracted.json && python mt_translate.py && python mt_apply.py <游戏名>_extracted.json
python engines/unity_apply.py <游戏目录> <游戏名>_extracted_translated.json
```

提取范围：TextAsset（自动识别 JSON 剧本按值提取）、MonoBehaviour 内嵌字符串
（IL2CPP 无 typetree 也可，按长度前缀扫描）、StreamingAssets 下的 .bundle
（含 Addressables / Unity Localization 字符串表）。自动排除 TMP 排版字符表
（LineBreaking 等）防破坏换行。

安全机制：写回采用**临时文件+原子替换**（绝不在产出完成前截断原文件）；每个改动
文件自动备份 `.automt.bak`；字符串按字节前缀原位重建，校验不符自动跳过。
已实弹验证（IL2CPP+Addressables 游戏：283 条提取→68 处回写→重提取标记全数找回）。

> 提示：自带部分翻译的游戏（如已装汉化补丁），提取结果会同时含有已翻与未翻条目；
> 只想补漏的话，可在 `<游戏名>_extracted.json` 里删掉已翻条目再走管线。Unity
> Localization 游戏的译文写在原语言表内（游戏选该语言显示译文）。

## MTool 互操作

`mtool_export.py` 把 OmniTrans 译文转成 MTool 的 `ManualTransFile.json`
（运行时挂载格式）——格式本就同构，导出器追加的是**键形态变体**，让 MTool
运行时拦截的键能对上：行拆分条目（选项/短行）、行首控制码剥离、全码剥离。
多出的键无害（MTool 对未命中的键回落显示原文）。

```
python engines/mtool_export.py <游戏名>_extracted_translated.json --dir <游戏目录>
```

GUI 游戏页有 **📤 导出 MTool 用 json** 按钮做同样的事。对照真实 MTool 导出
实测，变体把键覆盖率稳定拉高一截（如 MTool 键 19.1%→23.7%，纯文本键
20.3%→25.2%）——MTool 的运行时字典累积了碎片/数字/版本漂移，静态提取无法
全部对上。对 OmniTrans 支持静态回写的引擎，「④ 导入游戏」永远是 100%；
MTool 路径的最大价值在于**我们只识别、不支持的引擎**（Siglus、
ExHIBIT、Wolf、EXSTIA…）：用 MTool 导出未翻译文本 → 这里翻 → 文件放回。

## 命令行三步流程（与 GUI 等价）

```
python mt_clean.py [文件]   ① 文本清洗：控制码/换行/人名 → 〔T哈希〕记号
python mt_translate.py      ② 机翻执行器（断点可续；--seg 为分段扫尾模式）
python mt_apply.py [文件]   ③ 还原回填：校验+清理 → 输出 translated.json
```

`[文件]` 参数适用于任意引擎的 `*_extracted.json`；不传时默认读当前目录
`ManualTransFile.json`。

## 关键机制（实战踩坑沉淀）

| 机制 | 原因 |
|------|------|
| 记号=内容哈希 | 重跑、增量导出永不失效 |
| 已翻条目自动跳过 | 三步全部支持断点续跑 |
| 批量 8 条/请求 + 节流抖动 + 指数退避 | 4.7 万条跑 2.5 小时无封禁 |
| `--seg` 分段模式 | 机翻偶发丢记号；按记号切开只翻文字段后绝无可能丢 |
| 还原时计数校验 | 同一记号多次出现也能对账 |
| 括号变形容错 | 机翻会把〔〕改成【】（）、加空格、全角化——全部归一处理 |
| 清理只用 `[ \t]` | `\s` 会把真实换行吃掉（实弹项目 1258 条冤案） |
| 非法转义消毒 | 机翻注入 `\空格` `\~` 等，按引擎合法集去掉反斜杠 |
| 校验失败留空 | MTool 对空译文回退原文显示，绝不崩游戏 |

## 典型工作流

**推荐（GUI，任意引擎）**——把游戏目录拖进窗口，按「游戏汉化」页的引导走：
① 自动识别引擎 → ② 提取文本 → ③ 开始翻译 → ④ 导入游戏，每一步都有自动备份。

**MTool JSON（命令行）**：

```
1. MTool 打开游戏 → 导出 ManualTransFile.json → 拷到本目录
2. （可选）把该游戏的人名地名写进 names.txt
3. python mt_clean.py
4. python mt_translate.py          # 中断没关系，重跑即续
5. python mt_apply.py
6. 若有"记号丢失"报告：
   python mt_translate.py --seg    # 只翻剩下的顽固条目
   python mt_apply.py
7. ManualTransFile_translated.json 导回 MTool / 放回游戏目录
```

**任意引擎（命令行）**：先跑该引擎的 `<引擎>_extract.py`，对 `<游戏名>_extracted.json`
走同样三步，再跑 `<引擎>_apply.py` —— 各引擎细节见上方分节。

## 项目结构

```
mt_gui.py            上位机入口（PyInstaller 打包目标）
mt_clean.py          命令行① 清洗掩码
mt_translate.py      命令行② 机翻执行（批量）
mt_apply.py          命令行③ 还原回填
mt_config.py         配置层（.env/URL 构建/人名识别/引擎注册表）
engines/             各引擎提取/回写 + 二进制编解码
  rpg_*.py           RPG Maker MV/MZ          rvdata/rva_*.py   VX Ace/VX/XP（Ruby Marshal）
  krkr_*.py          Kirikiri（.xp3）          renpy_*.py        Ren'Py（rpyc/rpa + tl）
  tyrano_*.py        TyranoScript             srpg_*.py         SRPG Studio
  unity_*.py         Unity                     wolf_*.py         Wolf RPG（UberWolf/WolfTL）
  mtool_export.py    MTool 兼容导出
tests/               11 套自测（任意目录可跑）
names.example.txt    人名表模板
```

## 许可证

MIT
