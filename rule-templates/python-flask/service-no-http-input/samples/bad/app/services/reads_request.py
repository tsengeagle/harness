def list_artifacts():
    from flask import request
    return request.args.get('folder')
