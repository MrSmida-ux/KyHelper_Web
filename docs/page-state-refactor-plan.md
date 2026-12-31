# KyHelper_Web 页面状态机与次数统计重构方案

> 日期：2026-12-13
> 状态：**方案已确认，基础层与主要次数循环已接入；完整状态图接管和实机验收待完成**
> 目标：从“按录制顺序找图、等待、失败后重点上一步”改为“读取当前页面 UI → 判断事件与弹窗 → 执行唯一允许的动作 → 回读结果”，同时适配最大/最少/指定次数，并输出完整执行统计。

## 0. 当前实施状态（接手先读）

本节按代码实际状态维护；后文是目标设计，不代表已经全部完成。

### 已完成并可离线验证

| 能力 | 实际位置 | 状态与边界 |
|---|---|---|
| 历史资料离线分析 | `tools/learn_events.py`、`tests/test_learn_events.py` | 已能统计模板引用、`at` 偏移、日志命中/超时/重点，生成 inventory 和 inferred 草案；默认不连接游戏 |
| 同帧解码/灰度复用 | `core/capture.py`、`core/device.py` | 相同 `seq` 即使 `force=True` 也不重复解码；几何变化只重新裁切；同帧同模板/阈值/ROI 复用匹配结果 |
| 消耗动作安全分类与账本 | `core/actions.py`、`core/device.py` | 录制 YAML 的每次 `tap_img` 有任务/步骤/轮次级 `attempt_id`；同一 ID 阻止重复派发；未知录制模板不再自动重点 |
| 旧执行器安全止血 | `core/recipe.py` | 上一步重试从最多两轮降为一轮，且只允许明确的 `safe` 导航/关闭动作；消耗和未知动作禁止 `tap_until` 自动连点 |
| 统一次数/结果模型 | `core/counts.py` | 已有 `fixed/max/min`、计划/完成/尝试/未知、批量数量是否已知、部分完成和整轮汇总；**业务任务尚未普遍登记** |
| 执行结果与连续失败规则 | `tasks/daily.py` | `partial`、`skip` 不计连续失败；零完成异常和 `unknown` 计入；结束输出文本统计 |
| Web 统计展示 | `gui_server.py`、`web/` | 已有 `partial/unknown` 状态、`last_run_summary` 和结束统计弹窗；没有次数数据的任务仍只显示状态 |
| 页面观察基础模块 | `core/ui_state.py` | 有 `Observation/Anchor/PageSpec/PageDetector/global_pages` 和 `handle_global_overlay()`；录制步骤等待失败时会尝试处理一次已知遮挡；**尚未接管内置任务和 YAML 的主执行流程** |
| 次数选项与主要循环 | `tasks/daily.py`、`registry.py`、`rescue.py`、`ruins.py`、`main_story.py`、`yicezhan.py` | 次数项可选择指定/最大/最少，旧值默认 fixed；援助按场、遗迹/主线按总上限和分目标、异策按条目记录；MAX/MIN 游戏内统一控件仍未完成 |
| 一次性任务计数 | `dispatch.py`、`market.py`、`summon.py`、`paladin.py`、`task_reward.py`、`daily.py`、`labyrinth.py` | 领取/再派遣/免费抽/送礼/任务批次/迷宫楼层有独立计数；结果不明停止后续消耗；体力无回复弹窗时不伪造完成数 |
| 录制热区与条件复用 | `core/vision.py`、`core/recipe.py` | YAML `at` 按模板裁切原点映射到当前匹配；`if/wait` 的同模板结果可给下一步复用；optional 点击探测最多 2.5 秒；默认 settle 降为 0.25 秒 |
| 录制后证据采集 | `core/recorder.py`、`gui_server.py` | 新点击会等待结果帧并附 `frame_seq/page_candidates/needs_sample` 到步骤；不保存截图、不推断必然因果 |
| APK UI 静态索引 | `tools/apk_ui_index.py`、`docs/apk_ui_index.json` | 已从真实 dump.cs 提取页面类、字段和方法，并统计 Addressables 资源；只是 inferred 证据，不参与在线点击 |
| 导航状态等待与 CONNECTING | `core/flows.py`、`assets/templates/connecting.png` | 2026-12-14：主页确认后立即返回；只处理当前帧已看到的结算/礼物标题，不再为不存在的结算固定白等；`CONNECTING` 时只等待，超时返回状态未知，不继续导航 |
| 每日按钮消失的确认跳过 | `core/recipe.py` 的 `skip_if_absent`、`tasks/recipes/同盟捐拜.yaml` | 必须持续确认所属页面标题、无 CONNECTING、目标连续缺失 2 秒才允许 `Skipped`；标题丢失/超时为 `NotFound`，不能把网络慢或入口没点开当成已完成 |
| 扫荡奖励结果确认 | `tasks/sweep.py` 的 `close_sweep_result`、`main_story.py`、`ruins.py` | 2026-12-14：CONNECTING 期间不判结果；识别并点击明确的奖励确认后才按完整次数计数。只有标题/直接返回/超时不再算确认，未确认会停止后续补扫 |
| 协议可见性（未接入执行） | `tools/net_probe.py`、`tools/ws_probe.py`、`tools/protocol_map.py` | 已证实 CDP 可被动收到完整 WS 二进制帧并识别部分 typeCode；请求 ID 配对、业务结果枚举和完整反序列化**尚未证实**，执行器没有使用响应判定成功，也没有发送/重放协议 |

