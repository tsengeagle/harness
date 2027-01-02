"""有 API 的接法：經過 Flask 的測試用戶端。端點、外殼、狀態碼與回應的形狀由執行器照 http.yaml 核對。

    python ../../harness-core/spec_runner.py --specs specs --adapters acceptance/with_api.py
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "harness-core"))

import spec_runner  # noqa: E402
from app.loans import Library  # noqa: E402
from app.web import create_app  # noqa: E402


class LoanHttpAdapter(spec_runner.HttpAdapter):
    def __init__(self, spec):
        super().__init__(spec)
        self.library = Library()
        self.client = create_app(self.library).test_client()

    def headers_for(self, usecase, actor_name, actor):
        if actor is None:                             # 沒有登入
            return {}
        return {"X-User": actor["user"], "X-Roles": ",".join(actor["roles"])}

    def send(self, method, url, headers, query=None, json_body=None, raw=None, form=None):
        response = self.client.open(url, method=method, headers=headers, query_string=query,
                                    json=json_body if method != "GET" else None)
        return spec_runner.http_response(response.status_code, dict(response.headers), response.get_data())

    def snapshot(self):
        return copy.deepcopy(self.library.loans)


ADAPTERS = {"loan": LoanHttpAdapter}
