"""最小的接法：直接呼叫程式，不經過 API。

    python ../../harness-core/spec_runner.py --specs specs --adapters acceptance/direct.py
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "harness-core"))

import spec_runner  # noqa: E402
from app.loans import Library, Rejected  # noqa: E402


class LoanAdapter(spec_runner.Adapter):
    def __init__(self, spec):
        super().__init__(spec)
        self.library = Library()                      # 每個範例一個全新的

    def call(self, usecase, values, actor_name, actor, spec):
        action = {"BorrowBook": lambda user, roles: self.library.borrow(user, roles, values["bookId"]),
                  "ReturnBook": lambda user, roles: self.library.give_back(user, roles, values["loanId"]),
                  "GetLoan": lambda user, roles: self.library.get(user, roles, values["loanId"])}.get(usecase)
        if action is None:
            raise spec_runner.NotExecutable("use case %s 沒有接上" % usecase)
        try:
            return spec_runner.success(action(actor["user"], actor["roles"]))
        except Rejected as error:
            return spec_runner.rejected(error.code)

    def snapshot(self):                               # 被拒絕的操作不可以改到資料
        return copy.deepcopy(self.library.loans)


ADAPTERS = {"loan": LoanAdapter}