离线分析首次全量运行（`--no-images`）的真实结果：模板 380、YAML 10/10、候选事件 72、日志命中 4748、超时 62、重点记录 66、新写草案 10。未做截图回放时“截图确认 0”不代表历史截图没有价值，只代表该次运行使用了 `--no-images`。

### 尚未完成，不能当成现有功能

1. 13 个内置任务和 9 个 YAML 尚未全部由 `PageDetector/StateMachine` 驱动；当前主路径仍是原导航与兼容步骤解释器。
2. `CountSpec` 已接入救援、遗迹、主线、异策和部分一次性任务，但**录制 YAML 的通用次数循环、自由召唤上限及所有任务的完整统计尚未统一**。`min` 目前只在计划/结果层表达“最少 N”，主线/遗迹/援助达到 N 后仍会继续处理剩余目标直到原上限或资源耗尽；若要“达到下限立即收工”，需在后续实机确认后调整循环。`max` 的数值始终是安全上限，不是游戏真实剩余次数。
3. 游戏内 MAX/MIN/±/RESET 的统一适配和实际数量回读尚未完成；不能声称所有任务已支持最大次数或准确读取批量张数。
4. 录制器已采集点击后页面候选，但完整的“触发页 → 结果页”规则生成和撤销/重命名联动尚未完成；旧 YAML 没有 `after` 证据。
5. `bot.engine`、`shadow`、`max_cap` 等配置项尚未加入，不能按第 7 节示例直接认为可切换。
6. 2026-12-14 已完成一批日常任务实机验证（见下文）；历史失败截图的全量模板回放、Web 统计弹窗的浏览器实测，以及自动周回、RAID 战等未验证流程仍待完成。
7. `docs/apk_ui_index.json` 是从 `dump.cs` 提取的静态类/字段/方法索引；Prefab、RectTransform、按钮监听和实际跳转图还需要解析 `data.unity3d` 与 Addressables Bundle，不能认为已经获得完整 Unity 布局。

### 验证记录（2026-12-14）

- 2026-12-14 同盟捐拜实机：已领取状态下确认标题 1.000、气泡连续缺失，记 `skip`；未点捐赠确认，任务总耗时约 **7 秒**（此前同状态约 50 秒），回主页由锚点确认立即结束。
- 2026-12-14 主线 Hard 16-3-3：首次因窗口恢复吞掉冒险点击而失败、无消耗；导航闭环修复后扫荡 1 次成功，`total:1/1`。
- 2026-12-14 遗迹碎片·物攻被动·超级：首次已发出扫荡但未抓到奖励确认，旧逻辑仍计完成；随后收紧为奖励确认后才计数。第二次实机在 CONNECTING 后识别并点击奖励确认，`total:1/1`、无 unknown，耗时约 28 秒；同一轮扫荡确认与奖励确认各一次。
- 2026-12-14 救援援助/发起：援助指定 1 次、Hard+Lunatic 实机完成一场战斗与领奖，`rescue_aid:1/1`；发起 Lunatic 火属性单场（未开自动周回）完成战斗与领奖，`rescue_start:1/1`，均无 unknown。援助首次筛选后曾未识别清单并重进，根因待复现；随后为援助增加可调“刷新后等待/找队总超时”。
- 2026-12-14 迷宫手动：任意王 / Hard / 物理优先，实际完成 **5 层**，`maze_run:1/1`、`floors:5`、无 unknown，耗时 656 秒。1F 5 间、2F 5 间、3F 5 间、4F 5 间、5F 扫描到 6 间；每间有 CLEAR/结算记录，最终确认回到冒险页和主页。期间无物理加护时按既有兜底选第一个；伙伴房曾优先选到金色卡。
- 2026-12-14 竞技场 3v3/1v1、资源收集、异策战、PASS、每日任务奖励和信件完成实机验证；竞技场按 MAX 安全上限执行并确认战绩页，最后三项奖励流程共 22 秒、无 unknown。自动周回与 RAID 战尚未验证。
- 日志保留策略：`logging.retention_days=7`，启动及每 24 小时清理 `logs/` 内早于 7 天的文件，保护当前日志；新增 7 项边界与异常测试。
- `python -m unittest discover -s tests -v`：2026-12-14 最终 **64 项通过**；`compileall` 通过。
- `python -m compileall -q core tasks tools gui_server.py run.py`：通过。
- `python run.py -l`：成功列出 22 个任务（13 内置 + 9 顶层 YAML），未连接浏览器。
- `python tools/learn_events.py --no-images`：完成，结果见上。
- `git diff --check`：无空白错误。
- `node --check web/app.js`：未执行成功，因为当前环境没有 Node；Web 改动尚未做浏览器实测。

## 1. 为什么重构

当前项目已经有 ROI 找图、帧缓存、`wait_any`、`if`、红点判断和若干页面兜底，但整体仍是固定步骤执行器。主要问题不是单一模板匹配慢，而是**同一帧被多轮重复识别、无效等待叠加、点击后缺少结果确认、异常时可能重复点击消耗性按钮**。

### 1.1 调研数据

- 模板：380 张 PNG，372 个 JSON；其中 369 个记录了裁切坐标和基准尺寸。
- 录制任务：`tasks/recipes/*.yaml` 共 9 个；另有迷宫内嵌流程。
- 历史运行日志：`logs/run_*.log` 共 229 个。
- 失败现场：`logs/fails/*.png` 共 137 张。
- 当前工作区中 `tasks/options.json`、`tasks/selection.json` 已有用户修改，重构必须保留，不得重置或覆盖。

