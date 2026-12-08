# 参考文献

| 文献 | 对应分析 |
| --- | --- |
| [Cont (2001), Empirical properties of asset returns: stylized facts and statistical issues](https://doi.org/10.1080/713665670) | 11 项典型事实的研究框架 |
| [Ratliff-Crain et al. (2025), Revisiting Cont’s stylized facts for modern stock markets](https://doi.org/10.1080/14697688.2025.2530637)；[开放预印本 v2](https://arxiv.org/abs/2311.07738v2) | 多事实联合评估、杠杆效应、粗细尺度方向 |
| [Katahira et al. (2019), Development of an agent-based speculation game for higher reproducibility of financial stylized facts](https://arxiv.org/abs/1902.02040) | 第 3.7 节和图 10 对照原始收益、GARCH 标准化收益和高斯分布 |
| [Andersen et al. (2000), Exchange Rate Returns Standardized by Realized Volatility Are (Nearly) Gaussian](https://www.nber.org/papers/w7488) | 外汇收益对波动率估计的敏感性 |
| [Li et al. (2025), MarS: a Financial Market Simulation Engine Powered by Generative Foundation Model](https://arxiv.org/abs/2409.07486)；[开源评估代码](https://github.com/microsoft/MarS/blob/main/market_simulation/examples/report_stylized_facts.py) | 极端事件 Fano、波动标准化的评估思路 |
| [Yamasaki et al. (2005), Scaling and memory in volatility return intervals in financial markets](https://doi.org/10.1073/pnas.0502613102) | 波动超阈事件的等待间隔及其时间结构 |
| [Newey & West (1987)](https://doi.org/10.2307/1913610) | Bartlett HAC 协方差 |
| [Lo (1991), Long-Term Memory in Stock Market Prices](https://doi.org/10.2307/2938368)；[Gould, Porter & Howison (2016), Appendix B.3](https://people.maths.ox.ac.uk/porterm/papers/long-memory-published.pdf) | 修正 R/S 与短期依赖检验 |
| [Jensen, Johansen & Simonsen, Inverse Statistics in Economics](https://arxiv.org/abs/cond-mat/0211039) | 对称收益阈值的首达时间 |

第 5 项沿用 Cont 的间歇性研究问题。Ratliff-Crain 等正式发表版第 3.5 节和表 3 使用极端事件计数的 Fano，表 A1 和图 A13、A14 补充讨论等待间隔及阈值。MarS 的开源示例按 60 分钟计数。本库新增的是八档窗口共享同一排列的最大统计量检验。

这些文献提供研究问题和方法依据；本库的估计量、采样和默认参数见[统计方法](methods.md)，不代表逐项照搬某篇文章的全部设置。

数值参考与依赖：[SciPy kurtosis](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.kurtosis.html)、[statsmodels ACF](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.acf.html)、[arch GARCH](https://bashtage.github.io/arch/univariate/introduction.html)、[arch 区块重采样](https://bashtage.github.io/arch/bootstrap/timeseries-bootstraps.html)。

参数化模拟参照的模型实现：[arch GARCH simulation](https://bashtage.github.io/arch/univariate/generated/generated/arch.univariate.GARCH.simulate.html)。本库每次重新估计模型；衰减比较及证据门槛见统计方法。

第 7 项采用 Cont 的两个经验方向。Ratliff-Crain 等的[预印本第 4.2 节及图 4](https://arxiv.org/html/2311.07738v2#S4.SS2) 用不同的日内波动率调整研究峰度。库内的区块检验、块长和 3σ 阈值属于可复现的操作规则。
