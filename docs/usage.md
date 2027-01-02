# 使用指南

## 先运行真实数据示例

在项目 Conda 环境中执行：

```bash
python examples/run_reports.py --dataset AAPL --output /tmp/fsf-aapl
```

打开 `/tmp/fsf-aapl/AAPL/report/index.html`。页面先展示 11 项评估总览，再给出各项关键数值与图形证据。说明由统计结果和固定规则生成，无需 GPT。指标解释与判读规则集中在[通用教学文档](learning-guide.md)。

## 准备自己的 CSV

| 字段 | 含义 |
| --- | --- |
| `timestamp` | 日期时间；带时区，或通过 `--timezone` 明确指定 |
| `price` | 有限且大于零的价格 |
| `asset_id` | 可选，资产名称；默认 `series` |
| `path_id` | 可选，路径名称；默认 `observed` |
| `session_id` | 可选，连续交易段；不同段之间不计算收益或相关配对 |
| `volume` | 可选，截至该时间戳的基础区间成交量，需声明单位 |

每个资产、路径单独计算。空白价格默认报错；显式使用 `--allow-missing-prices` 时保留缺口，不插值。无穷、非正价格或无法识别的数值始终报错。

## 分钟或逐笔价格

```bash
fsf analyze prices.csv --output /tmp/intraday-report \
  --frequency 5min --timezone Asia/Shanghai \
  --max-staleness 30s --price-type transaction
```

每五分钟取一次不晚于端点的最后价格，最多向前寻找 30 秒；更旧则留空。收益为相邻端点的对数价差，不重叠。相同时间戳按文件行顺序取最后一条。参数中的 30 秒只是示例，并非适用于所有数据。

未提供 `session_id` 时，默认按指定时区的日期分段，不计算跨日收益。跨夜连续序列可显式设置 `--session-policy continuous`。程序没有内置交易所日历，午休、休市与长缺口需要据数据明确处理。

## 日频价格

```bash
fsf analyze daily.csv --output /tmp/daily-report \
  --sampling observations --observation-unit trading-day \
  --timezone UTC --price-type adjusted-close
```

此时按源观测顺序计算，不填充周末。lag 1 表示相邻观测，可能跨越周末或假日，不是固定 24 小时。源文件未出现的交易日不会自动补齐，应先核对日期覆盖。股票、FRED 和 EBS 原始文件的转换见[数据指南](data-guide.md)。

## 调整分析尺度

```bash
fsf analyze prices.csv --output /tmp/multiscale-report \
  --frequency 1min --timezone UTC --price-type midquote \
  --max-lag 30 --aggregation-factors 1 5 15 60 \
  --rms-window 30 --volatility-max-lag 300 --coarse-factor 30
```

这里普通 ACF 最多观察 30 分钟，分布比较 1、5、15、60 分钟收益；RMS 使用过去 30 个基础收益。粗细波动方向图一步为 30 个基础间隔。日频观测模式中的这些数值均表示观测数量。

密度图不混合路径，也不默认叠加正态曲线。峰度直接从收益计算，与 KDE 平滑曲线无关。近似区间及其假设见[统计方法](methods.md)；完整选项用 `fsf analyze --help` 查看。

## SF1 主要滞后范围

默认 `--sf1-lag-range auto`。秒级网格和逐笔事件观测用 lag 2–10，其他样本默认用 1–10。用 `--sf1-lag-range 2:15` 或 `AnalysisConfig(sf1_lag_range=(2, 15))` 指定含两端的范围。以 `--sf1-weak-threshold`（默认 0.05）和 `--sf1-clear-threshold`（默认 0.10）设置两级的包含式上限，Python 对应 `sf1_weak_threshold` 和 `sf1_clear_threshold`。主要范围、三个固定范围的幅度与阈值存于 `results.json` 和 `assessment.csv` 的 SF1 证据字段。

## SF11 粗粒度窗口