### 1.2 已确认的具体热点

1. `Device.screen(refresh=True)` 每次都调用 `Capture.frame(force=True)`；目前 `force` 会绕过 TTL 并重新解码 JPEG，即使 `seq` 没变。大量 `dev.screen(True)` 因而重复解码同一帧。
2. `Device.wait()`、`wait_any()` 对每个模板串行查找；一轮等待结束后，下一步常对同一模板再找一次。`if` 后接 `tap_img`、`wait` 后接 `tap_img` 都存在重复识别。
3. 每次点击已有 `input.delay_min/max` 的 0.55～1.10 秒等待，录制步骤又追加默认 0.45 秒 `settle`，部分任务还有 `wait_stable`、固定 `sleep` 和各自模块的额外等待。
4. `core/recipe.py` 的 `exec_steps()` 在下一步超时时，只要上一步的 `tap_img` 仍能找到，就会重点上一步，最多两轮。该逻辑无法区分“点击被吞”和“按钮本来就应该保留”，对挑战、扫荡、召唤、领取、捐赠等动作有重复消耗风险。
5. `ensure_home()` 会顺序调用多个弹窗处理器；每个处理器各自截图、查找、等待，可能在一次导航中重复扫同一批模板。
6. 现有 YAML 的 `at` 保存了录制时的真实点击坐标，但执行时使用“当前模板匹配中心 + offset”，没有利用 `at` 学到的相对热区。对加号、减号、列表条目等非中心热区不够精确。
7. 次数逻辑分散在 `rescue.py`、`yicezhan.py`、`ruins.py`、`main_story.py`、`sweep.py`、`labyrinth.py` 等模块；有的按循环次数，有的按角标，有的按游戏内数量，缺少统一的计划、实际完成和未知状态统计。

### 1.3 历史截图给出的典型教训

这些截图用于说明状态方向，不把文件名当作完整事实：

- `094135_timeout_rec_raid战_07.png`：实际停在救援/挑战准备页，下一步模板并不在当前页；应识别“准备页”并执行该页允许的挑战/关闭，而不是反复点旧位置。
- `095523_timeout_dlg_ap_recovered.png`：仍在 AP 领取页，“一并领取”和“关闭”都可见；没有出现回复弹窗不等于领取失败。
- `091711_timeout_rec_竞技场3v3快速战斗_07.png`：竞技场列表上覆盖着“获得竞技场币”弹窗；应先识别并关闭模态结果，再继续列表事件。
- `095450_timeout_rec_task_23_04.png`：停在已过期的登录活动/奖励页；应识别活动失效或关闭事件并安全退出，不能重复点击登录流程。
- 多个 `home_fail`、`challenge_not_start`、`yice_skip_no_result` 现场说明：必须把“加载/战斗/结算/奖励/购买框/广告”作为全局状态，而不是只在当前任务步骤里等待。

## 2. 历史资料如何变成可用规则

新增只读离线分析工具 `tools/learn_events.py`，今天即可运行，不连接游戏、不点击、不消耗次数。

输入：

- `assets/templates/*.png/.json`：模板尺寸、页面内裁切位置 `x/y/ref_w/ref_h`。
- 所有现行 YAML、`_embedded` YAML。
- `tasks/*.py` 中已经过实机验证的页面判断、区域、热区和次数逻辑。
- 历史日志：任务名、步骤、命中模板、相似度、超时、重点记录、耗时。
- `logs/fails`、`logs/shots` 中的现场图。
- 必要时通过 `git show` 只读提取已删除或改名的旧 YAML（例如 `task_21` 的历史版本），不切换分支、不改工作区。

处理：

1. 建立“模板名 → 原页面坐标 → 可点击热区 → 所属流程”的清单。
2. 将 YAML 中相邻步骤、`target`、`at`、`region`、`optional`、`if` 分支与日志中的成功/失败记录关联，形成“触发事件 → 历史动作点 → 可能结果”的候选关系。
3. 用模板 JSON 的 ROI 优先匹配失败截图，给出当前页候选锚点和分数；只有达到阈值的结果才标记为“证据确认”。
4. 对只有步骤顺序、没有点击后截图的关系标记为 `inferred`；对完全没有结果证据的标记为 `needs_sample`。
5. 生成机器可读清单和未确认项报告，供人工接手。**候选关系不会自动获得消耗性点击权限。**

输出：

- `tasks/recipes/_states/inventory.json`：模板、坐标、引用关系、历史出现位置。
- `tasks/recipes/_states/drafts/*.yaml`：各任务页面/事件候选草案，均为 `draft: true`、`inferred`、`needs_sample`；不会被执行器当成正式规则或独立任务。
- `logs/state-learning-report.json`：每个事件的证据等级、来源、候选页面、缺失的结果样本。该文件是运行分析结果，`logs/` 不进入仓库。

规则证据等级：

- `confirmed`：代码/日志/截图能确认触发页和结果页。
- `inferred`：只能从历史顺序或坐标推断，允许用于导航/关闭等安全动作；消耗动作需保守执行。
- `needs_sample`：必须在真实页面采样，未确认前禁止自动点击消耗性按钮。

## 3. 目标架构

