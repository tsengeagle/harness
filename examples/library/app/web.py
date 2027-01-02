"""同一個程式的 API（Flask）。路徑與回應的形狀對到 specs/loan/http.yaml 與 specs/http-common.yaml。"""
from flask import Flask, jsonify, request

from .loans import Library, Rejected

STATUS = {"ROLE_DENIED": 403, "NOT_BORROWER": 403, "LOAN_NOT_FOUND": 404, "BOOK_ALREADY_BORROWED": 409}


def create_app(library=None):
    app = Flask(__name__)
    library = library or Library()

    def who():
        user = request.headers.get("X-User")
        roles = [role for role in (request.headers.get("X-Roles") or "").split(",") if role]
        return user, roles

    def answer(action, status=200):
        user, roles = who()
        if not user:
            return jsonify(data=None, error={"code": "UNAUTHORIZED", "message": "沒有登入"}), 401
        try:
            return jsonify(data=action(user, roles), error=None), status
        except Rejected as error:
            return jsonify(data=None, error={"code": error.code, "message": error.code}), STATUS[error.code]

    @app.route("/api/loans", methods=["POST"])
    def borrow():
        book_id = (request.get_json(silent=True) or {}).get("bookId")
        return answer(lambda user, roles: library.borrow(user, roles, book_id), 201)

    @app.route("/api/loans/<loan_id>/return", methods=["POST"])
    def give_back(loan_id):
        return answer(lambda user, roles: library.give_back(user, roles, loan_id))

    @app.route("/api/loans/<loan_id>", methods=["GET"])
    def get(loan_id):
        return answer(lambda user, roles: library.get(user, roles, loan_id))

    return app