CLI 的 `--coarse-factor auto` 和 Python 的 `AnalysisConfig(coarse_factor="auto")` 是默认设置，按声明的采样元数据选择粗窗口。日频选 5，分钟网格选 30，秒级、逐笔和其他频率沿用 30。数值表示每个粗窗口的基础收益数。可用 `--coarse-factor 30` 或 `AnalysisConfig(coarse_factor=30)` 显式指定；从旧报告读取保存的数值配置也会保留该值。JSON 的 `timescale_asymmetry` 中记录 `requested_factor`、生效的 `factor` 和 `factor_selection_reason`，`timescale_means.csv` 同步记录。

## 成交量

含 `volume` 时需添加 `--volume-kind interval --volume-unit shares`（或真实单位）。它必须已经按分析频率汇总，表示结束于本行时间戳的区间量；程序不把逐笔量、累计量或报价次数自动当作该区间成交量。量缺失留空，真实零成交量填 0。

按实际口径声明单位。例如 EUR 表示成交的欧元数量，`trades` 表示成交笔数，`quote_updates` 表示报价更新次数。报价次数或口径不明的 `ticks` 会显示第 10 项不适用。固定笔数的事件时间数据可使用实际成交数量或金额作为有变化的量。同期 Pearson 和 Spearman 的区间可在 `results.json` 的 `groups[].volume_volatility.intervals` 查看。

## 输出文件

| 文件 | 用途 |
| --- | --- |
| `index.html` | 可独立复制、离线打开的图文报告 |
| `absolute_decay.csv` | 绝对收益的逐滞后 Pearson 相关、配对数和逐点 95% 区间 |
| `assessment.csv` | 与 HTML 一致的逐项结论、证据类型、关键数值和规则版本 |
| `timescale_means.csv` | 第 11 项两种先后方向的平均相关与 Mean D，含粗／基础 lag 范围、区间和不可用原因；JSON 路径为 `groups[].timescale_asymmetry.means` |
| `volume_lag.csv` | 成交量与前后绝对／平方收益相关、配对数及 lag 单位 |
| `volume_lag_intervals.csv` | 量价滞后的逐点区间、家族校正区间和实际方法 |
| `summary.csv` | 样本量、峰度、均值、标准差等摘要 |
| `observations.csv` | 保留的详细观察，兼容原有分析流程 |
| `results.json` | 完整统计、配置、版本和输入哈希 |
| `figures/` | 可用于论文或演示的 PNG |
| 其他 CSV | ACF、多尺度、量价、首达时间、区间等逐项结果 |

输出目录必须尚不存在，程序不会覆盖已有报告。数据不足或不适用的项目保留原因，JSON 中以 `null` 表示不可计算值。CSV 在内存中处理，超大逐笔文件应先转换或选择研究范围。

## 在程序中读取评估结果

```python
for group in result["groups"]:
    for fact in group["assessment"]["by_fact"].values():
        print(group["asset_id"], group["path_id"], fact["name"],
              fact["label"], fact["evidence_level"], fact["metrics"])
```

每条记录包含 `conclusion`、`summary`、`metrics`、`evidence`、`rule_id` 和 `computation_status`。schema 0.16、评估规则版本 5 提供不对称的 `asymmetry_evidence`、`direction`、`classical_alignment`、`directional_basis` 字段，以及独立的量价滞后结果。与经典方向相反的有支持结果使用 `conclusion=opposite_direction`。已有数值字段及 `findings` 保留。详细规则见[教学文档](learning-guide.md)。

第 5 项的整体 p、最强尺度、随机种子、置换次数和状态见 `intermittency_global.csv`，各次置换的 T 见 `intermittency_null.csv`。等待时间概览、完整间隔、段边界及经验/参照曲线分别见 `waiting_summary.csv`、`waiting_intervals.csv`、`waiting_boundaries.csv` 和 `waiting_ccdf.csv`。

三项证据输出：`intermittency.csv`（各窗口 Fano、校正 p、覆盖）、`conditional_inference.csv`（各段残差模拟参照和模型检查）、`decay_models.csv`（各时间段/范围的两模型参数、误差和偏好）。

