from flask import current_app, jsonify


def listing(rows):
    return jsonify(status='OK', data=rows)
