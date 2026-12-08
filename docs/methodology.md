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

Does GARCH adjustment reduce excess kurtosis while the adjusted returns remain heavy-tailed? Constant-mean GARCH(1,1) is the default. AR(1) and same-sample BIC selection are also available. Rule v9 checks whether the adjusted excess kurtosis and the two-sided 3σ exceedance probability clear zero and 0.270% respectively at the lower bound of every prespecified block-bootstrap interval. It also requires a positive reduction in excess kurtosis on aligned observations. Two interval checks plus a reduction yield statistical support. One interval check, or two with no reduction, yields indicative evidence. Two usable checks without support yield insufficient evidence. A missing required interval or statistic leaves the assessment unavailable.

Gaussian GARCH simulation and residual serial dependence diagnostics accompany the results. Inference concerns the GARCH-adjusted empirical distribution. Residual dependence makes attribution to the innovations uncertain.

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

SF1 thresholds are operational magnitude categories defined by this library. SF7 uses evaluated-count weighted averages of within-segment statistics. Each replicate samples the raw returns in time blocks within each segment, refits the original GARCH workflow, and repeats BIC selection in auto mode. The original initialization loss and before/after alignment apply to each replicate. The procedure assumes approximately stationary, weakly dependent returns within segments, independent segments and suitable moments for the statistics, including a finite eighth moment for conventional asymptotic kurtosis intervals. Block joins approximate the original dynamics. Sparse exceedances, persistent volatility, unstable fits and nearly tied models can impair coverage. The optional paired interval for the kurtosis reduction quantifies uncertainty without entering the decision. The Gaussian GARCH diagnostic still uses a separate parametric reference.

The primary rules and operational thresholds extend [Cont (2001)](https://doi.org/10.1080/713665670) and [Ratliff-Crain et al. (2025)](https://doi.org/10.1080/14697688.2025.2530637). See the [detailed Chinese methodology](methods.md) for estimators, eligibility rules and simulation details.
