# hardcoded_secret: known key format (this is AWS's own fake example key)
AWS_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"

# hardcoded_secret: secret looking name set to a string
DB_PASSWORD = "hunter2hunter2"

# should NOT be flagged
TOKEN_TYPE = "bearer"
DB_URL = "mysql://localhost/test"


def get_config():
    return {"debug": True}
