"""通用安全工具函数。"""


def constant_time_compare(a: str, b: str) -> bool:
    """常量时间字符串比较，防止时序攻击。"""
    if len(a) != len(b):
        return False
    result = 0
    for x, y in zip(a, b):
        result |= ord(x) ^ ord(y)
    return result == 0
