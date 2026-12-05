# Financial Stylized Facts

English · [简体中文](README_CN.md)

**Estimate Cont’s 11 stylized facts from prices and trading volume.**

## Overview

Compare real markets, market simulations and synthetic time series using the same Python API or CLI. Each asset and path gets its own estimates, uncertainty intervals and offline HTML report.

## Demo reports

![Assessment of eleven properties across twelve market series](examples/reports/images/assessment-overview.en.png)

Each cell summarizes one assessment at the sampling frequency shown. The first column grades the magnitude of linear return dependence. Open a report to inspect the estimates behind a cell.

| Observations | Coverage | Source | Online reports |
| --- | --- | --- | --- |
| Daily adjusted stock closes | 2000–2013 | Quandl WIKI / Bokeh | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.html) |
| Daily available FX rates | 2010–2025 | Federal Reserve H.10 | [EURUSD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.html) · [USDJPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.html) |
| Daily reference prices and spot turnover | 2020–2025 | Coin Metrics | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.html) |
| Daily energy spot prices | 2010–2025 | U.S. EIA | [BRENT](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.html) · [HENRYHUB](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.html) |
| Daily metal accounting prices (UAH/oz) | 2010–2025 | National Bank of Ukraine | [GOLD_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.html) · [SILVER_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.html) |
| Hourly futures, December expiry | 2025-10 – 2025-11 | Binance Vision | [BTC_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.html) · [ETH_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.html) |

## Report preview

**AAPL · from prices to volatility clustering.** The first panel shows adjusted prices and log returns. The report excerpt below shows how the same sample is assessed for volatility clustering.

![AAPL adjusted prices and log returns](examples/reports/images/AAPL-price.en.png)

![AAPL volatility clustering section with conclusion, estimates and ACFs](examples/reports/images/AAPL-report.en.png)

The shaded bands are pointwise intervals. The horizontal segments mark the mean ACF over the prespecified lags for absolute and squared returns. [Open the full-size ACF figure](examples/reports/images/AAPL-acf.en.png).

## Features

- Analyze each asset and path separately while respecting session boundaries and missing observations.
- Estimate uncertainty with HAC or block bootstrap. Compare aggregation scales, fit GARCH models and inspect refitted Gaussian simulation references.
- Read conclusions alongside plots in an offline report. Reuse numerical results in CSV and JSON, and figures in PNG.

## Installation

Use Python 3.10 or later. The conditional extra installs `arch` for GARCH analysis.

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

**CLI.** Prepare the bundled AAPL snapshot and generate a report in a new directory.

```sh
fsf prepare daily-csv data/examples/AAPL.csv --asset AAPL --date-column date --price-column adj_close --price-type adjusted-close --output prepared-aapl
fsf analyze-prepared prepared-aapl --output aapl-report
```

**Python API.** Use the same prepared input and sampling configuration.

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

Open `index.html` in the output directory. Both interfaces default to Chinese. For English, pass `--lang en` or `lang="en"`. Language changes presentation only.

## Supported stylized facts

| # | Empirical property | Research question |
| --- | --- | --- |
| 1 | Absence of Linear Autocorrelations | Do earlier returns have a weak linear association with later returns? |
| 2 | Heavy Tails | How often do large standardized returns occur? |
| 3 | Gain/Loss Asymmetry | Do gains and losses differ in magnitude or frequency? |
| 4 | Aggregational Gaussianity | Do returns become closer to Gaussian as the horizon grows? |
| 5 | Intermittency | Do extreme returns cluster within particular counting windows? |
| 6 | Volatility Clustering | Do large absolute returns tend to follow large absolute returns? |
| 7 | Conditional Heavy Tails | Do tails remain heavy after GARCH standardization? |
| 8 | Slow Decay of Autocorrelation in Absolute Returns | Does volatility dependence persist at more distant lags? |
| 9 | Leverage Effect | How do signed returns relate to future volatility? |
| 10 | Volume/Volatility Correlation | Is contemporaneous trading volume associated with volatility? |
| 11 | Asymmetry in Time Scales | Does coarse volatility lead fine volatility more strongly than the reverse? |

These empirical properties vary across assets and horizons. An inconclusive interval leaves the direction open; finite-lag dependence alone cannot establish long memory or causation.

## Documentation

- [Usage and CLI](docs/usage.md)
- [Data formats and adapters](docs/data-guide.md)
- [Learning guide to the eleven facts](docs/learning-guide.md)
- [Methodology overview (English)](docs/methodology.md)
- [Formulas and implementation](docs/methods.md)
- [Assessment rules](docs/assessment-methods.md)
- [Method references](docs/references.md)

## Reproducibility and scalability

Keep the input snapshot, source fingerprint, software revision, sampling configuration and random seed with each report. A pre-release benchmark on a shared AMD EPYC server generated all eleven sections for **145,440 synthetic minute returns in 101 sessions** in **8 min 54 s**, with **416 MiB** peak resident memory. Runtime depends on the hardware, session structure and model convergence.

## References and citation

- Cont, R. (2001). Empirical properties of asset returns: stylized facts and statistical issues. *Quantitative Finance*, 1(2), 223–236. [DOI](https://doi.org/10.1080/713665670)
- Ratliff-Crain, E., Van Oort, C. M., Koehler, M. T. K., & Tivnan, B. F. (2025). Revisiting Cont's stylized facts for modern stock markets. *Quantitative Finance*, 25(9), 1343–1373. [DOI](https://doi.org/10.1080/14697688.2025.2530637)

The papers motivate the empirical questions. Joint inference and MAACF grading are project-specific extensions. Cite the software version using [CITATION.cff](CITATION.cff) and credit the data provider.

## License

The software uses the [MIT License](LICENSE). See the [data guide and source licenses](data/README.md) for attribution and redistribution terms for the examples.
