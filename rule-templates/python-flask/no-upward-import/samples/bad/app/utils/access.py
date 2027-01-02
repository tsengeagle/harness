def check():
    from app.routes.gitlab_oauth import verify_jwt
    return verify_jwt
