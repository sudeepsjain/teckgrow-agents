# Writing an agent package

A package is a folder with `package.json`, `connectors/` and `agents/`. Connectors bring data in;
agents answer questions from it. They never know about each other: they meet in **data types**,
such as `finance.holding/1`. So your agent can use holdings that someone else's connector brings
in (a broker's MCP server, a mutual fund statement), and your connector feeds agents you never wrote.

## The signature: `package.json`

The manifest is the agent's signature. TeckGrow Private AI draws every screen from it (the agent's
card, the Data tab that lists each kind of data it needs, its Settings tab, "What it may do"), and
enforces what it declares.

```json
{
  "id": "reading-list", "name": "Reading list", "version": "1.0.0", "min_core": "0.4.0",
  "description": "Your books and notes.", "author": "You", "requires": [],
  "permissions": {"large_model": "Masked summaries, only if you turn sending on in Setup"},

  "types": {
    "books": {"id": "media.book/1", "label": "Books", "description": "Books you've read.",
              "schema": {"type": "object", "required": ["title", "finished_on"],
                         "properties": {"title": {"type": "string"}, "finished_on": {"type": "string", "format": "date"},
                                        "rating": {"type": "number"}}}}
  },

  "connectors": [{"id": "books-csv", "name": "Books (CSV)", "kind": "folder",
                  "entry": "connectors/books.py", "provides": ["media.book/1"],
                  "description": "A books.csv with title, author, finished_on and rating.",
                  "folder": {"pattern": "*.csv", "help": "Where you keep books.csv"}}],

  "agents": [{"id": "books", "name": "Reading list", "entry": "agents/books.py", "color": "#7a4fc2",
              "description": "How much you read, and what.",
              "needs": [
                {"type": "media.book/1", "required": true, "purpose": "The books to count"},
                {"type": "person.profile/1", "required": false, "purpose": "Your reading goal"}
              ],
              "settings": {
                "year_starts": {"type": "choice", "label": "Count years from", "options": ["January", "April"],
                                "default": "January", "help": "April matches the Indian financial year."}
              },
              "permissions": {"network": "none", "act": "never"}}],

  "sample": {"folders": {"books-csv": "sample/books"}}
}
```

**needs**: one entry per kind of data. `required: true` means the agent shows *Needs data* and isn't
offered in the chat until a source provides it; `false` means its answers work without it. If no
need is required, any one of them is enough (a profile on its own doesn't count). `purpose` (120 characters at most) is shown to the
person next to each kind of data: say plainly why you want it.

**settings**: fields of type `choice` (with `options`), `number` (with optional `min` and `max`),
`text` or `toggle`, each with a `label`, a `default` and optional `help`. The person changes them on
the agent's Settings tab; your code reads `self.settings["year_starts"]`.

**permissions**: `network` is `"none"` or the host names the agent's own code may reach. `act` is
always `"never"`: agents answer questions, they don't buy, sell, pay or move money. The package's
`large_model` line says what may be sent to a large model, and only with the person's approval.

**types**: use the core's types where they fit (below). Add your own only for data the core doesn't
cover; you can't change a core type. Records that don't fit their type are kept out when a source is
read, and the person is told how many and why.

A 0.3 manifest (where `needs` is a plain list such as `["books"]`) still installs and runs.

## The core's data types

| Type | Key | What one record is |
|---|---|---|
| `finance.transaction/1` | transactions | A bank or card transaction: `date`, `amount` (negative is money out), `narration` |
| `finance.account/1` | accounts | A cash balance: `balance`, `account`, `institution`, `as_of` |
| `finance.holding/1` | holdings | An investment: `name`, `value`, and `units`, `price`, `cost`, `isin`, `asset_class`, `as_of`… |
| `finance.sip_purchase/1` | sip_purchases | One mutual fund instalment: `date`, `amount`, `units` |
| `finance.asset/1` | assets | An asset you value yourself: `name`, `value` |
| `finance.liability/1` | liabilities | A loan: `name`, `value` |
| `finance.policy/1` | policies | An insurance policy: `type`, `insurer`, `sum_assured`, `premium`, `next_due` |
| `person.profile/1` | profile | One record of name, dependants, goals and preferences |
| `research.note/1` | research_notes | A research note: `title`, `date`, `symbols`, `body`, `vendor` |
| `core.identifier/1` | identifiers | Account numbers and names a source found, used only for masking |

The full schemas are in the tool's `tgagent/datatypes/` folder. Records are stored under the short key,
which is also what your code sees in `data`.

## Connectors

```python
# connectors/books.py: a folder connector. It turns one file into records, nothing else.
def detect(path):                 # is this file mine?
    return path.suffix == ".csv"

def parse(path, options=None):    # -> {key: [records]}
    return {"books": [...]}
```

An MCP connector instead declares `"kind": "mcp"` and `mcp: {url, hosts, allow}`, and implements
`async def fetch(call, report)`, where `call(tool, args)` is checked against `allow`. No connector
may ask for a bank or broker password.

## Agents

```python
# agents/books.py: an agent. It gets only the kinds of data it declared, from the sources the person chose.
from tgagent.agent_api import BaseAgent
from tgagent.masking import Vault

class Agent(BaseAgent):
    data_description = "reading list"
    intents = {"stats": "how many books, when, average ratings"}
    examples = ["How many books did I finish this year?"]

    def facts(self, intent, question, data):          # plain code does the maths
        start = self.settings["year_starts"]
        return {"books_finished": len(data["books"]), "year_starts": start}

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
- consent, which sources feed which agent, records, corrections, confirmation, provenance and the activity log;
- checking every record against its type;
- routing, refusing requests to act, explaining facts with every number checked, and checking
  the large model's numbers;
- masking, the leak check and the injection guard;
- the encrypted store and the large-model call.

What it can't yet enforce: a package's Python code runs with the person's permissions, so
`network: "none"` is a declaration the person can read, not a sandbox. Running each agent in its own
process without network access is planned.

## Building and trying it

Put the folder under `packages/` and run `python build.py`: it checks the manifest with the core's own
validator, zips the package and records its SHA-256 in `catalogue.json`. To try it, add the zip in the
tool (Agents → Add an agent) or run `tgagent add path\to\folder`; a folder works too while you develop.
