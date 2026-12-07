# Statistical methodology

Compute log returns within asset, path and session, preserving the sampling clock. Record eligible pair counts, contiguous runs and discarded partial blocks. Compare the primary estimate and its configured uncertainty interval before interpreting supplementary plots.

## 1. Absence of Linear Autocorrelations

Do earlier returns have a weak linear association with later returns? Read mean absolute ACF over the configured lag range. The two thresholds grade magnitude descriptively. Pointwise intervals describe individual lags.

## 2. Heavy Tails

How often do large standardized returns occur? Compare excess kurtosis with zero and the two-sided three-standard-deviation exceedance rate with the Gaussian value of 0.27%. A few observations can dominate the fourth moment.

## 3. Gain/Loss Asymmetry

Do gains and losses differ in magnitude or frequency? The ordinary skewness curve and its pointwise intervals show direction across aggregation scales. Quantile skewness, tail frequencies and first-passage curves provide complementary views.

## 4. Aggregational Gaussianity

Do returns become closer to Gaussian as the horizon grows? The primary trend uses absolute excess kurtosis across eligible scales. Raw returns cover the full sample; residuals require a successful GARCH fit at each scale. The two curves can have different coverage.

## 5. Intermittency

Do extreme returns cluster within particular counting windows? The shaded Fano ranges describe within-segment random permutations. One joint maximum across windows supplies the overall p-value. Event marks and waiting times show where clustering occurs.

## 6. Volatility Clustering

Do large absolute returns tend to follow large absolute returns? A positive lower confidence bound for mean absolute-return ACF supports clustering over the prespecified lags. Squared returns provide a second volatility proxy.

## 7. Conditional Heavy Tails

Do tails remain heavy after GARCH standardization? Constant-mean GARCH(1,1) is the default. Explicit AR(1) and same-sample BIC selection are also available. Each Gaussian simulation repeats the requested fit, including BIC selection in auto mode. Reports separate the observed tail measures, the Gaussian reference and two residual diagnostics. Both tail tests must support the alternative and the residual diagnostics must pass for formal statistical support. If both tail tests support the alternative but the diagnostics fail or are unavailable, the report retains empirical support with an inference limitation. Multiple eligible segments use residual-count weights and common replication indices.

## 8. Slow Decay of Autocorrelation in Absolute Returns

Does volatility dependence persist at more distant lags? Read the far-lag mean ACF together with the fitted power exponent and its block-bootstrap interval. The classic reference slopes are visual guides. Finite-lag persistence alone cannot establish asymptotic long memory.

## 9. Leverage Effect

How do signed returns relate to future volatility? Positive lags place returns first. The mean future absolute-return correlation determines direction; comparison with negative lags addresses time asymmetry. Currency quotation direction affects the sign.

## 10. Volume/Volatility Correlation

Is contemporaneous trading volume associated with volatility? The primary estimate is lag-zero Pearson correlation with absolute returns. Spearman correlation, volume groups and lead–lag curves provide supplementary evidence. Interpret volume in the recorded unit.

## 11. Asymmetry in Time Scales

Does coarse volatility lead fine volatility more strongly than the reverse? Mean D averages fine-first minus coarse-first correlation over coarse lags. Negative values indicate the classical direction. Local reversals may be hidden by an average.

## Uncertainty and scope

HAC estimates a long-run variance from aligned score contributions with Bartlett weights. Joint lag contrasts include cross-lag and cross-direction dependence. Moving and circular block resampling respect segment boundaries. Nonlinear statistics use supported block procedures; unavailable intervals retain a diagnostic status. Percentile reference ranges under a simulated null and sampling confidence intervals have different interpretations.

SF1 thresholds are operational magnitude categories defined by this library. In SF7 the observed and simulated quantities are weighted averages of within-segment statistics, with weights proportional to evaluated residual counts. The average segment kurtosis generally differs from kurtosis of pooled residuals. Simulate independent Gaussian innovations in each segment and refit each model. A joint replicate retains its original index across all segments. Count failed joint replicates conservatively, and withhold inference when fewer than 95% are valid or an eligible segment lacks a reference. Both upper-tail statistics must support the alternative; the two residual Q10 diagnostics are assessed separately. Overall support applies to the weighted series and allows heterogeneity across sessions.

The primary rules and operational thresholds extend [Cont (2001)](https://doi.org/10.1080/713665670) and [Ratliff-Crain et al. (2025)](https://doi.org/10.1080/14697688.2025.2530637). See the [detailed Chinese methodology](methods.md) for estimators, eligibility rules and simulation details.
