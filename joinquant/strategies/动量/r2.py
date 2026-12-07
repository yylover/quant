import numpy as np
import matplotlib.pyplot as plt
from matplotlib import font_manager
from sklearn.metrics import r2_score
import math


def _setup_chinese_font():
    """选用本机已安装的中文字体，避免 macOS 无 SimHei 时的 Glyph 警告。"""
    candidates = [
        'PingFang SC',
        'Hiragino Sans GB',
        'Songti SC',
        'Heiti SC',
        'STHeiti',
        'Arial Unicode MS',
        'SimHei',
        'Microsoft YaHei',
    ]
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in candidates:
        if name in available:
            plt.rcParams['font.sans-serif'] = [name]
            plt.rcParams['axes.unicode_minus'] = False
            return name
    plt.rcParams['axes.unicode_minus'] = False
    return None

# =====================
# 模拟一段25日价格走势
# =====================
np.random.seed(42)
days = 25
x = np.arange(days)
print("x:", x)
# 制造一个“上涨但有波动”的走势
y_true = 0.08 * x + np.random.normal(0, 0.1, days)
print("y_true:", y_true)
prices = np.exp(y_true)  # 对数价格还原成普通价格
print("prices:", prices)
# =====================
# 加权线性回归（越近权重越大）
# =====================
weights = np.linspace(1, 2, days)  # 近期权重更大
print("weights:", weights)
slope, intercept = np.polyfit(x, y_true, 1, w=weights)
y_reg = slope * x + intercept
print("y_reg:", y_reg)
# =====================
# 计算指标
# =====================
r2 = r2_score(y_true, y_reg)
annualized_return = math.pow(math.exp(slope), 250) - 1
score = annualized_return * r2

# =====================
# 画图
# =====================
_setup_chinese_font()
plt.figure(figsize=(12, 6))

plt.subplot(1, 1, 1)
plt.plot(x, y_true, 'o-', label='25日对数收盘价', color='#1f77b4', markersize=4)
plt.plot(x, y_reg, 'r--', label='加权线性回归线', linewidth=2)
plt.title(f'MOM 动量指标（稳定摸狗策略）\n斜率={slope:.3f}  R²={r2:.3f}  年化收益={annualized_return:.1%}  得分={score:.3f}', fontsize=14)
plt.xlabel('交易日')
plt.ylabel('对数价格')
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.show()

# =====================
# 输出结果
# =====================
print('=== 稳定摸狗策略 MOM 指标计算结果 ===')
print(f'回归斜率    : {slope:.4f}')
print(f'R² 拟合度   : {r2:.4f}')
print(f'年化收益率  : {annualized_return:.2%}')
print(f'最终得分    : {score:.4f}')