### 3.1 一帧一次决策上下文

新增 `core/ui_state.py`，核心概念：

- `FrameView`：绑定一个 `seq`，持有归一化 BGR/灰度图、模板匹配缓存、区域颜色与指纹缓存。
- `PageSpec`：一组页面锚点，支持 `all/any/none`、阈值、ROI、优先级和连续确认次数。
- `EventSpec`：当前页可执行事件，包含动作、安全等级、预期结果、超时、是否可重试、次数计数方式。
- `Decision`：`page`、`event`、`match`、`score`、`action`、`reason`、`frame_seq`。
- `PageDetector`：先查当前任务预期页和全局模态/战斗/加载状态，再查任务兜底页，最后才进入未知状态；不会每轮无差别扫描全部 380 张模板。
- `StateMachine`：观察 → 分类 → 选择唯一事件 → 动作前守卫 → 执行 → 等待新帧/结果页 → 更新次数或进入安全恢复。

匹配缓存键至少包含 `frame_seq + template + threshold + region`。同一帧内 `wait`、`if`、页面分类和下一步复用结果；新帧才重新识别。

### 3.2 页面优先级

全局状态优先于任务状态：

1. 战斗中、技能演出遮挡：只等待，不导航、不重点挑战。
2. 战斗结算、Battle End、报酬、召唤结果、礼物、升级、公告、广告。
3. AP/BP/挑战次数不足及购买确认框：只允许取消/关闭，禁止购买确定。
4. 加载/转场：等待新帧和稳定锚点，不把“暂时没有按钮”判成页面不存在。
5. 当前任务的预期页面与事件。
6. 主页与通用导航。
7. 未知页面：截图、停止当前消耗动作、按安全白名单返回；无法确认则结束任务并请求人工查看。

页面“消失”和“出现”都需要考虑动画：高风险判断要求连续两帧或标题/按钮双锚点；不能因一帧遮挡就重重点击。

### 3.3 从历史 `at` 学习精确热区

对录制步骤：

- 记录模板匹配位置和录制时 `at` 的差值，得到 `click_offset`。
- 重放时在匹配成功后应用该偏移；若偏移越出游戏区、落在模板外过远或与当前安全区域冲突，则退回模板中心并记录警告。
- 对 `region` 中的事件继续限制查找范围。
- 对扫荡 ±、RESET、列表卡片等已有实测热区的模块，保留代码中的坐标和区域校验，不被自动学习结果覆盖。

### 3.4 动作安全等级与防重复消耗

新增统一动作守卫，可放在 `core/actions.py`：

- `safe`：主页、返回、切页、关闭已知弹窗、滚动、筛选等。
- `consume`：挑战、参战、扫荡、召唤、领取、捐赠、再派遣、购买类确认等。
- `forbidden`：花晶石/现金购买体力或次数、未知确认框中的“确定”。

规则：

1. 每个消耗事件有 `attempt_id`；同一次尝试最多派发一次点击。
2. 点击后即使原按钮仍在，也不得因 `wait` 超时自动重点。必须先识别结果：仍在确认页、出现加载、进入战斗、出现奖励、次数已减少或资源不足。
3. 只有明确标记为 `safe` 且满足“页面未变化、动作未生效”的事件，才允许有限重试，默认最多一次。
4. 旧 YAML 未标安全等级时，`_retap_prev` 不再默认适用于所有 `tap_img`；仅对明确的关闭/返回/导航白名单生效，其余禁止重点。
5. 对“点击已发出但结果无法确认”的情况记为 `unknown`，停止该任务的后续消耗动作，保留现场，不通过重复点击“修复”。
6. 重要消耗动作写动作前日志；可选写入 `logs/action-journal.jsonl`，记录任务、事件、尝试序号、模板、坐标和帧号。该日志不含账号凭据。

## 4. 次数模型与游戏内控件适配

### 4.1 统一 CountSpec

在 `core/counts.py` 中提供统一模型，并兼容现有 `times/rounds/sweeps` 等选项名：

- `fixed`：指定次数，目标为 N。
- `max`：最大可用，持续到次数/体力/ BP /目标耗尽或达到安全上限；可配置 `max_cap`，未配置时不虚构一个“游戏最大数”。
- `min`：最少次数，默认 N=1；达到下限后允许安全收尾，不为了凑数点击未知目标。
- 旧配置只有数值时按 `fixed` 解释，避免改变用户现有“1 次”的含义。

UI 中已有数值选项的任务增加次数模式；原数值继续作为指定值/下限/安全上限使用。`tasks/options.json` 只在用户主动保存选项时更新，迁移过程不覆盖现有值。

### 4.2 两类“次数”分开记账

- **任务循环次数**：一场场挑战、一次次参战、一个个卡池，只有观察到可靠完成信号才 `completed += 1`。
- **游戏内批量数量**：扫荡/自动周回弹窗中的 1～N、MIN、MAX、±、RESET。

对游戏内数量控件：

