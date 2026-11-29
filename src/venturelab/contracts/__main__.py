"""Print the schema catalog for Grok's API and frontend generators."""

import json

from . import schema_catalog

if __name__ == "__main__":
    print(json.dumps(schema_catalog(), sort_keys=True, indent=2))
