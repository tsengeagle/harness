"""圖書館借書：範例專案的程式。規則的編號對到 specs/loan/usecases.yaml。"""


class Rejected(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Library:
    def __init__(self):
        self.loans = {}
        self._next = 1

    def borrow(self, user, roles, book_id):
        if "READER" not in roles:                       # LN-GRD-01
            raise Rejected("ROLE_DENIED")
        if any(loan["bookId"] == book_id and loan["status"] == "BORROWED" for loan in self.loans.values()):
            raise Rejected("BOOK_ALREADY_BORROWED")     # LN-BOR-01、LN-INV-01
        loan_id = "loan-%d" % self._next
        self._next += 1
        self.loans[loan_id] = {"bookId": book_id, "reader": user, "status": "BORROWED"}   # LN-BOR-S1
        return {"loanId": loan_id}

    def give_back(self, user, roles, loan_id):
        if "READER" not in roles:                       # LN-GRD-01
            raise Rejected("ROLE_DENIED")
        loan = self.loans.get(loan_id)
        if loan is None:                                # LN-GRD-02
            raise Rejected("LOAN_NOT_FOUND")
        if loan["reader"] != user:                      # LN-RET-01
            raise Rejected("NOT_BORROWER")
        loan["status"] = "RETURNED"                     # LN-TR-01
        return None

    def get(self, user, roles, loan_id):
        if not {"READER", "LIBRARIAN"} & set(roles):    # LN-GRD-01
            raise Rejected("ROLE_DENIED")
        loan = self.loans.get(loan_id)
        if loan is None:                                # LN-GRD-02
            raise Rejected("LOAN_NOT_FOUND")
        return dict(loan)
