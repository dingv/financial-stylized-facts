"""Fixed-seed calibration of the whole configured eight-window test."""
import csv
import sys
import time
import numpy as np

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.intermittency import intermittency_test
from tests.test_conditional import sampled, garch_returns


def main():
    writer=csv.writer(sys.stdout)
    writer.writerow(["case","trial","p","t","strongest_window","local_rejections","median_wait","max_wait","seconds"])
    config=AnalysisConfig()
    for trial in range(400):
        rng=np.random.default_rng(52000+trial)
        n=2000
        burst=rng.normal(size=n)*.3
        burst[800:900]*=15
        cases={"normal":rng.normal(size=n),"student_t5":rng.standard_t(5,n),
               "garch":garch_returns(62000+trial,n),"burst":burst}
        for name,x in cases.items():
            start=time.monotonic()
            result=intermittency_test(sampled(x),config,f"{name}-{trial}")
            wait=result["waiting"]
            writer.writerow([name,trial,result["p_value"],result["t"],result["strongest_window"],
                             sum(r["reject"] for r in result["rows"]),wait["median"],max(wait["intervals"]),time.monotonic()-start])
        sys.stdout.flush()


if __name__=="__main__":
    main()
