<h1 align="center">Financial Stylized Facts</h1>

<p align="center">A Python toolkit for empirical financial analysis and market simulation evaluation.</p>

<p align="center"><img alt="Python 3.10+" src="examples/reports/images/badge-python.svg">
  <a href="LICENSE"><img alt="MIT License" src="examples/reports/images/badge-license.svg"></a>
  <img alt="11 Stylized Facts" src="examples/reports/images/badge-facts.svg">
  <a href="https://github.com/dingv/financial-stylized-facts/releases/tag/v0.19.0"><img alt="GitHub release" src="examples/reports/images/badge-release.svg"></a></p>

<p align="center"><a href="README.md">English</a> · <a href="README_CN.md">简体中文</a> · <a href="#documentation">Documentation</a> · <a href="#demo-reports">Demo reports</a></p>

## Overview

How closely do simulated returns resemble a real market? Evaluate historical prices, simulated markets and synthetic time series against Cont’s eleven stylized facts. The toolkit estimates each property by asset and path, quantifies uncertainty and turns the results into an illustrated HTML report.

## Demo reports

<p align="center"><a href="examples/reports/images/assessment-overview.en.svg"><img src="examples/reports/images/assessment-overview.en.svg" width="860" alt="Eleven stylized facts across twelve market series"></a></p>

| Observations | Coverage | Source | Online reports |
| --- | --- | --- | --- |
| Daily adjusted stock closes | 2000–2013 | Quandl WIKI / Bokeh | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.html) |
| Daily available FX rates | 2010–2025 | Federal Reserve H.10 | [EURUSD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.html) · [USDJPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.html) |
| Daily reference prices and spot turnover | 2020–2025 | Coin Metrics | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.html) |
| Daily energy spot prices | 2010–2025 | U.S. EIA | [BRENT](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.html) · [HENRYHUB](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.html) |
| Daily metal accounting prices (UAH/oz) | 2010–2025 | National Bank of Ukraine | [GOLD_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.html) · [SILVER_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.html) |
| Hourly futures, December expiry | 2025-10 – 2025-11 | Binance Vision | [BTC_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.html) · [ETH_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.html) |

