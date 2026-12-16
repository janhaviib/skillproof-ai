"""Print the API's OpenAPI schema. The web app's types are generated from it:
    uv run python -m app.openapi > ../../packages/api-types/openapi.json
CI regenerates it and fails if the committed copy is out of date."""

import json

from app.main import app

if __name__ == "__main__":
    print(json.dumps(app.openapi(), indent=2, sort_keys=True))