第 5 项默认使用 `AnalysisConfig(intermittency_quantile="auto")`。固定阈值可用 `fsf analyze ... --intermittency-quantile 0.99` 或 `AnalysisConfig(intermittency_quantile=0.99)`，数值范围为 [0.9, 1)。旧转换清单中的数值按固定阈值处理。真实与模拟市场宜固定同一分位数；使用 auto 时先核对最终分位数。JSON 及 `intermittency_global.csv` 记录请求值、实际分位数、尝试过的阈值与事件数，以及选择原因。

相关参数：`--intermittency-windows 10 20 30 40 50 60 80 100`、`--intermittency-quantile auto`、`--permutation-reps 999`、`--conditional-bootstrap-reps 199`。次数设为 0 可关闭相应随机参照。可选资源上限示例为 `--permutation-max-work 20000000`、`--conditional-bootstrap-max-work 2000000`，按每条路径分别计；完整原因保存在 JSON。

主要相关检验明细见 `primary_dependence_intervals.csv`，包含实际带宽、配对数、样本门槛和 Holm 校正 p。第 4 项的 `aggregation_trend.csv` 分列带符号峰度下降（`kurtosis_declining`）、正峰度向零回落（`descriptive_trend`）和统计支持（`statistical_support`，空值表示未能推断）。第 3 项的 `estimate` 保留全样本偏度，`inference_estimate` 和区间使用相同保留样本，`coverage` 给出比例。第 3 项多尺度普通偏度见 `skewness_scales.csv` 和 `asymmetry.scales`，基础尺度的分位数偏度区间保留在边际区间输出中；`inference_status` 区分已计算、部分计算和不可用，稳定性单独记录。方法及开源实现对照见[评估方法](assessment-methods.md)。

## 选择置信区间

`fsf analyze` 可在已有采样参数后追加以下选项。Python 的 `AnalysisConfig` 使用同名下划线参数。

```bash
fsf analyze prices.csv --output /tmp/mbb-report --frequency 5min --timezone UTC \
  --ci-method mbb --confidence-level 0.95 --bootstrap-samples 1000 \
  --block-length cube_root --lag-adjustment holm
```

| 选项 | 作用 |
| --- | --- |
| `--ci-method auto/hac/mbb/cbb` | 默认 auto 沿用各指标原有主要方法。显式指定后，不支持的指标保留点估计，并记录区间不可用原因。 |
| `--confidence-level` | 逐点区间水平，默认 0.95；相关性家族检验的显著性水平为 1 减去该值。 |
| `--bootstrap-samples` | 显式设置优先于旧参数 bootstrap_reps。auto 沿用旧默认 399；显式区块方法默认 1000。旧参数非默认值继续生效，0 关闭重采样。 |
| `--block-length` | 固定正整数，或 cube_root，即有效样本数（相关性为配对数）的立方根向下取整，最少 1。显式 MBB/CBB 默认 cube_root。未指定时 auto 保留原先的尺度和块长方案。 |
| `--hac-bandwidth` | 0–1000 的整数或 auto。主要 HAC 自适应规则取 lag 绝对值与 Newey–West 样本量规则中的较大值。过短带宽返回原因。 |
| `--lag-adjustment holm/bonferroni` | 波动 ACF、杠杆和粗细尺度差的逐 lag 家族，默认 Holm。量价滞后保留独立的 Bonferroni 家族。 |
| `--ci-sensitivity` | 显式选择主要方法时，额外计算原有多带宽 HAC 稳定性对照，写入数值结果。auto 保留旧带宽对照。 |

第 9 项的 `leverage_means.csv` 给出两种代理的 future、past 和 difference 共六行，包括 K、最少配对数、估计值、区间、实际方法与不可用原因。JSON 同步保存在 `groups[].dependence_uncertainty.leverage_means`。逐 lag 曲线和 lag 1 保存在 `leverage.csv`。逐 lag 的主要区间见 `primary_dependence_intervals.csv`，带宽对照见 `dependence_intervals.csv`，量价滞后见 `volume_lag_intervals.csv`。边际统计见 `uncertainty.csv`，多尺度峰度与左右尾指数见 `scale_intervals.csv`。详细状态、阈值、种子及样本范围见 `results.json`。分日数据应提供正确的 session_id；连续采样模式按声明的交易段分析，隔夜交易日历需由数据提供。