- 保留并复用 `tasks/sweep.py` 的“操作前后区域指纹变化”和加减号亮暗判断。
- 补齐 MIN、MAX、RESET、加减、输入框（若现有界面支持）、确认/取消、体力不足和实际可执行数量回读。
- MAX 点击后必须等待数量区域稳定并确认控件状态；不能把“点了 MAX”直接说成“已完成 N 次”。
- 能通过逐次增减和回读确认的，记录实际调节值；只能确认“已选择 MAX”而不能读取数字的，记为 `quantity_known=false`，汇总显示“MAX 批量（具体张数未读取）”。
- 对只能单次进入、但可用 AP/BP 重复挑战的任务，采用：`准备页 → 挑战一次 → 战斗/ SKIP → 结算 → 奖励处理 → 返回列表或详情 → 检查剩余次数/资源 → 下一次`。没有回到可再次挑战的明确页面，不开始下一轮。
- 次数耗尽、目标消失、筛选无结果、AP/BP 不足、需要购买时：不购买、不等待体力恢复，结束当前循环并给出 `remaining_reason`。

## 5. 全部任务迁移清单

### 5.1 公共层

- `core/capture.py`：同一 `seq` 的 BGR/灰度解码结果复用；`force` 只绕过 TTL，不绕过同帧缓存。
- `core/device.py`：接入 `FrameView`、页面等待、动作后新帧确认；保留现有 `find/wait/tap` 接口供未迁移代码使用。
- `core/recipe.py`：接入状态规则、动作安全等级、次数上下文；限制旧版重点逻辑。
- `core/flows.py`：把主页、战斗、结算、礼物、广告、AP 购买框等改为共享页面规则和单次观察；保留公共入口。
- `tasks/daily.py`、`tasks/registry.py`：任务结果携带次数与原因；加载 `_states` 规则；部分完成不计入连续失败。
- `gui_server.py`、`web/app.js`、`web/index.html`、`web/style.css`：展示逐任务次数与整轮统计弹窗。

### 5.2 内置任务（13 个）

| 任务 | 状态化重点 | 次数/收尾 |
|---|---|---|
| `zoom_100` | 浏览器级动作，保留专门实现；完成后校验几何与画面 | 不属于游戏消耗动作，单独标记 |
| `stamina` | 特典页、AP 页、已领取/可领取、回复结果、关闭 | 领取最多一次；无回复弹窗按已领取处理 |
| `dispatch` | 特典、派遣列表、已归来、领奖、升级、再派遣询问 | 扫描全部列表；奖励与再派遣分别记录 |
| `market_free` | 商店、市场、免费礼物、购买框、结果弹窗 | 免费领取最多一次；出现购买意图只取消 |
| `paladin_gift` | 角色列表、羁绊页、糖果有无、选数量、结果层 | 每个角色/每种礼物单独计数；不送花 |
| `rescue_aid` | 救援列表、筛选、可参战目标、编队、战斗、报酬、BOSS 已死 | 指定/最大/最少；被抢与实际完成分开 |
| `rescue_start` | 入口、属性、难度、准备页、自动周回控件、战斗与结算 | 适配单次和周回数量；AP/BP 不足即收尾 |
| `ruins` | 遗迹卡片、属性/能力、难度、详情、扫荡、奖励 | 每类目标分别统计；统一数量控件 |
| `main_story` | 冒险、主线、章节、关卡、战斗/剧情/扫荡、奖励 | 保留选章和关卡定位；按目标统计完成次数 |
| `free_summon` | 召唤列表、免费角标、卡池详情、抽卡、SKIP、结果关闭 | 每个卡池最多一次免费抽；绝不点再召唤 |
| `labyrinth` | 门页、王名弹窗、路线、房间、加护/伙伴、战斗、结算链 | 每天一次的流程不重复进入；SKIP 与手动共用结果确认 |
| `yicezhan` | 活动列表、角标、详情、挑战/SKIP、购买框、多层结算 | 按实际完成场次计数；无角标需两次确认 |
| `任务奖励领取` | 任务页、可领取、批次、确认、礼物层、按钮灰显 | 逐批领取直到没有可领取；记录批次数 |

`sweep.py` 作为主线和遗迹的共享数量控制模块一起迁移；`login.py` 与 `task_23` 共用登录活动失效/关闭规则。

### 5.3 录制任务（9 个及内嵌流程）

为以下 YAML 建立同名 `_states/<名称>.yaml`，保留原 YAML 作为兼容步骤和人工对照：

- `mail.yaml`
- `raid战.yaml`
- `task_23.yaml`
- `同盟捐拜.yaml`
- `竞技场3v3快速战斗.yaml`
- `竞技场快速战斗.yaml`
- `自动周回.yaml`
- `资源收集.yaml`
- `领取pass奖励.yaml`
- `_embedded/迷宫挑战_跳过.yaml`

迁移原则：

- 每个 `tap_img` 从“下一步要找什么”改为“当前页允许做什么”。
- `optional` 不再通过完整超时等待实现；先在当前帧/短转场窗口内判断事件是否存在。
- `if` 的识别结果直接用于分支，不再重复匹配同一模板。
- `sleep`/`wait_stable` 只用于无法用锚点表达的动画，且必须可取消、有上限。
- 旧 YAML 没有状态规则或用户自己新录制的任务继续走兼容执行器；新录制器同步生成点击前页面、点击后页面和事件草案。

## 6. 录制器增强

`core/recorder.py` 与 `gui_server.py` 的 `/api/rec/tap`：

