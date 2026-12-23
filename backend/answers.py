"""填空与重练共用的保守判分。只解析有限格式的数，不执行用户表达式。"""
from fractions import Fraction
import re


_WIDTH = {i: i - 0xFEE0 for i in range(0xFF01, 0xFF5F)}
_WIDTH.update(str.maketrans({'−': '-', '×': '*', '÷': '/', 'π': r'\pi'}))
_NUMBER = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?')


def normalize(value):
    text = ('' if value is None else str(value)).translate(_WIDTH).strip()
    for left, right in [('$$', '$$'), ('$', '$'), (r'\(', r'\)'), (r'\[', r'\]')]:
        if text.startswith(left) and text.endswith(right):
            text = text[len(left):-len(right)].strip()
            break
    # 保留变量大小写、分组括号、小数点及数字之间的空格。
    text = re.sub(r'\\[dt]frac\b', r'\\frac', text)
    text = re.sub(r'\s*([+*/=^(),{}-])\s*', r'\1', text)
    return ' '.join(text.split())


def _number(text):
    if len(text) > 128:
        return None
    frac = re.fullmatch(r'([+-]?)\\frac\{([+-]?\d+)\}\{([+-]?\d+)\}', text)
    if frac:
        sign, n, d = frac.groups()
        return Fraction((-1 if sign == '-' else 1) * int(n), int(d)) if int(d) else None
    n, sep, d = text.partition('/')
    if _NUMBER.fullmatch(n):
        if not sep:
            return Fraction(n)
        if _NUMBER.fullmatch(d) and Fraction(d):
            return Fraction(n) / Fraction(d)
    return None


def compare(user, expected):
    """返回明确的对错；缺少标准答案或未能确定表达式等价性时返回 None。"""
    a, b = normalize(user), normalize(expected)
    if not b:
        return None
    if not a:
        return False
    if a == b:
        return True
    x, y = _number(a), _number(b)
    if x is not None and y is not None:
        return x == y
    if re.search(r'[\\^*/=(){}+√∫]', a + b) or len(b) > 16:
        return None
    return False
