<h1 align="center">Financial Stylized Facts</h1>

<p align="center">用于金融实证分析与市场模拟评估的 Python 工具包。</p>

<p align="center"><img alt="Python 3.10+" src="examples/reports/images/badge-python.svg">
  <a href="LICENSE"><img alt="MIT License" src="examples/reports/images/badge-license.svg"></a>
  <img alt="11 Stylized Facts" src="examples/reports/images/badge-facts.svg">
  <a href="https://github.com/dingv/financial-stylized-facts/releases/tag/v0.19.0"><img alt="GitHub release" src="examples/reports/images/badge-release.svg"></a></p>

<p align="center"><a href="README.md">English</a> · <a href="README_CN.md">简体中文</a> · <a href="#文档">文档</a> · <a href="#真实市场报告">真实市场报告</a></p>

## 项目概览

模拟收益在多大程度上呈现真实市场的统计特征？用 Cont 的 11 项金融典型事实分析历史行情、模拟市场和合成时间序列。工具按资产和路径估计各项指标及其不确定性，并自动生成图文 HTML 报告。

## 真实市场报告

<p align="center"><a href="examples/reports/images/assessment-overview.en.svg"><img src="examples/reports/images/assessment-overview.en.svg" width="860" alt="12 组市场数据的 11 项评估结果"></a></p>

| 观测口径 | 覆盖时间 | 来源 | 在线报告 |
| --- | --- | --- | --- |
| 股票日频复权收盘价 | 2000–2013 | Quandl WIKI / Bokeh | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.zh.html) |
| 外汇日频有效报价 | 2010–2025 | Federal Reserve H.10 | [EURUSD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.zh.html) · [USDJPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.zh.html) |
| 日频参考价与现货成交额 | 2020–2025 | Coin Metrics | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.zh.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.zh.html) |
| 能源日频现货价格 | 2010–2025 | U.S. EIA | [BRENT](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.zh.html) · [HENRYHUB](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.zh.html) |
| 金属日频核算价（UAH/盎司） | 2010–2025 | National Bank of Ukraine | [GOLD_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.zh.html) · [SILVER_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.zh.html) |
| 12 月到期交割期货小时价格 | 2025-10 – 2025-11 | Binance Vision | [BTC_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.zh.html) · [ETH_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.zh.html) |