1. 保存点击前 `frame_seq`、画面指纹、当前候选页面、命中模板和实际点击坐标。
2. 点击后等待最多数秒采集“结果帧”，记录新出现/消失的候选锚点；不要求用户手动补“等待”步骤。
3. 保存 `trigger`、`action`、`outcome_candidates`、`click_offset`、`consumable` 草案。
4. 对无法确认结果的转换明确提示“下一步需录制结果页锚点”，不能把相邻两次点击直接当成必然因果。
5. 撤销/重命名时同步处理状态规则及其模板，避免留下断链。
6. 新规则放入 `tasks/recipes/_states/`，继续被现有内容热更新的 `tasks/recipes/` 前缀覆盖；新执行器版本之前的程序不会把该子目录当成独立任务加载。

## 7. 配置与兼容

在 `config.yaml` 增加（具体默认值实施时保持保守）：

```yaml
bot:
  engine: state          # state = 状态机；legacy = 旧顺序执行，供临时回退
  decision_interval: 0.25
  page_confirm_frames: 2
  unknown_action: stop   # stop = 停止消耗并保留现场；不允许自动连点
  max_cap: 20            # 仅作为未单独配置时的安全上限，可按任务覆盖
```

- 不自动从 `shadow` 模式点击：可提供 `shadow` 用于只记录“会识别成什么、准备做什么”，实际动作由旧引擎执行；但shadow 与旧动作并存时仍须遵守消耗动作不重点。
- 单任务可用 `engine: legacy` 手动回退；状态机失败后**不自动切回旧引擎继续乱点**。
- 保留现有任务 key、名称、排序、选项和用户勾选。
- 启动前模板检查需递归收集状态规则中的锚点与动作模板，缺模板只禁用对应事件或给出明确提示。

## 8. 实施顺序

1. **只读分析与安全止血**
   新增历史事件分析工具并生成清单；先禁止旧引擎对消耗性步骤盲目重点；记录动作日志。
2. **帧缓存与观察层**
   修改 `capture.py`、`device.py`、`vision.py` 的单帧复用，实现 `FrameView`、`PageDetector` 和离线回放接口。
3. **状态机与公共弹窗**
   实现 `StateMachine`、动作守卫、加载/战斗/结算/礼物/购买框/主页等共享规则。
4. **次数与统计**
   实现 `CountSpec`、任务结果对象、部分完成/未知状态、CLI 汇总和 Web 结束统计弹窗。
5. **迁移共享数量控件与高频任务**
   先 `sweep.py`、`stamina`、`mail`、`resource`、竞技场，再救援、遗迹、主线、异策、召唤、派遣、市场、送礼、任务奖励。
6. **迁移迷宫与其余录制流程**
   最后处理每天只有一次、分支最多的迷宫；所有 YAML 都有状态规则或明确的专用 handler。
7. **录制器自动采集与文档收尾**
   新录制保存前后页面证据；在本文件补充实际规则 ID、未确认项和次日验证结果。

## 9. 今天可完成的验证（不启动点击）

使用标准库 `unittest`，不新增测试框架依赖：

- `python -m unittest discover -s tests -v`
- `python -m compileall -q core tasks gui_server.py run.py tools`
- 离线分析全部模板、YAML 和历史日志，检查引用的模板是否存在、`at/region` 是否越界。
- 用历史失败截图回放页面分类；对未达到阈值的页面必须返回 `unknown`，不能强行猜成可点击页。
- 用伪造 Device/时钟测试：
  - 同一帧多个事件只解码/匹配一次；
  - 点击挑战后按钮仍在也不会第二次派发；
  - 广告、礼物、AP 购买框会抢占普通任务事件；
  - `fixed/max/min` 的计划数、完成数、资源不足和未知结果统计正确；
  - 部分完成标记为 `partial/skip`，不触发连续失败；
  - 停止信号在等待和循环中可取消。
- `python run.py -l` 只验证任务加载，不连接浏览器、不执行任务。
- 不运行会自动准备/操作游戏画面的 `--probe`、`--shot` 或实际任务，除非用户另行同意。

性能验收以日志中的每任务决策次数、匹配次数、解码次数、等待耗时和总耗时前后对比为准，不预设未实测的百分比。

## 10. 后续实机验证原则

1. 先只选择一个无消耗或当前无需领取的任务，确认页面识别和停止功能。
2. 再选一个可重复的 AP/BP 任务，指定 `fixed=1`，人工观察“挑战—结算—统计”全链路；未经确认不跑 `max`。
3. 每天仅一次的迷宫/活动放在最后，并确保该任务当天确实准备执行；不使用“重试”试探。
4. 每步记录：当前页、候选事件、是否消耗、实际点击、结果页、完成计数。出现 `unknown`、购买框、次数与预期不符时立即停止该任务。
5. 验证结束后检查整轮统计弹窗：计划次数、已完成、部分完成原因、未知动作和实际耗时必须与日志一致。

建议首轮不要直接使用现有全选任务列表；当前 `selection.json` 含有迷宫、周回、RAID、PASS、任务奖励和信件，应在用户明确选择后逐项验证。

## 11. 风险与处理

