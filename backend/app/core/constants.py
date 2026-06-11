"""工艺滞后常量。

混凝工艺存在固定的过程滞后关系：
    投药时刻 t
    矾花图像 t + 24 min
    出水浊度 t + 48 min
所有 target_time 计算必须使用这些常量，不要硬编码数字。
"""

FLOC_LAG_MINUTES = 24
EFFLUENT_LAG_MINUTES = 48
FLOC_TO_EFFLUENT_LAG_MINUTES = 24

# 图像采样间隔（分钟）：正常工况 5 分钟一张，异常工况加密到 1 分钟
DEFAULT_IMAGE_SAMPLING_MINUTES = 5
ABNORMAL_IMAGE_SAMPLING_MINUTES = 1

# 加药量推荐默认安全裕度（NTU）
DEFAULT_SAFETY_MARGIN = 0.05

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
