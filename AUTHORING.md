# Writing an agent package

A package is a folder with `package.json`, `connectors/` and `agents/`:

```json
{
  "id": "reading-list", "name": "Reading list", "version": "0.1.0", "min_core": "0.2.0",
  "description": "Your books and notes.", "requires": [],
  "connectors": [{"id": "books-csv", "name": "Books (CSV)", "kind": "folder",
                  "entry": "connectors/books.py", "provides": ["books"],
                  "description": "title, author, finished_on, rating",
                  "folder": {"pattern": "*.csv", "help": "Where you keep books.csv"}}],
  "agents": [{"id": "books", "name": "Reading list", "entry": "agents/books.py",
              "needs": ["books"], "description": "How much you read, and what."}],
  "permissions": {"large_model": "Masked summaries, only if you turn sending on in Setup"},
  "sample": {"folders": {"books-csv": "sample/books"}}
}
```

```python
# connectors/books.py: a folder connector. It turns one file into records, nothing else.
def detect(path):                 # is this file mine?
    return path.suffix == ".csv"

def parse(path, options=None):    # -> {record type: [records]}
    return {"books": [...]}
```

An MCP connector instead declares `"kind": "mcp"` and `mcp: {url, hosts, allow}`, and implements
`async def fetch(call, report)`, where `call(tool, args)` is checked against `allow`.

```python
# agents/books.py: an agent. It gets only the record types it declared in "needs".
from tgagent.agent_api import BaseAgent
from tgagent.masking import Vault

class Agent(BaseAgent):
    data_description = "reading list"
    intents = {"stats": "how many books, when, average ratings"}

    def facts(self, intent, question, data):          # plain code does the maths
        return {"books_finished": len(data["books"])}

    def build_vault(self, data):                      # identifiers to mask
        return Vault()

    def masked_context(self, data, vault, question):  # the minimum a large model needs
        return f"Books read: {len(data['books'])}"
```

Optional hooks:
- `prepare(data, report)` runs after a source is read. The finance package uses it to sort
  transactions with the small model once, not on every question.
- `view(data)` shapes the records before `facts`.
- `selftest(sample)` adds your own checks to the self-test.
- `correctable = {"books": {"rating": "number", "shelf": ["read", "reading"]}}` lists the fields a
  person may correct, and `snapshot(rows, totals)` lays out what they check and confirm.

The core handles the rest:
- consent, records, corrections, confirmation, provenance and the activity log;
- routing, refusing requests to act, explaining facts with every number checked, and checking
  the large model's numbers;
- masking, the leak check and the injection guard;
- the encrypted store and the large-model call.

Put the folder under `packages/` and run `python build.py`: it checks the manifest with the core's own
validator, zips the package and records its SHA-256 in `catalogue.json`. To try it, add the zip in the
tool (Agents → Add an agent) or run `tgagent add path\to\folder`; a folder works too while you develop.

