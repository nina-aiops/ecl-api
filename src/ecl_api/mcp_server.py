'''
Read-only MCP server for the ECL.

Data policy: e-log content returned by this server is sent to whichever
LLM the MCP client uses. Only connect it to clients whose model traffic is
allowed to receive e-log data (for Fermilab, through the Fermilab LiteLLM
gateway).

Configuration, from the environment:
    ECL_USER, ECL_PASSWORD  credentials (required)
    ECL_URL                 logbook URL (default: SBND)

Run with:  ecl-mcp   (stdio transport)
'''
import os
from functools import lru_cache
from typing import Dict, List, Optional

from pydantic import BaseModel, Field
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .__about__ import __version__
from .ecl import ECL, ECLError
from .models import Entry, html_to_text

DEFAULT_URL = 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'
MAX_LIMIT = 100

DATE_HELP = ('Dates: "<n>days", "<n>hours", "<n>minutes" (relative to now), '
             'or "YYYY-MM-DD HH:MM:SS".')

mcp = MCPServer(
    'ecl',
    version=__version__,
    instructions=(
        'Read-only access to a Fermilab Electronic Collaboration Logbook (ECL), '
        'the e-log used by detector operators and shifters. Use search_entries to '
        'find entries by time, category, author, tag, form or text, then get_entry '
        'for the full entry with its form fields and attachments. ' + DATE_HELP
    ),
)

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=True, open_world_hint=True)


class EntrySummary(BaseModel):
    '''An entry as returned by a search'''
    id: Optional[int]
    timestamp: str = Field(description='As given by the ECL')
    time_iso: Optional[str] = Field(None, description='ISO 8601, if the timestamp was parsed')
    author: str
    category: str
    form: str
    text: str = Field(description='Plain text of the entry, possibly truncated')
    truncated: bool = Field(False, description='True if text was cut; use get_entry for all')
    n_files: Optional[int] = None
    n_images: Optional[int] = None


class AttachmentInfo(BaseModel):
    '''An attachment; the content itself is not returned'''
    type: str
    filename: str
    caption: str
    url: str


class EntryDetail(BaseModel):
    '''A full entry'''
    id: Optional[int]
    timestamp: str
    time_iso: Optional[str] = None
    author: str
    category: str
    form: str
    text: str
    fields: Dict[str, str] = Field(description='Form fields as plain text, besides the text')
    tags: List[str]
    attachments: List[AttachmentInfo]


@lru_cache(maxsize=1)
def get_client():
    '''Connects to the ECL on first use, with credentials from the environment'''
    user = os.environ.get('ECL_USER')
    password = os.environ.get('ECL_PASSWORD')
    if not user or not password:
        raise ToolError('ECL_USER and ECL_PASSWORD must be set in the server environment.')
    try:
        return ECL(url=os.environ.get('ECL_URL', DEFAULT_URL), user=user, password=password)
    except ECLError as e:
        raise ToolError(str(e)) from e


def _iso(entry):
    time = entry.time
    return time.isoformat() if time else None


def _summary(entry: Entry, max_text_chars: int) -> EntrySummary:
    text = entry.text
    truncated = 0 < max_text_chars < len(text)
    if truncated:
        text = text[:max_text_chars]
    return EntrySummary(id=entry.id, timestamp=entry.timestamp, time_iso=_iso(entry),
                        author=entry.author, category=entry.category, form=entry.form,
                        text=text, truncated=truncated,
                        n_files=entry.n_files, n_images=entry.n_images)


@mcp.tool(title='Search the e-log', annotations=READ_ONLY)
def search_entries(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        after: str = '',
        before: str = '',
        category: str = '',
        author: str = '',
        tag: str = '',
        form: str = '',
        words: str = '',
        substring: str = '',
        limit: int = 20,
        max_text_chars: int = 1000) -> List[EntrySummary]:
    '''
    Search e-log entries, newest first. All filters are optional and combined.

    Args:
        after: only entries after this time, e.g. "2days" or "2024-07-01 00:00:00"
        before: only entries before this time, same formats as after
        category: exact category name, e.g. "Shift"
        author: username of the author
        tag: only entries with this tag
        form: only entries made with this form
        words: indexed word search (fast)
        substring: exact substring search in the text (can be slow)
        limit: maximum number of entries, at most 100
        max_text_chars: cut each entry's text to this length (0 for no cut)
    '''
    if not 1 <= limit <= MAX_LIMIT:
        raise ToolError(f'limit must be between 1 and {MAX_LIMIT}.')
    try:
        entries = get_client().search_entries(
            after=after, before=before, category=category, username=author, tag=tag,
            form_name=form, words=words, substring=substring, limit=limit)
    except ECLError as e:
        raise ToolError(str(e)) from e
    return [_summary(e, max_text_chars) for e in entries]


@mcp.tool(title='Get an e-log entry', annotations=READ_ONLY)
def get_entry(entry_id: int) -> EntryDetail:
    '''
    Get one e-log entry by ID, with its full text, form fields, tags and the
    list of attachments (names, captions and links, not the files).
    '''
    try:
        entry = get_client().fetch_entry(entry_id)
    except ECLError as e:
        raise ToolError(str(e)) from e
    fields = {name: html_to_text(value) for name, value in entry.fields.items()
              if name != 'text' and value.strip()}
    return EntryDetail(
        id=entry.id, timestamp=entry.timestamp, time_iso=_iso(entry),
        author=entry.author, category=entry.category, form=entry.form,
        text=entry.text, fields=fields, tags=entry.tags,
        attachments=[AttachmentInfo(type=a.type, filename=a.filename,
                                    caption=a.caption, url=a.url)
                     for a in entry.attachments])


def main():
    '''Entry point of the ecl-mcp command; serves over stdio'''
    mcp.run()


if __name__ == '__main__':
    main()
