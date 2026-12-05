"""Localized text for diagnostic plots; numerical data and axes are shared."""
import re
from functools import lru_cache
from matplotlib import font_manager
from matplotlib.text import Text

_TERMS = dict(line.split("|") for line in """Elapsed observations|经过的观测数
Elapsed time|经过时间
Raw (standardized)|原始收益（已标准化）
Raw squared|原始收益平方
Residual squared|残差平方
Too few full-window starts|有效起点不足
Not computable|无法计算
No estimable lag correlations|各滞后相关性不可估计
Volume / absolute return|成交量／绝对收益
Volume / squared return|成交量／平方收益
First passage unavailable; see explanation|首达时间不可用，详见说明
Loss|下跌
Gain|上涨
hours|小时
seconds|秒
days|天
Pareto|帕累托
Before and after filtering|波动调整前后
Remaining volatility dependence|残差波动相关性
Coarse earlier / fine later|粗波动在前／细波动在后
Fine earlier / coarse later|细波动在前／粗波动在后
Time-scale asymmetry|时间尺度不对称
Two time directions|两个时间方向
Difference (orange minus blue)|方向差（橙线减蓝线）
Threshold (path standard deviations)|阈值（路径标准差倍数）
Empirical tail probabilities|经验尾部概率
Standard normal quantile|标准正态分位数
Standardized return order statistic|标准化收益次序统计量
Normal Q-Q comparison|正态 Q-Q 对照
Distance from path mean (standard deviations)|距均值的标准差倍数
Tail survival probability|尾部生存概率
Log return magnitude|对数收益绝对值
One observation / N|单个观测占比
Mean interval volume (declared unit)|区间平均成交量（声明单位）
Fraction reaching threshold|达到阈值的比例
Fraction of returns|收益占比
Window size|窗口大小
Waiting time|等待时间
Permutation median|置换中位数
permutation reference|置换参照
Poisson reference|泊松参照
Predefined range|预设范围
Rolling RMS|滚动均方根
Full-path absolute-return ACF|全路径绝对收益自相关
Chronological blocks|按时间分段
Absolute-return proxy|绝对收益代理
Squared-return proxy|平方收益代理
Return / volatility correlation|收益与波动相关性
Absolute-return correlation|绝对收益相关性
Absolute-return autocorrelation|绝对收益自相关
Absolute-return ACF|绝对收益自相关
Squared return|平方收益
Absolute return|绝对收益
Mean absolute return|平均绝对收益
Standardized return / residual|标准化收益／残差
Log return|对数收益
GARCH residual|GARCH 残差
Excess kurtosis|超额峰度
Tail index|尾指数
Gain tail|上涨尾
Loss tail|下跌尾
Right tail|右尾
Left tail|左尾
Autocorrelation|自相关
Correlation|相关性
Time (UTC)|时间（UTC）
Density|密度
Price|价格
base return observations|基础收益观测
base observations|基础观测
Base intervals|基础间隔
observations|观测
returns|收益
Lag|滞后
Skewness|偏度
Observed|观测
Raw|原始收益
Return|收益
Future mean|正滞后均值
Past mean|负滞后均值
Pointwise|逐点
CI|区间
Fit|拟合
Ref|参照
Fano factor|Fano 因子
Insufficient complete windows or events|完整窗口或事件不足
Insufficient data|样本不足
Insufficient pairs|配对不足
zero variance|零方差
unavailable|不可用""".splitlines())
_pattern = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(k) for k in sorted(_TERMS,key=len,reverse=True)) + r")(?![A-Za-z])",re.I)
_lookup = {k.lower():v for k,v in _TERMS.items()}

@lru_cache(maxsize=1)
def _font():
    for name in ("Noto Sans CJK SC","PingFang SC","Microsoft YaHei","WenQuanYi Zen Hei","Noto Sans CJK JP","Droid Sans Fallback","AR PL UMing TW"):
        if any(f.name == name for f in font_manager.fontManager.ttflist):
            return name
    return None

def chinese_labels(fig):
    font = _font()
    for obj in fig.findobj(Text):
        original = obj.get_text()
        localized = _pattern.sub(lambda m:_lookup[m[0].lower()],original)
        if original != localized:
            obj.set_text(localized)
            if font:
                obj.set_fontfamily(font)
