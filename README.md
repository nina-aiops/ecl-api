# ecl-api

[![PyPI - Version](https://img.shields.io/pypi/v/ecl-api.svg)](https://pypi.org/project/ecl-api)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/ecl-api.svg)](https://pypi.org/project/ecl-api)
![pylint](https://github.com/marcodeltutto/ecl-api/actions/workflows/pylint.yml/badge.svg)

-----

The Electronic Collaboration Logbook ([ECL](https://cdcvs.fnal.gov/redmine/projects/crl)) is an e-logbook used at FNAL. This package allows retrieving and posting entries via Python using the ECL [XML/REST API](https://cdcvs.fnal.gov/redmine/projects/crl/wiki/ECL_XML_API).

## Table of Contents

- [Installation](#installation)
- [Usage](#usage)
- [License](#license)

## Installation

```console
pip install ecl-api
```

## Usage

Start a connection with the ECL:

```python
import os
from ecl_api import ECL, ECLEntry

url = "your_ecl_link" # e.g. 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'

# Keep the password out of your code, e.g. in an environment variable
ecl = ECL(url=url, user=os.environ['ECL_USER'], password=os.environ['ECL_PASSWORD'])
```

If `url` does not respond, the active server for the same logbook is found
through the `dbweb0.fnal.gov` redirect. Failed requests raise `ecl_api.ECLError`.

Post a generic entry:
```python
entry = ECLEntry(category='Purity Monitors', text='Example text', preformatted=True)

entry.add_image(name='Image Name', filename='/path/to/image.png')

ecl.post(entry, do_post=False)  # dry run: nothing is sent; use do_post=True to post
```

Post a form:
```python
entry = ECLEntry(category='Shift', formname='Shift run start checklist - v1')

form = {
    "Maximize the window": "Yes",
    "Date": "07/23/24",
    "Time": "19:39:58",
    "Run number": "00000",
    "DAQ Components": "testentry",
    "Configuration": "testentry" 
}

entry.set_form_elements(form)

print(entry.show(pretty=True))

ecl.post(entry, do_post=False)
```

Retrieve an entry
```python

ecl.get_entry(entry_id=7252)
```

Retrieve the last N entries in a certain category

```python
text = ecl.search(category='Shift', limit=3)
```

Other search options (combine as needed; values are URL-encoded for you):

```python
ecl.search(after='2days')                                   # last 2 days, all categories
ecl.search(after='2024-07-01 00:00:00', before='2024-07-02 00:00:00')
ecl.search(words='purity monitor', username='someone', tag='Important')
```

Get parsed entries instead of XML:

```python
for entry in ecl.search_entries(category='Shift', after='1days'):
    print(entry.id, entry.timestamp, entry.author, entry.text[:80])

entry = ecl.fetch_entry(7252)   # with form fields and attachment links
print(entry.fields, [a.filename for a in entry.attachments])
```

Or unpack the XML of `text` yourself:
```python
import xml.etree.ElementTree as ET

xml = ET.fromstring(text)
entries = xml.findall('./entry')
for entry in entries:
	print(entry.attrib, entry.tag)
	...
```


## MCP server

`ecl-api` includes an [MCP](https://modelcontextprotocol.io) server, so LLM
clients can search and read the e-log. It is read-only unless writing is
explicitly enabled. It needs Python 3.10 or newer:

```console
pip install "ecl-api[mcp]"
```

> **Data policy.** Whatever the server returns is sent to the LLM used by the
> MCP client. Only connect it to clients whose model traffic is allowed to
> receive e-log content (at Fermilab: through the Fermilab LiteLLM gateway).

Tools:

- `search_entries`: search by time range, category, author, tag, form, words or
  substring; returns entries with plain text (cut to `max_text_chars`).
- `get_entry`: one entry with its full text, form fields, tags and attachment
  links (not the files).
- `current_shift_from_checklist`: who is on shift, from the newest
  "Start of Shift Checklist" entry in the Shift category: shifter, shift type,
  Run Coordinators and the on-call table (name, institution, role, area and
  on-call period of each expert or control-room shifter). The ECL shift
  schedule ("Who's on shift now") is only in the web interface, which the XML
  API cannot reach, so this is a snapshot from when the checklist was posted
  and does not show later changes. Phone numbers are not returned. Form and
  field names are SBND's; see `ecl_api.shift.ChecklistLayout`.
- `post_entry` (only with `--allow-write`): post a text entry with a category,
  tags and an optional related entry. It is a dry run unless called with
  `dry_run=false`, and every posted entry ends with
  `[Posted via ecl-mcp by an AI assistant]`. Entries are posted as `ECL_USER`.
  Attachments and forms are not supported.

Writing is off by default: the `post_entry` tool does not exist unless the
server is started with `ecl-mcp --allow-write` (or `ECL_MCP_ALLOW_WRITE=1`).
Posted entries cannot be edited or deleted, so keep your client set to ask
before each tool call.

The server runs over stdio with the `ecl-mcp` command and reads its settings
from the environment: `ECL_USER`, `ECL_PASSWORD` and optionally `ECL_URL`
(default: SBND). A typical client configuration, with the credentials taken
from your environment rather than written in the file:

```json
{
  "mcpServers": {
    "ecl": {
      "command": "ecl-mcp",
      "env": {
        "ECL_USER": "${ECL_USER}",
        "ECL_PASSWORD": "${ECL_PASSWORD}"
      }
    }
  }
}
```

### HTTP mode (containers)

`ecl-mcp --http --host 0.0.0.0 --port 8000` serves streamable HTTP at `/mcp`
and a health check at `/health`, as the `Dockerfile` does. Requests are
accepted only for the Host headers in `--allowed-hosts` (or
`ECL_MCP_ALLOWED_HOSTS`; default: localhost). **HTTP mode has no
authentication:** only run it where the network limits who can reach it,
e.g. a Kubernetes Service with a NetworkPolicy and no public route.

## Development

```console
pip install -e ".[test,mcp]"
pytest                          # offline tests, no network needed
python examples/live_check.py   # live check; needs ECL_USER and ECL_PASSWORD set
```

The live check prints only pass/fail and entry counts, never entry content.

## License

`ecl-api` is distributed under the terms of the [MIT](https://spdx.org/licenses/MIT.html) license.