All twelve market examples use assessment rules v9 and offer a PDF in each report language. [Bilingual example gallery](https://dingv.github.io/financial-stylized-facts/examples/reports/)

## Report gallery

**AAPL · Daily adjusted prices and log returns, 2000–2013.**

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html"><img src="examples/reports/images/AAPL-price.en.svg" width="860" alt="Adjusted price and log returns"></a></p>

**Return distribution across horizons.** The Q–Q plot compares daily returns with Gaussian quantiles. The kurtosis panel follows raw returns and GARCH residuals across aggregation scales.

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html#p1-sf4"><img src="examples/reports/images/AAPL-gallery.en.svg" width="860" alt="Heavy tails and aggregational Gaussianity"></a></p>

**Inside the report · Volatility clustering.** Read the conclusion and interval estimates together with the autocorrelation curves below.

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html#p1-sf6"><img src="examples/reports/images/AAPL-report.en.png" width="860" alt="Excerpt of the AAPL volatility clustering assessment"></a></p>

<p align="center"><a href="https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html#p1-sf6"><img src="examples/reports/images/AAPL-acf.en.svg" width="860" alt="Return and volatility autocorrelations with pointwise intervals"></a></p>

## Features

- Analyze each asset and path separately while respecting session boundaries and missing observations.
- Estimate uncertainty with HAC or block bootstrap. Compare aggregation scales, fit GARCH models and inspect refitted Gaussian simulation references.
- Read conclusions alongside plots in an offline report. Reuse numerical results in CSV and JSON, and figures in PNG.

## Installation

For SF7, use `--conditional-model seasonality` for descriptive normalization without GARCH or `--conditional-model both` to retain the GARCH assessment and add a parallel comparison. The HTML report and `seasonality.csv` distinguish all usable normalized observations from the intersection with fitted, post-burn GARCH residuals. No filters are chained. Only GARCH has inferential results.

Following [Revisiting Cont’s stylized facts for modern stock markets](https://doi.org/10.1080/14697688.2025.2530637), subtract each day's mean return and divide by its population standard deviation. On a fixed grid, divide again by the across-day mean absolute standardized return for that local slot. Use `--timezone America/New_York --seasonality-day-start 17:00` for a New York close (default UTC midnight if unspecified). Grid intervals use start times, observations use timestamps and daily scaling only. Repeated local slots are averaged within day. Constant days, zero scales and slots observed on fewer than two usable days are excluded. Fewer than 20 days per retained slot triggers a heuristic warning, not a cutoff. In-sample normalization can suppress tails. The lag-one correlation uses only adjacent absolute returns within the same day and session. A dash indicates insufficient pairs or zero variance. Pooled descriptive moments can differ from segment-weighted GARCH estimates.

Use Python 3.10 or later. The conditional extra installs `arch` for GARCH analysis. SF7 defaults to constant-mean GARCH(1,1). Use `--conditional-mean ar1` for AR(1) or `--conditional-mean auto` for same-sample BIC selection.

```sh
git clone https://github.com/dingv/financial-stylized-facts.git
cd financial-stylized-facts
python -m pip install '.[conditional]'
```

For the project’s Conda environment, run the following inside the cloned repository.

```sh
conda env create -f environment.yml
conda activate financial-stylized-facts
python -m pip install --no-deps --no-build-isolation -e .
```

## Quick start

Generate the bundled AAPL example from the repository root:

```sh
python examples/run_reports.py --dataset AAPL --output demo-aapl
```

Open `demo-aapl/AAPL/report/index.html`. To analyze the same prepared data from Python:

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

The CLI and Python API default to Chinese. For English, use `fsf analyze-prepared demo-aapl/AAPL/input --output aapl-en --lang en` or pass `lang="en"` to `analyze_csv`. Both editions use the same English figures with localized report text and captions.

## Supported stylized facts

| # | Empirical property | Research question |
| --- | --- | --- |
| 1 | Absence of Linear Autocorrelations | Do earlier returns have a weak linear association with later returns? |
| 2 | Heavy Tails | How often do large standardized returns occur? |
| 3 | Gain/Loss Asymmetry | Do gains and losses differ in magnitude or frequency? |
| 4 | Aggregational Gaussianity | Do returns become closer to Gaussian as the horizon grows? |
| 5 | Intermittency | Do extreme returns cluster within particular counting windows? |
| 6 | Volatility Clustering | Do large absolute returns tend to follow large absolute returns? |
| 7 | Conditional Heavy Tails | Does GARCH adjustment reduce excess kurtosis while both adjusted tail measures remain above Gaussian benchmarks? |
| 8 | Slow Decay of Autocorrelation in Absolute Returns | Does volatility dependence persist at more distant lags? |
| 9 | Leverage Effect | How do signed returns relate to future volatility? |
| 10 | Volume/Volatility Correlation | Is contemporaneous trading volume associated with volatility? |
| 11 | Asymmetry in Time Scales | Does coarse volatility lead fine volatility more strongly than the reverse? |

Use `fsf export REPORT_DIR --lang both --pdf` to add bilingual PDF downloads to saved results without repeating the analysis. Chrome or Chromium is required for PDF export.

## Documentation

- [Usage and CLI](docs/usage.md)
- [Data formats and adapters](docs/data-guide.md)
- [Learning guide to the eleven facts](docs/learning-guide.md)
- [Methodology overview (English)](docs/methodology.md)
- [Formulas and implementation](docs/methods.md)
- [Assessment rules](docs/assessment-methods.md)
- [Method references](docs/references.md)

## References

1. Cont, R. (2001). [Empirical properties of asset returns: stylized facts and statistical issues](https://doi.org/10.1080/713665670). *Quantitative Finance*.
2. Ratliff-Crain, E., Van Oort, C. M., Koehler, M. T. K., & Tivnan, B. F. (2025). [Revisiting Cont’s stylized facts for modern stock markets](https://doi.org/10.1080/14697688.2025.2530637). *Quantitative Finance*.
3. Newey, W. K., & West, K. D. (1987). [A simple, positive semi-definite, heteroskedasticity and autocorrelation consistent covariance matrix](https://doi.org/10.2307/1913610). *Econometrica*.
4. Lo, A. W. (1991). [Long-term memory in stock market prices](https://doi.org/10.2307/2938368). *Econometrica*.
5. Jensen, M. H., Johansen, A., & Simonsen, I. (2003). [Inverse statistics in economics: the gain–loss asymmetry](https://doi.org/10.1016/S0378-4371%2802%2901884-8). *Physica A*.
6. Li, J., Liu, Y., Liu, W., Fang, S., Wang, L., Xu, C., & Bian, J. (2025). [MarS: a financial market simulation engine powered by generative foundation model](https://arxiv.org/abs/2409.07486). *ICLR*.
7. Künsch, H. R. (1989). [The jackknife and the bootstrap for general stationary observations](https://doi.org/10.1214/aos/1176347265). *The Annals of Statistics*.

[Cite the software](CITATION.cff).

## License

The software uses the [MIT License](LICENSE). See the [data guide and source licenses](data/README.md) for attribution and redistribution terms for the examples.
