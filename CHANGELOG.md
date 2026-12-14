# 变更记录

## 2.0.1 — 2026-12-14

合并 11-18 之后本地跑出来的改进，并修掉 2.0.0 插件形态的路径问题。

### 路径与插件形态
- 新增 `core/paths.py`：`HERE`（代码目录）/ `SELF`（数据目录，认 `SELFDRIVE_HOME`）/ `WS`（工作区根，认 `SELFDRIVE_WS`）统一在一处算。
- 修 2.0.0 里 7 个没走 `SELFDRIVE_HOME` 的模块（`alert_forward / introspect / majors / optimize / review / sim_guard / switchboard`）：之前设了环境变量也会把运行数据写进 `core/`，插件升级就被清掉。
- 插件 `main.py`：`self_dir` 默认指向自带的 `core/`；数据目录默认是 `<plugin_data>/astrbot_plugin_selfdrive/self/`（`StarTools.get_data_dir` + `/self`，父目录当工作区根），通过 `SELFDRIVE_HOME` 传给子进程；不再出现「没配 self_dir 却报 script not found」。
- 修空环境首轮直接退出：`practice_pool.load_lib()` / `ape_pool.load_lib()` 冷库缺失时抛 `SystemExit`，`iter_cycle` 的 `except Exception` 兜不住，整轮以 rc=1 结束；改成 `FileNotFoundError`（格式错改 `ValueError`），缺料只记一条 note。
- `paths.py` 导入时确保数据目录存在（`SELFDRIVE_HOME` 指向不存在的目录时，第一轮写 `wallet.lock` 不再 `FileNotFoundError`）。
- `iter_cycle --json` 的 stdout 只留 JSON：池子填充/灵感生成之类的进度打印在 `--json` 下改走 stderr（之前 `json.loads` 会被 `[ok] insp_xxx 灵感…` 那行顶掉）。
- `ledger.py` 不进公开包，改由 `local/ledger.example.py` 给接口样例；缺它时余额按 unknown 降级。
- 修 `burn_ratio()` 返回 float 时 `burn_signal()` 解包 trio 失败、静默归零的问题（两种返回形状都吃）。

### 引擎改进（本地 11-18 ~ 12-14，29 个文件 +527/-201）
- 新增 `core/rounds_cache.py`：探测结果缓存，`_probe_cached/_probe_store` 把重复探测压下来。
- `iter_cycle`：新增 `_consumed_from_cold`、`_score_gate_check`、`_signals_age_h`，消费计数和信号新鲜度控制更细。
- `curiosity`：新增 `not_news` / `_pub_age_days`，过期的旧闻不再进候选。
- `inspiration`：新增 `pending_inspiration` / `verified_ids`，未验证的灵感不重复计数。
- `introspect`：新增 `_body_at` / `_src_newer_than`，按源文件新旧挑条目。
- `optimize`：新增 `_sim_groups`，相似候选先合并成组再抽。
- `convergence / fatigue / archive_pool / learn / switchboard / housekeep / topic_*` 等：一轮清理与小修，去掉写死路径和重复计数。

## 2.0.0 — 2026-11-18

首个公开版：把私有运行环境里跑了两个月的自迭代引擎抽出来，去掉个人的一半。

### 发布
- `core/`：八个池子的料源 + 一圈引擎 + 机械判官 + 记账/疲劳/收敛护栏，29 个文件，纯标准库。
- 价值加分改成收缩公式 `(avg*w + 4*12)/(w+12)`：样本少往中位分靠，避免小样本把某一池顶死。
- `local/`：私货位定成自定义格式（余额、信号、课程表、片单、目标），缺文件即降级。

### 未发布（本地私有）
- `ledger.py` — 余额接入适配器：读本机配置与私有账本目录、打上游余额接口，硬编码本机路径
- `collect_signals.py` — 本机信号采集：CPU/内存/端口 + 使用者生理与作息信号（bio_signals）
- `curriculum_full.py` — 私人课程表（全量专业与课程清单），属定制内容
- `curriculum_v1_backup.py` — 同上旧版
- `perf_audit.py` — 本机硬件体检，含私有运维对象（浏览器缓存、交易页保活）
- `fetch_ape.py` — 个人片单抓取（写死某个 UP 主）
- `_t_k.py` — 临时草稿
