"""接住全部的錯誤（except、except Exception、except BaseException）之後不可以只有 pass。引數：要檢查的根目錄。"""
import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
for path in sorted(root.rglob('*.py')):
    try:
        tree = ast.parse(path.read_text('utf-8'))
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
            continue
        caught = ast.unparse(node.type) if node.type else '全部的錯誤'
        if caught in ('全部的錯誤', 'Exception', 'BaseException'):
            print('%s:%d: 接住 %s 之後只有 pass' % (path.relative_to(root).as_posix(), node.lineno, caught))