### 多交易日计算与资源配置

SF7 输出中，`conditional_summary.csv` 每条路径一行，包含合格段拟合情况、覆盖率、整体统计量、区块区间状态、高斯参照状态与主判定。`conditional.csv` 按段给出参数和描述量，`conditional_attempts.csv` 保留各均值模型的初值、优化退出码、参数合法性与选择记录。负对数似然在标准化单位比较，输出的 μ、ω 恢复到原始单位。参数参照无法判断时 `formal_support` 为空。

`results.json` 中 `conditional_tails.status` 覆盖所有连续段，含过短段。`eligible_fit_status` 只看达到门槛的段。`attempted_points` 计尝试拟合的原始收益，`n_fit` 只计入选解的拟合样本，`n_evaluated` 计剔除初始化期后的残差。`evaluated_fraction` 的分母是所有有效收益。若合格段仅部分成功，`uncertainty.estimates` 为空，`subset_estimates` 仅供描述，`estimate_scope` 为 `fitted_subset_only`。

SF7 的均值模型由 `--conditional-mean constant|ar1|auto` 设置，默认是 `constant`。`auto` 在相同收益范围比较两种模型的 BIC，并在每次区块重采样和高斯模拟重拟合时重复选择。

默认完成所有合格窗口、连续段和预设重复。各项 `*_max_work`、`garch_max_points`、`garch_max_segments` 和 `long_memory_max_windows` 默认为 `None`，也可以在 Python API 中指定正整数。CLI 使用对应的连字符参数，例如 `--permutation-max-work 20000000`。采样网格保护、GARCH 优化器最大迭代次数、最少样本与有效重复要求仍然适用。每个交易段独立处理；当日分钟收益不足 500 条时，该段不参与 GARCH。SF7 的区块区间需要全部合格段完成拟合，并按实际评估数加权。高斯模拟的逐段参照沿用按计划段数的校正。

SF5 在每段均匀无放回抽取固定数量的事件位置；所有窗口和等待间隔共用同一组位置，仅接受与观测资格集合一致的排列。新算法固定种子可复现，与历史稠密洗牌的随机序列可能不同。JSON 记录抽样器、尝试与接受次数、计划工作量和显式预算。CLI 在长任务运行时报告 GARCH 段和 Bootstrap 尺度。


## 报告语言 / Report language

`fsf analyze`、`fsf analyze-prepared` 和 `fsf demo` 支持 `--lang zh`（默认）和 `--lang en`。Python API 使用关键字参数 `analyze_csv(..., lang="en")`。报告正文、表格和图注使用所选语言，图内文字统一使用英文。两种语言共用 `figures/` 中的图片和数值导出。

To render the English edition from an existing 0.17 report directory, read its saved results and figures. Both languages use the same English PNGs. This step does not fit models or resample returns:

```python
import json
from pathlib import Path
from financial_stylized_facts.report_view import render_report

folder = Path("aapl-report")
results = json.loads((folder / "results.json").read_text(encoding="utf-8"))
(folder / "index.en.html").write_text(render_report(results, folder, lang="en"), encoding="utf-8")
```

## PDF 下载

在 `fsf analyze` 或 `fsf analyze-prepared` 后加 `--pdf`，可在生成 HTML 时同时导出所选语言的 PDF。已有报告可直接从保存的结果和图形重建中英文页面。

```bash
fsf export REPORT_DIR --lang both --pdf
```

两个入口为 `index.zh.html` 和 `index.en.html`，各自顶部提供同语言 PDF。下载名采用报告标题及语言。PDF 打印全部资产和路径的正文、核心表格和图形，折叠的补充结果可在 HTML 查看，完整数值见 JSON 和 CSV。默认仅生成 HTML。使用系统 Chrome 或 Chromium，可用 `FSF_CHROME` 指定可执行文件。中文 PDF 的生成环境需要安装中文字体，例如 Noto Sans CJK SC。
