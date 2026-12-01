"""Fixed-design stress study for SF8; pointwise plotting bands omitted for speed."""
import csv
import sys
from time import monotonic
import numpy as np
from financial_stylized_facts.absolute_decay import loglog_decay
from financial_stylized_facts.data import AnalysisConfig
from tests.validation.validate_long_memory import fractional_gaussian_noise


def main():
    config = AnalysisConfig(volatility_max_lag=100, decay_bootstrap_reps=0, bootstrap_samples=200)
    writer = csv.writer(sys.stdout)
    writer.writerow(["trial","case","conclusion","beta","beta_low","beta_high","beta_status","seconds"])
    for trial in range(40):
        rng = np.random.default_rng(85000+trial)
        n = 4096
        eps = rng.normal(size=n+500)
        garch = eps.copy()
        var = 1.
        for i,z in enumerate(eps):
            garch[i] = np.sqrt(var)*z
            var = .05+.12*garch[i]**2+.83*var
        # |r| = exp(0.4 X) has population covariance proportional to
        # exp(0.16*rho_X(k))-1, asymptotically k^(-0.3) for H=0.85.
        fgn = fractional_gaussian_noise(rng,n,hurst=.85)
        cases = {"iid_normal":eps[-n:], "iid_t5":rng.standard_t(5,n), "garch":garch[-n:],
                 "long_memory":rng.choice([-1,1],n)*np.exp(.4*fgn),
                 "variance_break":eps[-n:]*np.repeat([.5,3.],n//2)}
        for name,x in cases.items():
            start = monotonic()
            row = loglog_decay([x],config)
            ci = row["beta_interval"]
            writer.writerow([trial,name,row["conclusion"],row["beta"],ci["lower"],ci["upper"],ci["status"],monotonic()-start])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
