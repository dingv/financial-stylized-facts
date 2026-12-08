# Changelog

## 0.19.0 · 2026-12-08

### Conditional heavy tails (SF7)

- Assessment rules v9 use within-segment block bootstrap intervals for adjusted excess kurtosis and the two-sided 3σ tail probability. Every replicate refits GARCH and repeats same-sample BIC selection in auto mode.
- Statistical support requires both intervals to clear their Gaussian references at every configured block length, plus a positive point-estimate reduction in matched-sample excess kurtosis.
- Retain constant mean as the default, with explicit AR(1) and auto modes. Keep the Gaussian GARCH reference and residual diagnostics as supplementary information. Display residual time dependence as a subdued note with the attribution caveat in the supplementary results.

### Reporting

- Add opt-in PDF exports with Chrome or Chromium through the CLI and saved-report export. Chinese and English views use the same figures.
- Refresh the twelve bilingual market examples with v9 results and language-specific PDF downloads.

## 0.18.0 · 2026-12-07

### Conditional heavy tails (SF7)

- Keep constant-mean Gaussian GARCH(1,1) as the default. Add explicit AR(1) and same-sample BIC selection via `conditional_mean` or `--conditional-mean`.
- Repeat the requested mean-model workflow inside each Gaussian reference refit. Retain the default 199 replications and the existing tail and residual-diagnostic thresholds.
- Assessment rules v8 report empirical tail measures, Gaussian-reference support and model adequacy separately. For historical replication, pin the original evaluator revision and reuse the saved input and configuration.
- Reuse the selected mean-model setting for the supplementary GARCH curves in SF4. The raw-return aggregation decision is unchanged.

### Reporting and internationalization

- Render one set of English figures for both report languages. Report text, tables, and captions remain localized.
- Include folded supplementary results in PDF printing and keep report tables within the printable width.

## 0.17.0 · 2026-12-05

### Statistical methodology
- Describe linear dependence using configurable mean absolute ACF thresholds. Add multiscale skewness, kurtosis and tail diagnostics.
- Evaluate intermittency using a joint permutation maximum, clustering and leverage using prespecified lag averages, and time-scale asymmetry using a joint directional contrast.
- Estimate finite-range persistence and decay uncertainty. Assess conditional heavy tails across eligible segments with a weighted, refitted Gaussian GARCH reference.

### Performance and scalability
- Use sparse within-segment event positions for permutations. Make work budgets and segment coverage limits opt-in, retaining sample and grid safeguards.

### Reporting and internationalization
- Provide English and Chinese market reports from shared estimates, an English CLI reference, bilingual introductory documentation and twelve refreshed demonstrations.

### Compatibility and limitations
- Existing report calls default to Chinese. Explicit historical budgets are respected. New sampler streams, defaults and assessment rules can change results; preserve the software revision, input and configuration for historical reproduction.
- MAACF categories are descriptive. Segment-weighted conditional-tail inference assumes independent segment simulations. Finite-range decay and lagged associations do not establish long memory or causation.
