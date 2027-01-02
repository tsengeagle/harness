"""requests、session、Gitlab、JIRA、subprocess.run 的呼叫要寫 timeout。引數：要檢查的根目錄。"""
import ast
import pathlib
import sys

METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'request')
root = pathlib.Path(sys.argv[1])
for path in sorted(root.rglob('*.py')):
    try:
        tree = ast.parse(path.read_text('utf-8'))
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        outside = name in ('Gitlab', 'JIRA', 'subprocess.run') or (
            name.split('.')[-1] in METHODS and name.split('.')[0] in ('requests', 'session'))
        if outside and 'timeout' not in {keyword.arg for keyword in node.keywords}:
            print('%s:%d: %s 沒有 timeout' % (path.relative_to(root).as_posix(), node.lineno, name))