- **历史截图没有完整前后关系**：只把它作为失败现场证据；缺失的结果页标 `needs_sample`，不编造转换。
- **模板相似导致误判**：ROI、多锚点、阈值、互斥页面优先级和连续帧确认；高风险按钮增加区域/标题双重校验。
- **MAX 数量无法从画面读取**：不做全图/高频 OCR、不伪造数字；优先复用数量区域像素指纹、加减号亮暗和模板。只有需要读取具体数字时，才对固定小 ROI 做低频数字 OCR；读不到就明确报告“MAX 批量，数量未知”。
- **OCR 慢且容易错**：OCR 不负责高频页面分类，也不单独决定消耗性点击。页面切换由小 ROI 模板/UI 锚点判定，OCR 只在已确认页面内读取动态文字；短词使用白名单和近似匹配，关键按钮必须“标题 + 按钮区域/双锚点”确认，结果不明禁止补点。
- **窗口最小化导致停帧**：Chrome/Windows 最小化后可能停止合成，已有 `--disable-backgrounding-occluded-windows`、`--disable-renderer-backgrounding`、`CalculateNativeWinOcclusion` 等参数，并由 `ensure_visible()` 通过 CDP 恢复 minimized 窗口；但这不是无人值守的完美方案。不要最小化或 Win+D，尽量保持窗口普通/最大化且不被远程桌面断开；遮挡通常可以，黑屏/锁屏/远程会话断开需另行实测。
- **改版或活动过期**：安全关闭/返回，保留失败截图，不重复点击；通过模板热更新补充规则。
- **状态机初期覆盖不全**：保留 `legacy` 手动回退和旧 YAML 兼容，但禁止自动回退到消耗性重试。
- **误改用户配置**：不覆盖 `options.json`、`selection.json`、`order.json`，不执行 Git 提交、清理或重置。
- **热更新兼容**：状态规则放在 `tasks/recipes/_states/`；新代码读取，旧版本忽略，避免影响仍使用旧 exe 的场景。

## 12. APK / Unity 资料能否帮助精准推断网页版触发

### 12.1 结论

可以作为**离线 UI 语义和页面关系证据**，但不能把 APK 的类名、坐标或函数直接当成网页版当前状态。网页版和 APK 都是 Unity，玩法与大部分 UI 很可能同源；实际是否一致仍要核对版本、资源和简繁中文。

优先级：

1. 用 APK 的页面类、按钮字段、协议/方法名理解“我是谁、按钮叫什么、可能打开哪个页面”；
2. 用 Addressables 目录和 Unity 资源包提取预制体、Sprite、UI 层级、锚点与按钮事件；
3. 与网页版当前截图、现有模板裁切坐标和历史日志逐项匹配；
4. 只有网页画面确认了页面身份，才允许执行对应动作。

最终在线决策仍然是“网页当前帧 → 页面/事件 → 安全动作 → 结果确认”。APK 数据用于生成和校验规则，不用于跳过当前页确认。

### 12.2 已核实的资料

本机资料目录：项目外部的 `APP` 反编译资料目录（不应把大文件、账号抓包或反编译产物复制进仓库）。

- 安装包：`1125_126_1_KyonyuuFantasyBurst.apk`。
- IL2CPP 符号：`_Reverse/symbols/dump.cs`、`script.json`、`il2cpp.h`、`DummyDll/`。
- Addressables 目录：`games.kyonyuufantasyburst/files/com.unity.addressables/catalog_2026.11.24.05.46.12.json`，能查到大量 Atlas、本地化表、配置和资源键。
- APK 内还有 `assets/bin/Data/data.unity3d`（约 108 MB）、`assets/aa/Android/defaultlocalgroup_assets_all_*.bundle`（约 1.26 MB）以及本地化资源包；这些尚未解析。
- 已有 `监听抓包结果/`，但其中可能含账号标识、令牌或请求体，**不得复制进文档、日志样本、测试固件或仓库**，也不得重放/修改请求。

`_Reverse/README.md` 明确说明：当前 `dump.cs` 有类型、字段、方法签名和 RVA，但 `source/types.cs` 伪源码尚不可用。因此“类结构可读”不等于“完整点击调用图已还原”。

已只读确认的例子：

- `PvpWnd` 含 `BackBtn`、`_topBox`、`BattlePage`、`RecordPage`、`RankingPage`，可证明竞技场顶层由三个页面组成；
- `MailWnd` 含 `MailReceiveBtn`、`MailAlreadyGotBtn`、`GetAllGiftBtn`、`ResultGetRewardsPrefab` 等字段，可区分“领取”“已领取”“全部领取”和领奖结果；
- 大量 `C2M_* / M2C_*` 协议类型可帮助理解操作结果，但不代表网页版一定使用同一传输通道，更不应据此直接发协议。

### 12.3 可以进一步提取什么

建议后续新增独立的 `tools/apk_ui_index.py`（尚未实现），只读解析并输出到项目外或 `tasks/recipes/_states/apk/`：

1. 页面类 → 序列化按钮/文本/列表/结果预制体字段；
2. 页面类 → 相关 `Load/Open/Show/Close/Receive/Challenge/Sweep` 方法签名；
3. Addressables 资源键 → Atlas/本地化表/可能的预制体名称；
4. 若资源导出工具可用，再提取 RectTransform、按钮绑定、父节点层级、页面 Prefab 名称和九宫格 Sprite；
5. 与现有模板名、YAML 步骤和失败截图建立候选映射，证据等级仍为 `inferred`，直到网页截图确认。

资源解析可评估 AssetRipper / AssetStudio 等工具，但必须使用与当前 Unity 版本兼容的版本；本项目运行时不增加这些重型依赖，也不要求打包它们。

### 12.4 不能做什么