十二份市场示例使用评估规则 v9，均提供与页面语言一致的 PDF。 [中英文报告目录](https://dingv.github.io/financial-stylized-facts/examples/reports/)

## 报告及图表展示

**AAPL · 2000–2013 年日频复权价格与对数收益。**

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html"><img src="examples/reports/images/AAPL-price.en.svg" width="860" alt="复权价格与对数收益"></a></p>

**不同尺度下的收益分布。** Q–Q 图将日收益与高斯分位数对照；峰度图展示原始收益与 GARCH 残差随聚合尺度的变化。

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html#g0000-fact-4"><img src="examples/reports/images/AAPL-gallery.en.svg" width="860" alt="厚尾与聚合高斯化"></a></p>

**报告实览 · 波动聚集。** 对照报告中的结论、区间估计和下方自相关曲线。

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html#g0000-fact-6"><img src="examples/reports/images/AAPL-report.png" width="860" alt="AAPL 波动聚集评估原页节选"></a></p>

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html#g0000-fact-6"><img src="examples/reports/images/AAPL-acf.en.svg" width="860" alt="收益与波动的自相关及逐点区间"></a></p>

## 核心功能

- 按资产、路径独立分析，保留交易段边界与缺失观测。
- 使用 HAC 或区块 Bootstrap 估计区间，比较多个聚合尺度，拟合 GARCH 模型，并检查高斯模拟重拟合参照。
- 离线报告并列展示结论和图表；CSV、JSON 和 PNG 可用于复核和后续研究。

## 安装

需要 Python 3.10 或更新版本。`conditional` 扩展安装 GARCH 分析所需的 `arch`。 SF7 默认使用常数均值 GARCH(1,1)。可用 `--conditional-mean ar1` 显式选择 AR(1)，或用 `--conditional-mean auto` 按同一样本上的 BIC 选择。

```sh
git clone https://github.com/dingv/financial-stylized-facts.git
cd financial-stylized-facts
python -m pip install '.[conditional]'
```

如使用项目提供的 Conda 环境，在克隆后的仓库目录中运行以下命令。

```sh
conda env create -f environment.yml
conda activate financial-stylized-facts
python -m pip install --no-deps --no-build-isolation -e .
```

## 快速开始

在仓库根目录直接生成 AAPL 示例报告：

```sh
python examples/run_reports.py --dataset AAPL --output demo-aapl
```

打开 `demo-aapl/AAPL/report/index.html`。用 Python 分析同一份已转换数据：

```python
import json
from pathlib import Path
from financial_stylized_facts import AnalysisConfig, analyze_csv

prepared = Path("demo-aapl/AAPL/input")
manifest = json.loads((prepared / "provenance.json").read_text())
config = AnalysisConfig(**manifest["analysis_config"])
result = analyze_csv(prepared / "prices.csv", "aapl-python", config,
                     source_provenance=manifest)
```

CLI 和 Python API 默认生成中文报告。生成英文版可运行 `fsf analyze-prepared demo-aapl/AAPL/input --output aapl-en --lang en`，或向 `analyze_csv` 传入 `lang="en"`。两版共用同一套英文图，正文和图注随报告语言切换。

## 支持的金融典型事实

| # | 经验规律 | 研究问题 |
| --- | --- | --- |
| 1 | 收益线性相关较弱 | 过去与未来的收益是否仅有微弱的线性相关？ |
| 2 | 厚尾 | 标准化收益出现极端值的频率有多高？ |
| 3 | 涨跌不对称 | 上涨与下跌的幅度或频率是否不同？ |
| 4 | 聚合高斯化 | 随着收益聚合尺度增大，分布是否更接近高斯分布？ |
| 5 | 间歇性 | 极端收益是否集中在特定长度的窗口内？ |
| 6 | 波动聚集 | 较大的绝对收益之后，是否更容易再次出现较大的绝对收益？ |
| 7 | 条件厚尾 | GARCH 调整后，超额峰度是否下降，同时两项厚尾指标仍高于高斯基准？ |
| 8 | 绝对收益自相关缓慢衰减 | 较远滞后范围内是否仍有波动相关性？ |
| 9 | 杠杆效应 | 带符号收益与未来波动有怎样的关系？ |
| 10 | 成交量与波动相关 | 同期成交量是否与波动幅度相关？ |
| 11 | 时间尺度不对称 | 粗粒度波动在前时的相关性，是否强于细粒度波动在前时？ |

已有报告可用 `fsf export REPORT_DIR --lang both --pdf` 生成中英文 PDF 下载页，复用已保存的结果和图形。导出需要 Chrome 或 Chromium。

## 文档

- [使用与命令行](docs/usage.md)
- [数据格式与适配器](docs/data-guide.md)
- [11 项典型事实教学指南](docs/learning-guide.md)
- [统计方法概览（英文）](docs/methodology.md)
- [公式与实现](docs/methods.md)
- [评估规则](docs/assessment-methods.md)
- [方法参考文献](docs/references.md)

## 参考文献

1. Cont, R. (2001). [Empirical properties of asset returns: stylized facts and statistical issues](https://doi.org/10.1080/713665670). *Quantitative Finance*.
2. Ratliff-Crain, E., Van Oort, C. M., Koehler, M. T. K., & Tivnan, B. F. (2025). [Revisiting Cont’s stylized facts for modern stock markets](https://doi.org/10.1080/14697688.2025.2530637). *Quantitative Finance*.
3. Newey, W. K., & West, K. D. (1987). [A simple, positive semi-definite, heteroskedasticity and autocorrelation consistent covariance matrix](https://doi.org/10.2307/1913610). *Econometrica*.
4. Lo, A. W. (1991). [Long-term memory in stock market prices](https://doi.org/10.2307/2938368). *Econometrica*.
5. Jensen, M. H., Johansen, A., & Simonsen, I. (2003). [Inverse statistics in economics: the gain–loss asymmetry](https://doi.org/10.1016/S0378-4371%2802%2901884-8). *Physica A*.
6. Li, J., Liu, Y., Liu, W., Fang, S., Wang, L., Xu, C., & Bian, J. (2025). [MarS: a financial market simulation engine powered by generative foundation model](https://arxiv.org/abs/2409.07486). *ICLR*.
7. Künsch, H. R. (1989). [The jackknife and the bootstrap for general stationary observations](https://doi.org/10.1214/aos/1176347265). *The Annals of Statistics*.

[引用本软件](CITATION.cff)。

## 许可

软件采用 [MIT 许可证](LICENSE)。示例数据的署名与再分发条件见[数据说明及来源许可](data/README.md)。
