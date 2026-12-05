# Financial Stylized Facts

[English](README.md) | 简体中文

CLI 和 Python API 默认生成中文报告。选择英文时使用 `--lang en` 或 `analyze_csv(..., lang="en")`；两种语言共用统计结果。
**从市场价格与成交量生成金融典型事实的图文报告。**

面向股票、外汇、加密资产、商品、期货和期权等金融时间序列，覆盖 [Cont (2001)](https://doi.org/10.1080/713665670) 总结的 11 项 stylized facts。输入 CSV，即可得到独立 HTML 报告、统计表和可复核的计算结果，可用于真实市场研究及市场模拟器评估。

- **逐资产、逐路径分析**：分别展示收益分布、波动聚集、自相关和多尺度变化。
- **结果优先的报告**：逐项结论、关键数值和图形证据一起展示；HTML 离线可读，JSON、CSV 和 PNG 可继续用于研究。
- **不确定性估计**：提供区块重采样与 HAC 近似区间。
- **本地运行**：分析和报告生成无需大模型、API 密钥或在线服务。

## 真实数据示例

仓库包含真实历史数据、生成脚本和配套报告，克隆后即可运行。

![12 组真实市场数据的 11 项 stylized facts 评估总览](examples/reports/images/assessment-overview.png)

总览由下列示例报告自动生成，颜色对应各项评估结论。

| 数据 | 覆盖时间 | 来源 | 报告 |
| --- | --- | --- | --- |
| AAPL、MSFT 日频股票 | 2000–2013 | Quandl WIKI，经 Bokeh 数据集分发 | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.zh.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.zh.html) |
| EUR/USD、USD/JPY 日频汇率 | 2010–2025 | Federal Reserve H.10 | [EUR/USD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.zh.html) · [USD/JPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.zh.html) |
| BTC、ETH 日频参考价与现货成交额 | 2020–2025 | Coin Metrics | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.zh.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.zh.html) |
| Brent 原油、Henry Hub 天然气日频现货价 | 2010–2025 | U.S. EIA | [Brent](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.zh.html) · [Henry Hub](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.zh.html) |
| 黄金、白银日频核算价（UAH/金衡盎司） | 2010–2025 | National Bank of Ukraine | [黄金](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.zh.html) · [白银](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.zh.html) |
| BTC、ETH 交割期货小时价格 | 2025-10 至 2025-11，12 月到期 | Binance Vision | [BTC 期货](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.zh.html) · [ETH 期货](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.zh.html) |

数据来源和各样本许可见[数据说明](data/README.md)。

**AAPL：价格、收益与波动聚集**

![AAPL 真实价格与收益](examples/reports/images/AAPL-price.png)

![AAPL 收益与波动的自相关](examples/reports/images/AAPL-acf.png)

## 安装与运行

```bash
git clone https://github.com/dingv/financial-stylized-facts.git
cd financial-stylized-facts
conda env create -f environment.yml
conda activate financial-stylized-facts
python -m pip install --no-deps --no-build-isolation -e .

python examples/run_reports.py --dataset AAPL --output /tmp/fsf-aapl
```

打开 `/tmp/fsf-aapl/AAPL/report/index.html`。用 `--dataset all` 为十二组真实数据分别生成报告。

分析自己的分钟价格：

```bash
fsf analyze prices.csv --output /tmp/my-report \
  --frequency 5min --timezone Asia/Shanghai \
  --max-staleness 30s --price-type transaction
```

CSV 包含 `timestamp,price`，可选 `asset_id,path_id,session_id,volume`。完整参数见[使用指南](docs/usage.md)。

Python 接口：

```python
from financial_stylized_facts import AnalysisConfig, analyze_csv

result = analyze_csv(
    "prices.csv", "/tmp/my-report",
    AnalysisConfig(frequency="5min", timezone="Asia/Shanghai",
                   max_staleness="30s", price_type="transaction"),
)
```

## 分析内容

| Stylized fact | 报告中的分析 |
| --- | --- |
| 收益线性相关较弱 | 收益 ACF |
| 厚尾 | 收益密度、超额峰度、经验尾概率与 Q-Q |
| 涨跌不对称 | 左右尾、偏度、对称阈值首达时间 |
| 聚合高斯化 | 多尺度峰度与区块区间、GARCH 残差对照、左右尾指数箱线图 |
| 间歇性 | 多窗口 Fano 整体置换检验、滚动 RMS 与极端事件等待时间 |
| 波动聚集 | 绝对收益、平方收益 ACF |
| 条件厚尾 | GARCH 残差、模拟重拟合检验与模型检查 |
| 波动相关缓慢衰减 | 绝对收益自相关、远端 Mean ACF 联合区间与幂律指数区块重拟合区间 |
| 杠杆效应 | 收益与前后波动的相关 |
| 成交量与波动相关 | Pearson、Spearman 与分组图 |
| 时间尺度不对称 | 粗、细尺度波动的两个时间方向对照 |

## 文档

- [使用指南](docs/usage.md)：CSV 输入、命令行与报告阅读。
- [数据指南](docs/data-guide.md)：股票、汇率、加密资产、能源及 EBS 数据接入。
- [通用教学文档](docs/learning-guide.md)：理解 11 项指标、计算过程与评估结论。
- [统计方法](docs/methods.md)：公式与实现细节。
- [参考文献](docs/references.md)：方法来源与数值计算参考。

## 许可

代码采用 [MIT License](LICENSE)。示例数据及衍生报告的许可见[数据说明](data/README.md)。

## 参考文献

1. Cont, R. (2001). [Empirical properties of asset returns: stylized facts and statistical issues](https://doi.org/10.1080/713665670). *Quantitative Finance*, 1(2), 223–236.
2. Ratliff-Crain, E., et al. (2025). [Revisiting Cont’s stylized facts for modern stock markets](https://doi.org/10.1080/14697688.2025.2530637). *Quantitative Finance*, 25(9), 1343–1373.
3. Newey, W. K., & West, K. D. (1987). [A Simple, Positive Semi-Definite, Heteroskedasticity and Autocorrelation Consistent Covariance Matrix](https://doi.org/10.2307/1913610). *Econometrica*.
4. Lo, A. W. (1991). [Long-Term Memory in Stock Market Prices](https://doi.org/10.2307/2938368). *Econometrica*.
5. Jensen, M. H., Johansen, A., & Simonsen, I. (2003). [Inverse statistics in economics: The gain–loss asymmetry](https://doi.org/10.1016/S0378-4371%2802%2901884-8). *Physica A*.
6. Li, et al. (2025). [MarS: a Financial Market Simulation Engine Powered by Generative Foundation Model](https://arxiv.org/abs/2409.07486). *ICLR*.
