# OmniTrans — Engine-agnostic Game Translator

**English** | [简体中文](README.zh-CN.md)

One-click game localization: drop a game folder — RPG Maker MV/MZ, VX Ace/VX/XP,
SRPG Studio, Kirikiri, Ren'Py, TyranoScript, Unity — or a folder of subtitle files
(.srt/.ass/.vtt) or raw video/audio (locally transcribed with Whisper) — the
format is auto-detected,
text is extracted, machine-translated and written back with automatic backups
(Kirikiri/Ren'Py use non-destructive overlay patches). MTool-exported
`ManualTransFile.json` files are also supported as input. Free public translation
endpoint by default — **no API key, no quota, no content filtering** — or plug in
your own DeepL/LLM API via the GUI (credentials stored in a local `.env`, never
committed).

> [MTool](https://mtool.app/) — an excellent **third-party** game translation &
> > modification tool (made by others, closed-source, mtool.app; unrelated to this
> > repository's author). This project started out automating its exported JSON files;
> > standalone engine support came later, outgrew the original name AutoMT, and the
> > tool became OmniTrans.

Validated in the field: a 70,000+ string MTool corpus; Kirikiri on three real games
(17 archives / 22,806 files / up to 44,296 segments per game); Ren'Py against the
SDK's engine-generated French translation (788/788 statement identifiers matched);
the Ruby Marshal codec passes byte-exact ground truth, 300 fuzz round-trips and
bidirectional cross-validation with the `rubymarshal` library. The Windows release tests use isolated fixtures and local translation stubs.

## Download

Get **Windows x64 Setup** from [Releases](https://github.com/luckyfun10086/OmniTrans/releases) for a per-user installation with an optional desktop shortcut. Before upgrading or uninstalling, save your work and close all OmniTrans windows. If speech recognition is still finishing, wait for it to exit and retry. Alternatively, extract the entire portable ZIP into a writable folder. The release is unsigned. Compare the download with `SHA256SUMS.txt`. **Check for updates** checks GitHub, asks before downloading and verifies the installer before offering to run it.

## Desktop workbench

The Windows build has nine sections. Press Ctrl+1 through Ctrl+9 to switch between them.

1. **Quick Translate** opens JSON and sets the source and target languages.
2. **Game Localization** extracts text from games and offers manual patching or MTool export.
3. **Video & Audio** loads existing subtitles or transcribes speech. The subtitle studio previews video, plays a cue and edits translations and timing independently for repeated lines. Export original, translated or bilingual cues as burned-in video, a switchable subtitle track, SRT or WebVTT.
4. **Comics** supports image folders and CBZ. In the proofing window drag OCR boxes on the left and lettering on the right. Resize using the lower right handle. Save edits to the extraction manifest before exporting. Re-extraction backs up changed manifests to `*_comic.json.<timestamp>.bak`. Export uses numbered paths if the destination already exists.
5. **Settings** configures the translation service and appearance. Online translation sends text to the chosen provider.
6. **Library** tracks completed translations.
7. **Review** edits JSON translation entries.
8. **Components** shows the bundled speech engine and checks the separate runtime for optional OCR, imaging and Unity dependencies. WinGet can install Python when needed. Models download on first use.
9. **Tasks** accepts multiple files. Pause at a batch or engine boundary, resume after restart and retry failed items. Double-click a record for results or errors. Queue export is optional for subtitles and comics. Patching games still requires confirmation.

Back up your local configuration, dictionaries, manifests, `mt_tasks.json` and `mt_work/` before moving the application. Caches are specific to a project and language pair.

### Windows build

Use 64-bit Python 3.10 and Inno Setup 6. Supply your local compiler path.

```powershell
python -m pip install -r requirements-build.txt
python -B scripts/build_portable.py
python -B scripts/build_setup.py --iscc "C:\Path\To\ISCC.exe"
```

The scripts validate bundled engines and produce a portable ZIP, installer and checksums in `dist/Release`. Run `python mt_gui.py` for development. Source builds include an optional additional page, so some shortcuts differ from the public build.

Run `python -B tests/verify_release.py` on Windows with FFmpeg, UnityPy, faster-whisper and the small model cached locally. Set `RENPY_SDK` to an extracted Ren’Py 8.5.3 SDK. The runner uses temporary workspaces and private desktops. Test installation, reinstallation and uninstallation with `tests/verify_setup.ps1` on an account without an existing installation or OmniTrans shortcuts.


## Privacy & Security Design

- **API credentials** belong on your machine. Keep real keys out of code and issue reports.
- **Personal config isolated**: endpoint URL / API key / header live in `.env`
  (excluded by `.gitignore`)
- **Local data isolated**: `mt_work/` workdirs, `names.txt`, `ManualTransFile*.json`
  game texts are gitignored. Translation sends text to your selected provider. Choose a trusted local service for private content.
- Before publishing your fork: `git status` should never list `.env`, `mt_work/`, or any json

## Translation APIs (two kinds)

Pick an **API type** in the GUI panel, fill in the fields, **Save to .env**.

### Type 1 — MT (traditional machine translation, `MT · GET`)

GET-template endpoints using `{sl}` / `{tl}` / `{q}` placeholders:

```
https://api.example.com/translate?source={sl}&target={tl}&text={q}
```

Supported / tested:

| Service | How |
|---------|-----|
| **Built-in free endpoint** (Google) | leave the default URL — no key, batched 8 strings/request, basic quality |
| **LibreTranslate** (self-host / public) | `https://libretranslate.com/translate?q={q}&source={sl}&target={tl}` + API key header `X-api-key` |
| **MyMemory** | `https://api.mymemory.translated.net/get?q={q}&langpair={sl}|{tl}` |
| **DeepLX** (self-hosted DeepL proxy) | `http://localhost:1188/translate?text={q}&source_lang={sl}&target_lang={tl}` |
| Any other GET API | craft the URL with the three placeholders; response auto-detected (Google list / `translations[]` / `translatedText` / plain text) |

### Type 2 — AI translation (`AI · OpenAI`)

OpenAI-compatible **chat/completions** endpoints (POST + JSON). Fill the full URL, your
API key and a model name — quality is dramatically better than MT, at API cost:

| Service | URL | Model example |
|---------|-----|---------------|
| **DeepSeek** | `https://api.deepseek.com/chat/completions` | `deepseek-chat` |
| **OpenAI** | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |
| **Kimi (Moonshot)** | `https://api.moonshot.cn/v1/chat/completions` | `moonshot-v1-8k` |
| **智谱 GLM** | `https://open.bigmodel.cn/api/paas/v4/chat/completions` | `glm-4-flash` |
| **OpenRouter** (Claude/Gemini/…) | `https://openrouter.ai/api/v1/chat/completions` | `anthropic/claude-3.5-haiku` |
| **Gemini** (OpenAI-compat) | `https://generativelanguage.googleapis.com/v1beta/openai/chat/completions` | `gemini-2.0-flash` |
| **Ollama** (local, no key) | `http://localhost:11434/v1/chat/completions` | `qwen2.5:7b` |

**Error prompts & sensitive-word fallback**: connection problems are classified into
three kinds with clear bilingual messages — *fatal* (401 wrong key / 402 insufficient
balance / 404 bad model: stops immediately with a dialog, no wasted retries), *skip*
(content blocked by the provider's safety policy), and *retry* (429 rate-limit / network
hiccups: automatic backoff). By default the desktop and command-line tools skip
rejected text without sending it to another service. Existing configurations retain
their explicit preference. Set `MT_FALLBACK=0` to keep this protection enabled.

The **AI mode batches 24 strings per request** (id-aligned JSON with equal-length
validation and graded fallback to per-string), and optionally attaches the
neighbouring 2 lines as read-only context for tone/person consistency
(`MT_CONTEXT=0` to disable).

Equivalent `.env` keys are documented in [`.env.example`](.env.example).

## Proper-Noun Handling

### names.txt (optional, always takes priority)

One entry per line, two forms:

```
Alice=爱丽丝       masked, then restored as the Chinese translation (recommended)
Wonderland=仙境
Bob               masked, kept as-is
```

Masked terms are never machine-translated — **MT can never turn "Alice" into something
random** — and the `=` form guarantees a uniform translated name throughout.

### Automatic detection (zero-config, per-language, toggleable)

Without a names.txt, OmniTrans detects proper nouns per source language and keeps them
consistent across the whole file:

| Source language | Method | Notes |
|-----------------|--------|-------|
| Latin-script (en, …) | Capitalization statistics + built-in common-word list | Names are almost always capitalized and never lowercase; common words appear both ways and are filtered, incl. habitually-capitalized words like *thanks/doctor* |
| **Japanese** | Repeated katakana runs | JRPG character names are almost always katakana (アリス、リチャード) — a hard signal; ships with a game-term stoplist (ダメージ/スキル etc.) |
| Russian & inflected | Capitalized-prefix clustering | Case variants (Алиса/Алису/Алисе) cluster into one name |
| Chinese / Korean | Skipped | No case/kana signal — the log suggests using names.txt |

Detected words and their counts are listed in the log for full transparency.
**Don't want this?** Uncheck "Auto-detect names" in the GUI (persisted via Save to .env),
or use `--no-auto-names` / `MT_AUTO_NAMES=0`. Names are then machine-translated like any
other text (more natural renderings, consistency not guaranteed). Manual names.txt entries
work in every mode.

## Standalone Engine Localization (no MTool needed)

**Supported engines:**

| Engine | Data location | Status |
|--------|---------------|--------|
| **Wolf RPG Editor** (ウディタ) | `Data.wolf` / `Data/` | ✅ supported — bridges UberWolf+WolfTL (MIT, auto-downloaded); Wolf 3.x fully writable; 2.x (CP932) auto-rewrites via the simplified→JIS-glyph mapping (readable kanji-form Chinese, unmappable chars reported) |
| **AliceSoft** (.ain) | `*.ain` in the game root | ✅ supported — bridges [alice-tools](https://github.com/nunuhara/alice-tools) (GPL-2.0 CLI, auto-downloaded, kept as a separate process); decrypts AI2-encrypted AIN, writes back with the encryption preserved; Chinese is stored via CP932 with an automatic simplified→JIS-glyph mapping (readable kanji-form Chinese; unmappable chars become `？` and are reported) |
| RPG Maker **MZ** | `data/` | ✅ fully supported |
| RPG Maker **MV** | `www/data/` (or `data/` in some distributions) | ✅ fully supported |
| **RPG Maker VX Ace / VX / XP** | `Data/*.rvdata2` (VX: `.rvdata`, XP: `.rxdata`) | ✅ fully supported — pure-Python Ruby Marshal 4.8 codec, byte-exact round-trip |
| **SRPG Studio** | `data.dts` (with `runtime.rts`/`environment.evs`) | ✅ fully supported — bridges [SRPG-ToolBox](https://github.com/Sinflower/SRPG-ToolBox) (MIT), auto-downloaded on first run |
| **Kirikiri / KAG** (.xp3) | `data.xp3` + `patch*.xp3` | ✅ fully supported — all archives parsed in mount order; write-back is a **non-destructive overlay patch** |
| **Ren'Py** (6.99+/7/8) | `game/*.rpa`, `game/*.rpyc` | ✅ fully supported — generates official `game/tl/<lang>/` packages (non-destructive) |
| **TyranoScript** | `data/scenario/*.ks` | ✅ fully supported |
| **Unity** (TextAsset scenarios / MonoBehaviour strings / Addressables & Localization bundles) | `*_Data` + `StreamingAssets/**/*.bundle` | ✅ supported (needs UnityPy — the GUI offers to install it on first use; strings compiled into DLLs are out of scope) |
| **Subtitles** (.srt / .ass / .vtt) | any folder containing subtitle files | ✅ supported — dedup + timeline-preserving write to `name.zh.srt` next to the originals (non-destructive) |
| **Video / Audio** (no subtitles) | `.mp4` `.mkv` `.ts` … / `.mp3` `.m4a` … | ✅ supported — local Whisper transcription (faster-whisper) generates the `.srt`, then the subtitle flow takes over; existing same-name `.srt` files are reused, never re-transcribed |
| **Comics** (image folders / `.cbz`) | folders of page images, `.cbz` | ✅ supported — local OCR ([rapidocr-onnxruntime](https://github.com/RapidAI/RapidOCR)) → translate → Pillow lettering (vertical text in tall boxes for zh/ja, auto font sizing); output to a sibling `name.zh/` folder or `name.zh.cbz`, originals untouched |

Detected but not (yet) supported: SiglusEngine (Key), ExHIBIT,
NScripter, EXSTIA — dropping such a folder tells you which engine it is and
what to use instead.

MV/MZ store all game text as plain JSON (`Map*.json`, `CommonEvents.json`,
`Troops.json`, …) — OmniTrans reads and patches them directly, no third-party tool
required.

```
python engines/rpg_extract.py <game-folder>     # → game.extracted.json
python mt_clean.py game.extracted.json  # ① mask
python mt_translate.py                  # ② translate (resumable)
python mt_apply.py game.extracted.json  # ③ restore → game.extracted_translated.json
python engines/rpg_apply.py <game-folder> game.extracted_translated.json   # write back
```

What gets extracted: dialogue (code 401, consecutive lines merged into one block for
better quality), scrolling text (405), choices (102), actor name/nickname changes
(320/324), map display names — from `Map*.json`, `CommonEvents.json`, `Troops.json`.

Safety: `rpg_apply.py` backs up originals to `data_backup/` first, only replaces
exact-match blocks, and skips any block whose translated line count doesn't match —
the game can never be corrupted by a bad translation.

### RPG Maker VX Ace / VX / XP games

`.rvdata2` files are Ruby Marshal 4.8 dumps. OmniTrans ships a pure-Python,
zero-dependency Marshal codec (`rvdata.py`) that round-trips **byte-exact** —
verified against hand-crafted ground-truth byte vectors, 300 random-tree fuzz
cases, and bidirectional cross-validation against the `rubymarshal` library.

```
python engines/rva_extract.py <game-folder>     # dialogue/choices/rename/map names/skill & item text
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/rva_apply.py <game-folder> <game>_extracted_translated.json
```

Safety: only exact-match blocks are replaced (line-count mismatch keeps the
original), `Scripts`/`System` are never touched, every modified file is backed
up to `Data_backup/`, and each written file is re-parsed before the atomic
replace. Translations mutate strings in place, so Marshal link/symbol tables
can never shift.

### Kirikiri (吉里吉里) games — ADV visual novels

All `*.xp3` archives are parsed in mount order (later archives override earlier
ones — `data.xp3` → `patch001.xp3` → …), covering v1/v2 headers, secondary
indexes, zlib & raw index chunks, and three different packer layouts (verified
on real games). KAG `.ks` scripts (CP932 / UTF-16LE / UTF-8) are extracted
line-by-line: text outside `[tags]`, skipping comments, labels, `@` commands
and embedded TJS (`iscript`/`macro`) blocks.

```
python engines/krkr_extract.py <game-folder>    # → <game>_extracted.json (e.g. 44,296 segments from a real game)
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/krkr_apply.py <game-folder> <game>_extracted_translated.json
```

Write-back is **non-destructive**: only the modified `.ks` files are packed into
`patch_zz_omnitrans.xp3` which mounts last and overrides the originals — delete
that one file to uninstall. If Chinese text doesn't fit a CP932 script's
encoding, the file is upgraded to UTF-16LE+BOM automatically (`--keep-enc` to
skip such files instead).

### Ren'Py games

Reads `.rpa` archives (RPA-2.0/3.0) and `.rpyc` bytecode (the RPC2 format used
by Ren'Py 6.99+/7/8) with a restricted, code-execution-free unpickler.
Dialogue comes from `TranslateSay`/`Say` nodes **with the engine's own
translation identifiers**; menu choices and `_()` strings are collected too.

```
python engines/renpy_extract.py <game-folder>   # → <game>_extracted.json
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/renpy_apply.py <game-folder> <game>_extracted_translated.json [language]
```

`renpy_apply.py` generates an **official translation package** in
`game/tl/<language>/omnitrans_script.rpy` (default language `chinese`) —
`translate <lang> <identifier>:` blocks for dialogue plus a
`translate <lang> strings:` block for choices/UI text. Switch the language
in-game (Preferences → Language) to see it; delete the folder to uninstall.
No game file is ever modified.

Validated against the SDK's engine-generated French translation of the tutorial
game: all 788 statement identifiers matched, regenerated blocks are identical
to the official ones.

### TyranoScript games

```
python engines/tyrano_extract.py <game-folder>  # data/scenario/*.ks + character names from system json
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/tyrano_apply.py <game-folder> <game>_extracted_translated.json
```

Text segments outside `[tags]` are extracted (comments/labels/speaker
lines/macro & eval blocks skipped, `[link]` choice text included) and written
back with exact in-line replacement; each original file is backed up as
`*.automt.bak`.

### Wolf RPG Editor (ウディタ) games

Bridges two MIT tools (auto-downloaded to `bin/wolf/` on first run):
[UberWolf](https://github.com/Sinflower/UberWolf) unpacks `.wolf` archives
(originals renamed `*.wolf.automt.bak`; the engine then reads the plain
`Data/` folder — no repacking needed) and
[WolfTL](https://github.com/Sinflower/WolfTL) converts the event/database
binaries to JSON and back.

```
python engines/wolf_extract.py <game-folder>   # unpack → dump → <game>_extracted.json
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/wolf_apply.py <game-folder> <game>_extracted_translated.json
```

Extracts Message/Choices commands plus database names/values; labels and
event-name references are never touched. Apply verifies the patched data by
re-parsing it and warns if translation characters were dropped by the
archive's encoding — **Wolf 3.x accepts Chinese end-to-end; Wolf 2.x is
CP932 and drops Simplified Chinese characters** (Japanese-compatible
translations still apply). For 2.x Chinese localization use the MTool
export path instead. Verified on the official 3.728 base system (full
round-trip) and a real packed 2.x game (Misao, 548 strings).

### AliceSoft (.ain) games

AliceSoft titles store everything in an AI2-encrypted `.ain` script. The engine
bridges [alice-tools](https://github.com/nunuhara/alice-tools) (GPL-2.0; the CLI is
downloaded to `bin/alice/` on first run and invoked as a separate process, so it
never enters this project's source):

```
python engines/ain_extract.py <game-folder>   # decrypt+dump → <game>_extracted.json
python engines/ain_apply.py <game-folder> <game>_extracted_translated.json
```

- Non-destructive: the original `.ain` is backed up as `*.ain.automt.bak`;
  the rebuilt file keeps the AI2 encryption header.
- After applying, the dump is read back and every entry verified.
- **CP932 storage limit**: simplified-Chinese-only glyphs cannot be stored, so
  translations are auto-mapped to JIS-compatible glyphs (这→這、为→為、说→説、
  你→君、她→伊…) — readable kanji-form Chinese; anything still unmappable becomes
  `？` and the apply report counts every lost char. Full simplified display needs
  a runtime hook (e.g. MTool) or a font patch.

### Subtitle files (.srt / .ass / .vtt)

Drop a video folder (or a single subtitle file) — recognized as the *Subtitle*
engine. Timelines, VTT headers and ASS styles are preserved via a sidecar file;
duplicate lines are deduplicated (translated once, replaced everywhere); inline
tags (`<i>`, `{\an8}`, ASS `{\...}`/`\N`) are stripped before translation.
Writing back is **non-destructive** — output lands next to the originals:

```
python engines/subtitle_extract.py <folder>    # → <name>_extracted.json + <name>_subs.json
python mt_clean.py <name>_extracted.json && python mt_translate.py && python mt_apply.py <name>_extracted.json
python engines/subtitle_apply.py <folder> <name>_extracted_translated.json   # ep01.srt → ep01.zh.srt
```

Encoding auto-detection: BOM / UTF-8 / GBK / Big5 / Shift-JIS / cp1252 —
output is always UTF-8. Untranslated entries keep the original text, so
partial translations are safe to apply. Pass `--bi` for bilingual subtitles
(translation on top, original below).

### Video / audio without subtitles (local Whisper transcription)

Drop a media file or a folder of media to open the *Video/Audio* engine.
Each file is transcribed **locally** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(CPU, int8 — audio never leaves the machine) into a same-name `.srt`, which
then flows through the subtitle pipeline above. Files that already have a
same-name `.srt` are reused as-is. Progress streams live into the GUI log.

- Both Windows builds include `faster-whisper` for single files and queued jobs. Transcription requires no system Python or manual package installation. Comic OCR still uses a separate Python runtime.
- Model: downloaded automatically on first transcription and cached
  (`small` ≈ 486 MB by default); pick `tiny`…`large-v3` via `MT_ASR_MODEL` in
  `.env`. Slow HuggingFace downloads? Set `HF_ENDPOINT=https://hf-mirror.com`
- Choose the speech language on the Video & Audio page. Selecting Japanese keeps slightly more audio around short pauses. For CLI use, run `python engines/media_extract.py "video.mp4" --source-language ja`. Without the flag, the CLI reads `MT_SL` from `.env` and defaults to automatic detection.
- To transcribe again, copy the media to a folder without a matching `.srt` and extract it there. The source and earlier exports are preserved.

#### Video export

In **Video & Audio**, select the video and use **④ Export**. You can reuse an existing `_extracted_translated.json`. If the SRT was moved, a matching `_subs.json` beside the translation can restore its timing. Click **Show in folder** and play the new file.

| Mode | Example output | Playback |
| --- | --- | --- |
| Burned-in MP4 (default) | `episode.zh.hard.mp4` | Always visible. H.264 re-encoding takes time and disk space. |
| Soft subtitles MKV | `episode.zh.soft.mkv` | Copies video and audio and adds a switchable SubRip track. Use an MKV-compatible player. |
| Subtitle file | `episode.zh.srt` | Load manually in your player. Standalone subtitles retain their format. |

Repeated exports get numbers such as `episode.2.zh.hard.mp4`. Audio and standalone subtitle inputs only create subtitle files. Link a video in the studio to export edited cues in all three modes. Save SRT or WebVTT to keep an editable copy. Set **Auto-export media and comics** and choose the video mode before adding queue items.

Windows builds include the video runtime. No separate FFmpeg installation is needed. For source builds run `python engines/subtitle_apply.py episode.mp4 episode_extracted_translated.json --mode hard`. CLI choices are `hard`, `soft` and `external`. Omitting the flag keeps the existing CLI subtitle-file behavior.

### Comics (image folders / CBZ)

Drop a folder of page images or a `.cbz` — recognized as the *Comics*
engine. Detection runs the full page **plus two upscaled full-width slices**
(high-resolution pages get downscaled by the detector and drop whole columns
of small text), plus a **white-bubble connected-component sweep** with
dual-read manga-ocr consistency verification (and a hallucination-phrase
blocklist) to catch bubbles the detector is entirely blind to; OCR line boxes are clustered
into **bubble-level regions** (adjacent vertical columns merge, calibrated on
real manga: same-bubble gaps ≈8px vs cross-bubble ≈30px), so each bubble
becomes one full-sentence entry instead of fragmented columns. After
translation, `comic_apply.py` lettering-renders each bubble: a rounded
rectangle filled with the border-sampled color (bubbles ≈ white), then the
auto-sized translation — tall bubbles with zh/ja text render vertically
(columns right-to-left). Symbol-only regions (♪ etc.) are neither translated
nor touched. Output is non-destructive: a sibling `name.zh/` folder, or
`name.zh.cbz` for archives.

- Dependencies: `pip install rapidocr-onnxruntime Pillow` (GUI prompts on
  first use); the font is picked from system CJK fonts, override via
  `MT_FONT` in `.env`
- **Japanese manga (vertical text)**: install [manga-ocr](https://github.com/kha-white/manga-ocr)
  (`pip install manga-ocr`, bundles PyTorch ~700MB + a ~440MB model) —
  RapidOCR locates the text and Manga OCR rereads likely Japanese bubbles. Choose Japanese on the Comics page or run `python engines/comic_extract.py "comic.cbz" --source-language ja`.
  `MT_COMIC_OCR=auto` uses the installed Manga OCR model for Japanese or automatic language selection. Set `manga` or `rapid` to choose a mode explicitly. If Manga OCR fails, the app logs the reason and uses RapidOCR.

### SRPG Studio games

```
python engines/srpg_extract.py <game-folder>   # auto: download tool → unpack → patch → collect
python mt_clean.py <game>_extracted.json
python mt_translate.py                 # MT or AI (set MT_API_TYPE=openai + model in .env)
python mt_apply.py <game>_extracted.json
python engines/srpg_apply.py <game-folder> <game>_extracted_translated.json
```

Safety: original `data.dts` is backed up to `.automt.bak`; messages are re-chunked on
original line boundaries (mismatched line counts are skipped, original kept); if
`localization.dat` (official localization) is present it is disabled automatically —
it would otherwise override custom translations. Battle-tested on a 943 MB game
(6,985 strings extracted → 26 marker translations applied → repacked → re-parsed
to confirm).

### Unity games

```
pip install UnityPy                       # only for CLI use; the GUI installs it on demand
python engines/unity_extract.py <game-folder>     # scan assets/levels/bundles → strings + manifest
python mt_clean.py <game>_extracted.json && python mt_translate.py && python mt_apply.py <game>_extracted.json
python engines/unity_apply.py <game-folder> <game>_extracted_translated.json
```

Covers: TextAssets (JSON scenario files parsed value-by-value), strings embedded in
MonoBehaviour data (works even for IL2CPP builds without typetrees, via length-prefix
scanning), and `.bundle` files under StreamingAssets (incl. Addressables and Unity
Localization string tables). TMP layout tables (LineBreaking etc.) are auto-excluded.

Safety: writes go to a temp file first and are swapped in atomically (originals are
never truncated before the new data is fully produced); every modified file is backed
up to `.automt.bak`; byte-prefix rebuilds are validated and skipped on mismatch.
Battle-tested on an IL2CPP + Addressables game (283 strings extracted → 68 patched →
re-extraction found every marker back).

> Tip: for games that ship with a partial translation patch, the extraction contains
> both translated and untranslated strings — delete the already-translated entries
> from `<game>_extracted.json` to translate only the remainder. For Unity Localization
> games the translation is written into the source-language table (select that
> language in-game to see it).

## MTool interop

`mtool_export.py` converts an OmniTrans translation into a MTool
`ManualTransFile.json` (runtime-overlay format) — the output format is
identical; what the exporter adds are **key-form variants** so MTool's
runtime-intercepted keys can match: line-split entries (choices/short lines),
leading-control-code-stripped, and all-codes-stripped forms. Extra keys are
harmless (MTool falls back to the original text for unmatched keys).

```
python engines/mtool_export.py <game>_extracted_translated.json --dir <game-folder>
```

The GUI's Game tab has an **📤 Export for MTool** button doing the same.
Measured against real MTool exports, variants raise key coverage by a
stable margin (e.g. 19.1%→23.7% of MTool keys, 20.3%→25.2% of text-only
keys) — MTool's runtime dictionary accumulates fragments/numbers/version
drift that static extraction can't match. For engines OmniTrans writes
back directly, the static ④ Apply is always 100%; the MTool path is most
valuable for engines we detect but don't support (Siglus,
ExHIBIT, Wolf, EXSTIA…): export untranslated text from MTool, translate
it here, put the file back.

## CLI (equivalent to the GUI)

```
python mt_clean.py [file]     ① clean & mask: codes/newlines/names → 〔Thash〕 tokens
python mt_translate.py        ② translate: batched endpoint requests (resumable)
python mt_apply.py [file]     ③ restore: unmask → validate → clean → write output
```

`mt_translate.py --seg` retranslates stubborn strings segment-wise (tokens can never be
lost). The optional `[file]` argument works for any engine's `*_extracted.json`; it
defaults to `ManualTransFile.json` in the current directory.

## Key Mechanisms (battle-tested)

| Mechanism | Why |
|-----------|-----|
| Content-hash tokens 〔Txxxxxxxx〕 | Re-runs and incremental exports never invalidate prior work |
| Skip already-translated entries | Every stage is resumable |
| 8 strings/request + throttle + backoff | 47k strings in 2.5h without bans |
| `--seg` segment-wise mode | MT occasionally drops tokens; splitting on tokens makes that impossible |
| Count-based token validation | Catches lost/duplicated tokens even when the same token appears twice |
| Bracket-variant tolerance | MT normalizes 〔〕 to 【】（）[], adds spaces, fullwidth chars — all normalized back |
| Cleanup uses `[ \t]` only | `\s` eats real newlines (1,258 entries lost to this in testing) |
| Invalid-escape sanitization | MT injects `\ ` `\~` etc.; stripped against the engine-valid set |
| Failed entries stay empty | MTool falls back to the original text — never breaks the game |

## Typical Workflow

**Recommended (GUI, any engine)** — drop the game folder into the window and follow
the guided Game Localization tab: ① engine detected → ② Extract text → ③ Translate
→ ④ Apply to game. Backups are automatic at every step.

**MTool JSON (CLI)**:

```
1. MTool → export ManualTransFile.json → copy into this folder
2. (optional) put the game's names/places into names.txt
3. python mt_clean.py
4. python mt_translate.py          # interrupt anytime, rerun to resume
5. python mt_apply.py
6. If "token lost" entries are reported:
   python mt_translate.py --seg    # retries only the stubborn ones
   python mt_apply.py
7. Import ManualTransFile_translated.json back into MTool
```

**Any engine (CLI)**: run the engine's `<engine>_extract.py`, then the same three
pipeline steps on `<game>_extracted.json`, then `<engine>_apply.py` — see the
per-engine sections above.

## Project layout

```
mt_gui.py            GUI entry point (PyInstaller target)
mt_clean.py          CLI stage 1: clean & mask
mt_translate.py      CLI stage 2: translate (batched)
mt_apply.py          CLI stage 3: restore & validate
mt_config.py         config layer (.env, URLs, name detection, engine registry)
engines/             one extractor/applier pair per engine + binary codecs
  rpg_*.py           RPG Maker MV/MZ          rvdata/rva_*.py   VX Ace/VX/XP (Ruby Marshal)
  krkr_*.py          Kirikiri (.xp3)          renpy_*.py        Ren'Py (rpyc/rpa + tl)
  tyrano_*.py        TyranoScript             srpg_*.py         SRPG Studio
  unity_*.py         Unity                     wolf_*.py         Wolf RPG (UberWolf/WolfTL)
  mtool_export.py    MTool-compatible export
tests/               11 self-test suites (run from anywhere)
names.example.txt    names.txt template
```

## License

MIT
