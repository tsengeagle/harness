"""(click) 只能寫在按鈕、連結、輸入欄位上。引數：要檢查的根目錄。

不檢查：名稱有「-」的元素（專案自己的元件，(click) 可能是它自己的輸出）、ng-container、ng-template。
專案有別的可以按的元素時，加進 ALLOWED。
"""
import pathlib
import re
import sys

ALLOWED = {'button', 'a', 'input', 'select', 'option', 'textarea', 'label', 'summary'}
TAG = re.compile(r'''<([A-Za-z][\w-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)>''')

root = pathlib.Path(sys.argv[1])
for path in sorted(root.rglob('*.html')):
    text = path.read_text('utf-8')
    for found in TAG.finditer(text):
        name = found.group(1).lower()
        if '(click)' not in found.group(2) or name in ALLOWED or '-' in name:
            continue
        line = text.count('\n', 0, found.start()) + 1
        print('%s:%d: (click) 寫在 <%s> 上' % (path.relative_to(root).as_posix(), line, name))
