from flask import current_app


def list_artifacts(folder):
    return [folder, current_app.name]
