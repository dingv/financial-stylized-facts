# Changelog

## Unreleased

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
