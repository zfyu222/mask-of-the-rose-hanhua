# Mask of the Rose 汉化项目

## 游戏信息

- 原名：Mask of the Rose
- 中文名：玫瑰假面（暂译）
- 开发与发行：Failbetter Games
- 发售：2023 年 6 月 8 日，Steam、GOG、Nintendo Switch。 [官方发行公告](https://www.failbettergames.com/news/mask-of-the-rose-is-out-now)
- 原语言：英语。Steam 版提供英语界面与字幕。 [Steam 商店](https://store.steampowered.com/app/1769980/mask_of_the_rose/)
- 本机版本：Steam Windows build 20303873，Unity 2021.3.22，Mono 后端。剧情使用 Ink，资源使用 Addressables。

## 游戏简介

维多利亚时代的伦敦坠入地下，蝙蝠和新主人接管了城市。玩家在这里担任人口普查员，与各色居民结交，并在死者本人的协助下调查坠落后的第一宗谋杀案。换装与人物背景会改变可用的对话选项，故事编排玩法还可用来推演案情或编写爱情故事。官方标注含奇幻暴力与性主题。 [Failbetter Games 游戏页](https://www.failbettergames.com/games/mask-of-the-rose)

## 汉化目标

- 简体中文。覆盖剧情、界面、物品、故事编排和可确认的贴图文字。
- 图片文字翻译已启用，配置见 `localization_project.json`。

## 技术栈

| 环节 | 工具 | 版本 |
|------|------|------|
| 提取 | UnityPy、dnSpy、Mono.Cecil | UnityPy 1.25.4、Mono.Cecil 0.10.4 |
| 翻译 | 共用翻译工作流 | API 后端，术语提取与语义审校后冻结 |
| 回填 | UnityPy、Mono.Cecil、TextMeshPro | Addressables 本地包、Windows 微软雅黑后备字体 |

## 文本提取

- 以 Addressables `content_assets_all.bundle` 中的 `introduction` TextAsset 为剧情原文。与随安装附带的 `StreamingAssets/introduction.json` 解析内容相同，游戏加载入口实际读取 Addressables。
- `python tools/localize.py extract` 提取 66,094 条，包括 55,368 条 Ink 文字片段、650 条序列化界面及资源字段、11 条托管界面字串，以及人口普查、地图、称谓、成就与故事编排表。
- 单列 CSV 旁保存逐字段路径与源文 SHA-256 的 `.mapping.json`，同形原文仍独立。上下文文件记录 Ink 节点、说话人、资源及用途。Ink 角色前缀、选项控制标记与场景指令由回填结构保留。
- `tools/managed_text.ps1` 定位直接送入文本组件以及已核对的格式字符串。回填按 DLL、方法元数据令牌和指令索引核对原始字串。
- Ink 过滤规则保存经代码核对的场景参数、故事委托 ID、角色姿势与调试断言等控制字串。正式翻译初始配置保留 `$$...$$`、角色标记、富文本和命名模板变量。
- 空资源或运行时合成的界面文字，以及 Ink 表达式中的标识符与片段，需要在回填后按实际游戏界面核验。故事委托约束 JSON 中已抽查的 Domains 和 Edges 是逻辑键。

## 图片文字提取

- `tools/export_images.py` 导出 602 张 Texture2D，记录包、序列化文件和 path ID。图片快照去重后为 585 张。字体图集、尺寸不足 8 像素及空贴图共排除 100 项，解码失败 0 项。
- PP-OCRv6 medium 在 CUDA 上扫描 585 张。Qwen3-VL 8B 在本机复核 190 张，包括 30 张负样本或弱信号抽查。395 张未进入复核，以分流记录保留。
- 逐张查看裁决队列 163 张，确认 66 张含可见文字，导出 68 条原文和 106 个位置，队列内无未决项。范围包括标题、季节标识、招牌、界面插图、键位与制作标识。已确认文字及其证据定位保存在根目录图片文本 CSV 和映射中。
- 图片翻译使用 `TranslateFiles/image-text/` 的独立状态。键位、衣物编号和第三方标志的字样原样保留。

## 翻译

- 逐资源字段准备独立记录。配置、术语、任务、校验和执行记录位于 `TranslateFiles/`。
- 台词语体体现人物身份和场合。Ink 动态拼接片段保持句法功能，故事编排模板保留键、插值与标签。
- 正文 66,094 条，冻结 933 个术语和保护项。150 条试译通过。正文完成 670 批草稿、全量程序检查、独立润色和独立语义审校。最终裁决完成两轮，正式单列译文为 `mask-of-the-rose_text_translated.csv`，与源文逐条对齐。
- Ink 人物标记、舞台指令、运行参数、富文本、物理换行和故事编排命名变量按源文语境保护。脚本识别为可见界面文字的方括号标签已单独翻译。定向用词依据见 `TranslateFiles/config/text_syntax_profiles.json`。导出检查的源文和译文哈希、术语表版本和审校结论记录在 `TranslateFiles/reports/final_validation.json`。
- 混英扫描生成 4,155 条候选记录，包括富文本标签、控制参数和专名。实机检查继续关注可见原文和动态拼接。
- 图片译文 68 条，独立润色与审校通过，结构和术语检查无失败项。正式译文为 `mask-of-the-rose_images_text_translated.csv`。

## 回填

- `tools/localize.py repack` 按资源字段回填。重建 Addressables 本地包时同步目录中的包大小和相关 CRC 选项。
- `tools/build_font.ps1` 以 Windows 内置微软雅黑为 TextMeshPro 后备字体，原字体继续负责原有字形。
- `tools/install_local.py` 校验目标与载荷哈希，在单独目录保留原件。安装、重复安装和两次还原已在隔离目录通过。
- 本机首测版使用 UnityPy 1.25.4 和 Mono.Cecil 回填。重开实际构建产物后逐条核对 55,368 个剧情片段、9,865 个表格字段、200 行列表和演职员文本、650 个 Unity 界面字段及 11 个程序集文字。对照贴图逐像素验证 15 个 Unity 对象。游戏自带 Ink 运行库成功加载正式回填剧情，初始状态结构与原版一致。
- 文本字体回退使用 Windows 微软雅黑，已确认覆盖译文里的 3,583 个汉字，并用 Mono.Cecil 核对 TextMeshPro 的回退调用。贴图使用 Noto Serif SC。
- 已同步到本机 Steam 目录，安装涉及 55 个文件，重复校验 55 个文件均匹配且无需改写。载荷和原件备份分别保存在 `_work/local-test-01/` 和 `_work/local-test-01-original/`。安装入口只访问此游戏的资源和程序集文件，存档与设置可照常使用。
- 2026-12-05 本机修复新游戏黑屏。现场日志显示开场的 Ink 调用 `LoadSceneZoomedTo` 将内部标识 `Intro` 变成了「简介」，注册表无法定位该场景。回填和回读现在保护场景加载参数。修复版还原 1 处误译，核对 1,122 个场景调用参数与原版一致，并重新安装剧情包及 Addressables 目录。55 个安装目标的哈希均通过复核。
- 同日扩大回查到人物识别条件、案件槽位、剧情补丁、地点令牌、角色姿态及命令参数，累计还原 v1.0 中误译的 44 处内部值。修复载荷核对了 1,210 条 Ink 命令、1,122 个场景参数及另外 228 个内部片段，并用游戏的 Ink 运行库重放了开场跳转。
- 补译启动时的自动存档提示。该文字位于嵌套 Addressables 包 `scenes_scenes_assets/scenes/title/autosavemessage.unity.bundle` 的 TextMeshPro 对象。回填同时更新目录记录，回读核对完整对象及微软雅黑字形。扩展修复已同步本机，56 个安装目标哈希匹配，启动提示的画面待复测。
- 角色创建概要页从 Ink 的 `character_creation_summary` 读取 4 个 `SummarySection` 枚举名。首发载荷误译了 `Cameo` 与 `Backstory`，点击这两个区域会触发异常，随后确认按钮和键盘提交都因提交状态被锁住而失效。按节点保护 4 个内部标识，实际 Ink 运行库验证了背景重选与确认后的 Cityscape 跳转。另补译 6 种出身正文和 3 条锁定说明，按资源定位与源文哈希回填，保留背景 ID、富文本标签及换段。
- 回查游戏程序如何处理 Ink 选项后，恢复常规地图的 14 处地点标识和测试地图的 13 处标识。地图通过自己的资源显示地点译名，阁楼菜单标识和笔记本元数据按原版校验。
- 恢复四种关系目标的内部值与默认值，角色概要页通过独立的显示逻辑输出中文。恢复默认目标的 `null` 标识。对三名人物的称谓与佩奇斯的普查问句，9 处比较同时识别原值与已使用过的中文值，兼容旧存档中的相关值。
- 用游戏的 Ink 运行库对照重放地图选项和四种关系目标，并验证条件匹配拒绝无关值。托管程序集的显示函数分别验证了原始值和已存中文值。回读校验同时覆盖未映射的 Ink 控制结构。修复载荷同步本机后逐项核对 56 个文件，地图画面和后续剧情需继续实测。
- 出身页现场日志记录 `BackstorySelection.OnMainButtonClicked` 抛出空引用异常。出身、肖像、姓名与头衔的提交现在先写入选择，再锁定按钮并隐藏仍存在的提交提示。概要页先查找 Ink 选项，再锁定按钮，并修正查找失败时的枚举日志。托管处理函数通过 JIT 检查，Ink 回放覆盖六种出身进入姓名页及重选出身返回概要。已更新本机程序集，56 个文件校验通过，实际点击仍待复测。
- 阁楼「睡前接待访客」现场停在动态指令 `@char 格里兹.愉悦 pose:Default`，角色注册表无法查到该模型。回填保护模型变量、`TitleMood` 表情名和动态姿态值，52 个模型输出位置兼容旧存档的中文值。校对 1,210 条命令的静态片段，并用实际自动存档的 Ink 状态重放 `griz_arrival`，确认输出 `@char Griz.Amused pose:Default`。
- 「相识」名单在 Ink 的显示名函数补充缺失昵称，验证 21 个角色选项均显示中文，人物数据仍按原 ID 查找。更新本机剧情资源及目录，56 个文件通过哈希校验，原自动存档校验一致。
- 对照原版回查动态拼接的 Ink 指令，核对场景、音乐、任务、令牌等参数所用的变量和函数。本次扫描未发现新的参数误译。
- 衣柜返回的现场日志记录重复切换到 `Top` 导致异常。衣柜、地图和阁楼主流程共 12 个入口现在按当前状态接收操作。离线用原版程序集复现衣柜异常，再用修复版回放 12 组有效与重复操作，确认有效切换各执行一次。回读验证覆盖全部 57 个安装文件，游戏内画面和后续流程待实测。
- 普查任务的现场日志记录 `Scene '庭院' is not in the scene registry`。场景编号经 Ink 的 `map_goals` 传入换装后的场景加载，原先的校验漏过了这条传参路径。恢复 19 个误译的场景编号，新增从回填包独立读回 40 处地图任务的场景和音乐参数校验。场景加载兼容旧存档状态里的中文编号。
- 普查任务与对白的通用姓名取值复用中文简称，离线核对 21 个动态姓名，并用现场自动存档重放「找哈吉特做人口普查 → 确认服装 → 加载 `Courtyard`」。更新本机剧情包和 Addressables 目录后复核 57 个文件及存档哈希。游戏内进入庭院仍待实测。
- 继续回查跨节点传递的内部值，恢复 17 处地点解锁编号和 5 处小说委托的分类后缀。回读校验比较原版和成品的 43 处地点解锁参数、8 处小说分类赋值及 40 处地图旅行参数。用原版 Ink 运行库对照回放六种出身的地点解锁，以及蕾切尔小说委托的续写和交付条件。委托匹配兼容旧存档中的中文后缀。新版已同步本机，57 个文件及原存档哈希通过校验。
- 用游戏自带 Ink 运行库对照原版和汉化候选的 2,543 个可直接进入的剧情节点，并在三个日期与季节预设下检查分支、游戏调用和选项去向。修复 10 处哈吉特出场片段、13 处姿态参数和 5 处小说后续委托编号。上一版的人物模型兼容逻辑会把雷金纳德的 Ink 列表值直接拿去比较字符串，已恢复原版的字符串转换顺序。称谓「同志」对应的剧情条件兼容英文与中文存档值。
- 修复后的批量回放记录 21,150 次匹配，689 次双方均到达模拟边界或遇到缺少剧情上下文的异常，这些未计入通过。资源回读独立核对 1,218 个静态指令片段、473 个人物指令值、58 处姿态调用及 14 处后续委托传参，同时比对映射对象的非翻译字段和表格控制列。实际自动存档再次通过格里兹访客与哈吉特普查回放。已同步本机，57 个文件与存档哈希通过校验。
- [剧情差分回放脚本](tools/audit_ink_flow.py)接受原版数据备份目录、候选或本机的 `_Data` 目录、游戏的 `Ink-Libraries.dll` 和报告目录。用 `--profile` 可设置日期和季节预设。回放模拟 Unity 外部调用，Unity 加载画面、真实交互和完整长周目仍须游戏内验证。

## 图片文字合入

- 15 张贴图、23 处绘字位置已回填。包括两个标题版本、三季标识、核算与复核部徽章、故事标签和部分招牌。按原字颜色绘制中文，保留斜纹、边框、前景遮挡及其他装饰，逐版对照检查。
- 贴图范围、原始 Unity 资源位置、载荷哈希、回读和安装结果见 `ImageText/test_payload_manifest.json`。本地原图、清字底图和通过记录保存在 `ImageText/work/` 和 `ImagePatch/`。

## 已知问题

- 9 张候选贴图继续使用原图，涵盖部分店铺招牌、远景变体和两幅角色创建教学插图。当前成图仍有英文残影或底纹损伤。
- 三处故事编排表字段在原版就有缺少左花括号的标记 `subject_initial_sent_adulterous_letters}`，本版保留原值。
- 静态验证和离线 Ink 加载已通过。用户实机测试待记录，建议重点检查主菜单、角色创建、开场对话和故事编排。

## 对外发布

- v1.0 文件为 `玫瑰假面_子非鱼汉化1.0.zip`，适用 Steam Windows build 20303873。 [补丁下载与安装说明](https://github.com/zfyu222/mask-of-the-rose-hanhua/releases/)
- ZIP 包含 54 个 VCDIFF 差分、1 个汉化字体程序集、Windows 安装和卸载脚本、清单及 SHA-256 校验表。安装后从 Steam 正常启动。
- 在含中文和空格的隔离路径完成 7 项测试，包括损坏载荷拒绝写入、干净安装、升级、重复安装、还原和重复卸载。55 个安装目标逐文件校验。
- v1.1 文件为 `玫瑰假面_子非鱼汉化1.1.zip`，适用 Steam Windows build 20303873。安装载荷为 56 个 VCDIFF 差分和 1 个字体程序集。用首发 ZIP 在隔离目录实际安装 v1.0，再覆盖升级至 v1.1。损坏的载荷保留原安装，重复安装无文件重写，卸载恢复原件。完成 8 项安装测试和 57 个安装目标的哈希核对。 [v1.1 下载与安装说明](https://github.com/zfyu222/mask-of-the-rose-hanhua/releases/tag/v1.1)
- v1.1 复用首发的汉化封面。 [公开封面](https://raw.githubusercontent.com/zfyu222/mask-of-the-rose-hanhua/00471febf0dcb95b81b5eb6088374ad573baff9b/Artwork/title.png) [Steam 素材来源](https://store.steampowered.com/app/1769980/)

## 开发入口

- [游戏文本译文](mask-of-the-rose_text_translated.csv)和[文本资源映射](mask-of-the-rose_text.mapping.json)按行对应。[贴图文字译文](mask-of-the-rose_images_text_translated.csv)对应[贴图区域映射](mask-of-the-rose_images_text.mapping.json)，[图片载荷清单](ImageText/test_payload_manifest.json)记录首发使用的资源位置和哈希。
- 将工程放在 [StaticHanHua](https://github.com/zfyu222/StaticHanHua) 的 `Projects/mask-of-the-rose` 下，将 `Game/` 联接到未修改的 Steam Windows build 20303873。工具使用 Python 3.12、UnityPy 1.25.4、Windows PowerShell 和 Mono.Cecil 0.10.4，Mono.Cecil DLL 放在工作区的 `Tools/XUnity.AutoTranslator/libs/MonoMod/`。
- 运行 `python tools/localize.py extract` 在本地从游戏重建源文。运行 `python tools/localize.py repack --translated mask-of-the-rose_text_translated.csv --output _work/rebuilt` 回填文本。[提取及回填脚本](tools/localize.py)
- 运行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/build_font.ps1 -GameData "Game/Mask of the Rose_Data" -Output _work/rebuilt` 生成字体补丁。[字体构建脚本](tools/build_font.ps1)
- 贴图重建使用[贴图导出脚本](tools/export_images.py)以及本地制作的图片载荷，回填时传入 `--image-patch`、`--image-inventory` 和 `--image-translated`。[回读校验脚本](tools/verify_payload.py)核对文本和贴图，[差分构建脚本](tools/build_release.py)处理已有发布验收记录的载荷。发布 ZIP 中的差分可从对应原版还原该发布版本的安装载荷。

## 版本记录

- 2026-11-28 初始化汉化工程。
- 2026-11-29 完成全文审校和首测版回填，在本机 Steam 目录安装并通过文件校验。
- 2026-12-01 制作 v1.0 首发差分补丁，完成隔离安装、升级及卸载校验。
- 2026-12-07 打包 v1.1，完成从首发版升级、干净安装和卸载验证。
