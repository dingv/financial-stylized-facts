# Financial Stylized Facts

[English](README.md) · 简体中文

**用价格与成交量估计 Cont 的 11 项金融典型事实。**

## 项目概览

通过同一套 Python API 或命令行分析真实市场、市场模拟和合成时间序列。每个资产、每条路径分别生成估计值、不确定性区间和离线 HTML 报告。

## 真实市场报告

![12 组真实市场数据的 11 项评估结果](examples/reports/images/assessment-overview.png)

每个色块对应一组数据在所列采样频率下的一项结论。第一列直接标注收益线性相关的强弱。点击下表中的报告可以查看结论背后的估计值。

| 观测口径 | 覆盖时间 | 来源 | 在线报告 |
| --- | --- | --- | --- |
| 股票日频复权收盘价 | 2000–2013 | Quandl WIKI / Bokeh | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.zh.html) |
| 外汇日频有效报价 | 2010–2025 | Federal Reserve H.10 | [EURUSD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.zh.html) · [USDJPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.zh.html) |
| 日频参考价与现货成交额 | 2020–2025 | Coin Metrics | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.zh.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.zh.html) |
| 能源日频现货价格 | 2010–2025 | U.S. EIA | [BRENT](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.zh.html) · [HENRYHUB](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.zh.html) |
| 金属日频核算价（UAH/盎司） | 2010–2025 | National Bank of Ukraine | [GOLD_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.zh.html) · [SILVER_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.zh.html) |
| 12 月到期交割期货小时价格 | 2025-10 – 2025-11 | Binance Vision | [BTC_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.zh.html) · [ETH_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.zh.html) |

## 报告预览

**AAPL · 从价格到波动聚集。** 第一幅图展示复权价格和对数收益。下方的报告截图展示了如何对同一样本评估波动聚集。

![AAPL 复权价格与对数收益](examples/reports/images/AAPL-price.png)

![AAPL 波动聚集报告截图，含结论、估计值及自相关曲线](examples/reports/images/AAPL-report.png)

阴影是逐滞后区间；绝对收益和平方收益图中的水平线标出预设滞后范围的平均自相关。[查看原尺寸 ACF 图](examples/reports/images/AAPL-acf.png)。

## 核心功能

- 按资产、路径独立分析，保留交易段边界与缺失观测。
- 使用 HAC 或区块 Bootstrap 估计区间，比较多个聚合尺度，拟合 GARCH 模型，并检查高斯模拟重拟合参照。
- 离线报告并列展示结论和图表；CSV、JSON 和 PNG 可用于复核和后续研究。

## 安装

需要 Python 3.10 或更新版本。`conditional` 扩展安装 GARCH 分析所需的 `arch`。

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

**命令行。** 转换仓库自带的 AAPL 快照，并在新目录中生成报告。

```sh
fsf prepare daily-csv data/examples/AAPL.csv --asset AAPL --date-column date --price-column adj_close --price-type adjusted-close --output prepared-aapl
fsf analyze-prepared prepared-aapl --output aapl-report
```

**Python API。** 读取相同的输入及其采样配置。

```python
import json
from pathlib import Path
from financial_stylized_facts import AnalysisConfig, analyze_csv

prepared = Path("prepared-aapl")
manifest = json.loads((prepared / "provenance.json").read_text())
config = AnalysisConfig(**manifest["analysis_config"])
result = analyze_csv(prepared / "prices.csv", "aapl-python", config,
                     source_provenance=manifest)
```

打开输出目录中的 `index.html`。两个接口默认生成中文报告；英文可用 `--lang en` 或 `lang="en"`。语言仅影响展示。

## 支持的金融典型事实

| # | 经验规律 | 研究问题 |
| --- | --- | --- |
| 1 | 收益线性相关较弱 | 过去与未来的收益是否仅有微弱的线性相关？ |
| 2 | 厚尾 | 标准化收益出现极端值的频率有多高？ |
| 3 | 涨跌不对称 | 上涨与下跌的幅度或频率是否不同？ |
| 4 | 聚合高斯化 | 随着收益聚合尺度增大，分布是否更接近高斯分布？ |
| 5 | 间歇性 | 极端收益是否集中在特定长度的窗口内？ |
| 6 | 波动聚集 | 较大的绝对收益之后，是否更容易再次出现较大的绝对收益？ |
| 7 | 条件厚尾 | 经 GARCH 标准化后，残差是否仍有厚尾？ |
| 8 | 绝对收益自相关缓慢衰减 | 较远滞后范围内是否仍有波动相关性？ |
| 9 | 杠杆效应 | 带符号收益与未来波动有怎样的关系？ |
| 10 | 成交量与波动相关 | 同期成交量是否与波动幅度相关？ |
| 11 | 时间尺度不对称 | 粗粒度波动在前时的相关性，是否强于细粒度波动在前时？ |

这些经验规律会随资产和时间尺度变化。区间证据不足时，方向仍未确定；有限滞后的相关性本身也不足以证明长记忆或因果关系。

## 文档导航

- [使用与命令行](docs/usage.md)
- [数据格式与适配器](docs/data-guide.md)
- [11 项典型事实教学指南](docs/learning-guide.md)
- [统计方法概览（英文）](docs/methodology.md)
- [公式与实现](docs/methods.md)
- [评估规则](docs/assessment-methods.md)
- [方法参考文献](docs/references.md)

## 可复现性与规模验证

复现实验时应保留输入快照、来源指纹、软件版本、采样配置及随机种子。发布前在共享 AMD EPYC 服务器上，以 **101 个交易段、145,440 条合成分钟收益**生成完整 11 项报告，耗时 **8 分 54 秒**，峰值常驻内存 **416 MiB**。实际耗时受硬件、交易段结构和模型收敛情况影响。

## 参考文献与引用

- Cont, R. (2001). Empirical properties of asset returns: stylized facts and statistical issues. *Quantitative Finance*, 1(2), 223–236. [DOI](https://doi.org/10.1080/713665670)
- Ratliff-Crain, E., Van Oort, C. M., Koehler, M. T. K., & Tivnan, B. F. (2025). Revisiting Cont's stylized facts for modern stock markets. *Quantitative Finance*, 25(9), 1343–1373. [DOI](https://doi.org/10.1080/14697688.2025.2530637)

以上论文提供经验规律与研究问题；联合推断和 MAACF 分级是本库的扩展。引用时请注明[软件版本](CITATION.cff)和数据提供方。

## 许可

软件采用 [MIT 许可证](LICENSE)。示例数据的署名与再分发条件见[数据说明及来源许可](data/README.md)。
