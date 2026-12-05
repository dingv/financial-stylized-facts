# Financial Stylized Facts

English | [简体中文](README_CN.md)

Evaluate Cont’s eleven empirical properties on price and volume series. The same Python API and command-line interface support empirical market research, market simulations and synthetic time-series evaluation. Each asset and path has its own estimates, uncertainty diagnostics and offline HTML report.

## Demo reports

| Source | Observations | Reports |
| --- | --- | --- |
| Bokeh / Quandl WIKI | Daily adjusted close | [AAPL](https://dingv.github.io/financial-stylized-facts/examples/reports/AAPL.html) · [MSFT](https://dingv.github.io/financial-stylized-facts/examples/reports/MSFT.html) |
| Federal Reserve H.10 | Daily available FX observations | [EURUSD](https://dingv.github.io/financial-stylized-facts/examples/reports/EURUSD.html) · [USDJPY](https://dingv.github.io/financial-stylized-facts/examples/reports/USDJPY.html) |
| Coin Metrics | Daily reference price and spot turnover | [BTC](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC.html) · [ETH](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH.html) |
| US EIA | Daily spot price | [BRENT](https://dingv.github.io/financial-stylized-facts/examples/reports/BRENT.html) · [HENRYHUB](https://dingv.github.io/financial-stylized-facts/examples/reports/HENRYHUB.html) |
| National Bank of Ukraine | Daily accounting price in UAH | [GOLD_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/GOLD_UAH.html) · [SILVER_UAH](https://dingv.github.io/financial-stylized-facts/examples/reports/SILVER_UAH.html) |
| Binance Vision | Hourly dated futures, Oct–Nov 2025 | [BTC_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/BTC_FUT_202512.html) · [ETH_FUT_202512](https://dingv.github.io/financial-stylized-facts/examples/reports/ETH_FUT_202512.html) |

The reports use the [bundled snapshots and their original licenses](data/README.md). Each report links to its Chinese edition.

## Installation

Python 3.10 or later is required. Install from the repository with the optional GARCH dependency to enable conditional-tail analysis:

```sh
git clone https://github.com/dingv/financial-stylized-facts.git
cd financial-stylized-facts
python -m pip install '.[conditional]'
```

The base installation (`python -m pip install .`) includes NumPy, SciPy, pandas, Matplotlib and Jinja2. The conditional extra installs `arch`.

## Quick start

Prepare canonical prices from the included Apple stock sample and generate an English report:

```sh
fsf prepare daily-csv data/examples/AAPL.csv --asset AAPL --date-column date --price-column adj_close --price-type adjusted-close --output prepared-aapl
fsf analyze-prepared prepared-aapl --output aapl-report --lang en
```

The equivalent Python evaluation reads the saved sampling configuration:

```python
import json
from pathlib import Path
from financial_stylized_facts import AnalysisConfig, analyze_csv

prepared = Path("prepared-aapl")
manifest = json.loads((prepared / "provenance.json").read_text())
config = AnalysisConfig(**manifest["analysis_config"])
result = analyze_csv(prepared / "prices.csv", "aapl-python", config,
                     lang="en", source_provenance=manifest)
```

Open `index.html` in the new output directory. Both interfaces default to Chinese (`zh`). Reports include anchored navigation, diagnostic plots and collapsible sections; CSV and JSON retain estimates, uncertainty intervals, configuration and source fingerprints.

## Input and configuration

Canonical CSV files contain `timestamp` and positive `price`. Supply a time zone for naive timestamps. Use asset, path and session identifiers to separate panels and trading segments. Declare interval volume and its unit explicitly. Log returns are differences between sampled log prices within each session. The grid, price staleness and missing-price policy determine which observations can be paired. [Input guide](docs/data-guide.md)

Select sampling frequency, confidence level, interval method (`auto`, `hac`, `mbb`, `cbb`), repetitions, block length, seed and SF1 MAACF thresholds. Fixed work budgets are optional. Statistical minimum sample sizes and the input-grid guard remain active. Run `fsf analyze --help` for the full interface.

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

These properties can vary by asset, market and horizon. Inconclusive evidence leaves the empirical question open. [Statistical methodology](docs/methodology.md)

## Reproducibility and scale

A pre-release benchmark evaluated 145,440 synthetic minute returns in 101 independent sessions on a shared AMD EPYC server. Generating the eleven-section report took 8 min 54 s and approximately 416 MiB peak resident memory. This was an engineering benchmark; input structure, hardware, fit convergence and configuration affect cost.

## References and citation

- Cont, R. (2001). Empirical properties of asset returns: stylized facts and statistical issues. *Quantitative Finance*, 1(2), 223–236. [DOI](https://doi.org/10.1080/713665670)
- Ratliff-Crain, E., Van Oort, C. M., Koehler, M. T. K., & Tivnan, B. F. (2025). Revisiting Cont's stylized facts for modern stock markets. *Quantitative Finance*, 25(9), 1343–1373. [DOI](https://doi.org/10.1080/14697688.2025.2530637)

These studies motivate the empirical questions. Joint inference, MAACF grading and the report’s decision rules include project-specific extensions. Cite the software version using [CITATION.cff](CITATION.cff) and credit the data source separately.

## License

[MIT](LICENSE) for the software. Dataset-specific attribution and redistribution terms apply to the examples.