- 不能假设 APK 的 2D 坐标等于网页版 2560×1440 基准；必须经过 Canvas Scaler、分辨率和网页裁剪区域映射。
- 不能假设类中存在 `ChallengeBtn` 就代表当前页一定可挑战；还要看禁用、遮罩、次数、资源和活动开放状态。
- 不能通过注入 JS、调用未知 Unity 方法、修改 WASM/IL2CPP 内存或伪造协议来“直接触发事件”；这些方式版本脆弱，并可能带来账号安全风险。
- 网页 DOM 通常只有外层 iframe/canvas，无法读取 Unity UGUI 的按钮层级。除非后续确认游戏自身暴露了稳定的 JS 桥，否则不把 DOM 作为主要识别来源。

### 12.5 与网络响应的关系

当前程序没有读取游戏 HTTP/WebSocket 业务响应，画面是主证据。APK 中的协议定义和已有抓包只能帮助识别“成功/次数扣除/资源不足”的候选信号。若以后增加只读 CDP `Network` 观察，必须先确认格式、脱敏和网页版实际通道；响应只作为动作后的辅助确认，不重放请求、不修改请求。

## 13. 完成定义

- 13 个内置任务、9 个录制任务和迷宫跳过分支均由页面状态机或其专用状态 handler 驱动；旧顺序模式只作为兼容/手动回退。
- 所有消耗动作均有防重复点击守卫，未知结果不会自动补点。
- `fixed/max/min` 及现有数量控件有统一行为，资源不足可安全收尾。
- 每个任务和整轮结束都有可核对的次数、状态、原因和未知项统计。
- 离线测试与历史资料分析通过；后续实机验证记录持续补入本文档。

## 14. 2026-12-26 进展：只读协议证据链路（取代 12.5 的“未读取”现状）

> 12.5 描述的是改造前现状；以下为已入库实现与当前边界。

- **只读不发送**：不注入/不重放/不伪造协议帧，不改内存；CDP `Network` 域只旁观云游戏 WebSocket（两级 iframe 下 attach 外层 iframe target 即可收到 `Network.webSocketFrameSent/Received`，无需页面 JS hook）。
- **解码链路**：`assets/protocol_types.json`（1493 类型 = 1201 class + 290 enum + 2 struct，含 267 个枚举成员名→值）→ `core/protocol_codec.py`（LZ4 block + 帧头 + ObjectSerializer，严格 token 校验，失败抛错降级）。
- **实时管道**：`core/protocol_stream.py::ProtocolStream`（自动重连、`wait_for(type, timeout, since_seq)` 并发等待、状态聚合、影子落盘）；`tools/protocol_sniff.py` 为独立只读探针。
- **语义与期望表**：`core/protocol_state.py`（6 类真实帧消息 + 任务/信件/派遣/登录/AP-BP/竞技场等离线扩充 + 通用 `Result` 回执，`success` 按枚举成员 `Success` 判定）；`core/evidence.py`（16 个动作→回执期望，`verified=False` 待实帧对账）。
- **影子模式（守住底线）**：`core/shadow.py` 已接入 `run.py` 与 `gui_server.py` 的 `run_jobs` 外层；默认 `protocol_evidence: shadow`（`config.yaml` 写 `off` 可关），协议失败静默降级；任务执行仍完全走现有模板路径，旁路只落语义证据与帧类型摘要到 `logs/protocol-shadow/`。
- **验证进度**：全量单测 112 条（见 todo.md）；历史真实下行帧 12/12 解码；现场只读捕获到 `C2M_SendUpdate` 心跳并解码；下行各页面帧待下一轮任务/界面互动后由旁路自动采集对账，对账通过后再接 T10 证据主路径。
- **已知边界**：`dump.cs` 继承字段尚未合入 schema（派生嵌套类型如 `MailSaveData : MailData` 需实帧确认）；上行 `0xa196c8bc` 未解；本地引擎桥 T6 尚未开始。

## 15. 2026-12-26 17:2x 进展：救援战真实帧验证 + 本地引擎 wasm 只读桥（T6）

- **协议 schema 修复**：嵌套枚举按运行时 `Namespace.Outer+Inner` 规范名重算 typeCode（`assets/protocol_types.json` 1493 类型/434,977B）；null 数组/字符串统一 `0xffffffff` 占位；`enum_name` 支持 `+` 嵌套名。
- **救援战实测**：援助（`M2C_JoinRaid` Success=1 / NoHp=5、`M2C_UpdateRaid`）、发起（`M2C_CreateRaid` Success=4，`M2C_UpdateItem` 消耗 BP 道具）、求助范围（`M2C_UpdateRaidHelp`）。`core/evidence.py` 的 `raid_list`/`raid_report_list`/`raid_join`/`raid_update`/`raid_start`/`raid_help_set` 已 `verified=True`；`raid_reward` 仍未观察到 `M2C_GetRaidReward`。
- **引擎桥 T6**：`core/engine_bridge.py` 已入库并在现场实测：扫描 wrapper executionContextId 找到玩家帧主世界，`Runtime.queryObjects(WebAssembly.Memory.prototype)` 拿到 1.07GB 线性内存与 612 导出 wasm 实例（memory 导出 `bk`/table `Ak`）；只读 API `heap_stats/read_bytes/read_cstring/find_pattern` 可用，不写内存、不调导出、不发 `SendMessage`。
- **边界**：引擎桥尚未接入业务状态读取（需先定位 IL2CPP 对象布局）；上行 `C2M_UpdateRaid`/`BattleCommand` 解码未闭合；任务执行仍走模板路径 + shadow 旁路，未切主路径。
