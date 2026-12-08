'''
MCP server for the ECL. Read-only unless started with --allow-write.

Data policy: e-log content returned by this server is sent to whichever
LLM the MCP client uses. Only connect it to clients whose model traffic is
allowed to receive e-log data (for Fermilab, through the Fermilab LiteLLM
gateway).

Configuration, from the environment:
    ECL_USER, ECL_PASSWORD  credentials (required)
    ECL_URL                 logbook URL (default: SBND)
    ECL_MCP_ALLOW_WRITE=1   same as --allow-write
    ECL_MCP_ALLOWED_HOSTS   same as --allowed-hosts (HTTP only)

Run with:
    ecl-mcp [--allow-write]                    stdio, for a local client
    ecl-mcp --http [--host H] [--port P]       streamable HTTP at /mcp, e.g. in a pod

The HTTP mode has no authentication: only run it where the network limits
who can reach it (e.g. a Kubernetes Service with a NetworkPolicy).
'''
import argparse
import os
from functools import lru_cache
from typing import Dict, List, Optional

from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from .__about__ import __version__
from .ecl import ECL, ECLError
from .ecl_entry import ECLEntry
from .models import Entry, html_to_text

DEFAULT_URL = 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'
MAX_LIMIT = 100

DATE_HELP = ('Dates: "<n>days", "<n>hours", "<n>minutes" (relative to now), '
             'or "YYYY-MM-DD HH:MM:SS".')

# Added at the end of every entry posted through this server
POST_NOTE = '[Posted via ecl-mcp by an AI assistant]'

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False,
                        idempotent_hint=False, open_world_hint=True)


class EntrySummary(BaseModel):
    '''An entry as returned by a search'''
    id: Optional[int]
    url: Optional[str] = Field(None, description='Link to the entry in the browser; cite it')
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


class PostResult(BaseModel):
    '''The outcome of post_entry'''
    posted: bool = Field(description='False for a dry run')
    entry_xml: str = Field(description='The entry as sent, or as it would be sent')
    response: str = Field('', description='The ECL server response, if posted')


class EntryDetail(BaseModel):
    '''A full entry'''
    id: Optional[int]
    url: Optional[str] = Field(None, description='Link to the entry in the browser; cite it')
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


def _url(client, entry):
    return client.entry_url(entry.id) if entry.id is not None else None


def _summary(client, entry: Entry, max_text_chars: int) -> EntrySummary:
    text = entry.text
    truncated = 0 < max_text_chars < len(text)
    if truncated:
        text = text[:max_text_chars]
    return EntrySummary(id=entry.id, url=_url(client, entry),
                        timestamp=entry.timestamp, time_iso=_iso(entry),
                        author=entry.author, category=entry.category, form=entry.form,
                        text=text, truncated=truncated,
                        n_files=entry.n_files, n_images=entry.n_images)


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
    client = get_client()
    try:
        entries = client.search_entries(
            after=after, before=before, category=category, username=author, tag=tag,
            form_name=form, words=words, substring=substring, limit=limit)
    except ECLError as e:
        raise ToolError(str(e)) from e
    return [_summary(client, e, max_text_chars) for e in entries]


def get_entry(entry_id: int) -> EntryDetail:
    '''
    Get one e-log entry by ID, with its full text, form fields, tags and the
    list of attachments (names, captions and links, not the files).
    '''
    client = get_client()
    try:
        entry = client.fetch_entry(entry_id)
    except ECLError as e:
        raise ToolError(str(e)) from e
    fields = {name: html_to_text(value) for name, value in entry.fields.items()
              if name != 'text' and value.strip()}
    return EntryDetail(
        id=entry.id, url=_url(client, entry), timestamp=entry.timestamp, time_iso=_iso(entry),
        author=entry.author, category=entry.category, form=entry.form,
        text=entry.text, fields=fields, tags=entry.tags,
        attachments=[AttachmentInfo(type=a.type, filename=a.filename,
                                    caption=a.caption, url=a.url)
                     for a in entry.attachments])


def post_entry(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        category: str,
        text: str,
        tags: Optional[List[str]] = None,
        related_entry: Optional[int] = None,
        preformatted: bool = True,
        dry_run: bool = True) -> PostResult:
    '''
    Post a new entry to the e-log. Entries cannot be edited or deleted
    afterwards, so first call with dry_run=true, show the result to the user,
    and post with dry_run=false only after the user has approved it.

    Args:
        category: exact category name, e.g. "Shift"
        text: the entry text
        tags: tags to add to the entry
        related_entry: ID of an entry this one follows up on
        preformatted: true to show the text as-is, false if it is HTML
        dry_run: if true (default), build the entry but do not post it
    '''
    if not category.strip() or not text.strip():
        raise ToolError('category and text must not be empty.')
    note = POST_NOTE if preformatted else f'<p><i>{POST_NOTE}</i></p>'
    entry = ECLEntry(category=category, tags=tuple(tags or ()),
                     text=f'{text.rstrip()}\n\n{note}', preformatted=preformatted,
                     related_entry=related_entry)
    if dry_run:
        return PostResult(posted=False, entry_xml=entry.show(pretty=True))
    client = get_client()
    try:
        response = client.post(entry, do_post=True)
    except ECLError as e:
        raise ToolError(str(e)) from e
    return PostResult(posted=True, entry_xml=entry.show(pretty=True),
                      response=(response or '')[:2000])


def build_server(allow_write=False):
    '''
    Creates the MCP server. post_entry is only added if allow_write is True;
    otherwise clients do not see it at all.
    '''
    access = 'Read and write' if allow_write else 'Read-only'
    server = MCPServer(
        'ecl',
        version=__version__,
        instructions=(
            f'{access} access to a Fermilab Electronic Collaboration Logbook (ECL), '
            'the e-log used by detector operators and shifters. Use search_entries to '
            'find entries by time, category, author, tag, form or text, then get_entry '
            'for the full entry with its form fields and attachments. When you use an '
            'entry, cite it with its url so the user can check it. ' + DATE_HELP
        ),
    )
    server.add_tool(search_entries, title='Search the e-log', annotations=READ_ONLY)
    server.add_tool(get_entry, title='Get an e-log entry', annotations=READ_ONLY)
    if allow_write:
        server.add_tool(post_entry, title='Post an e-log entry', annotations=WRITE)

    @server.custom_route('/health', methods=['GET'], include_in_schema=False)
    async def health(_request: Request) -> JSONResponse:  # pylint: disable=unused-variable
        '''Liveness check for HTTP mode; does not contact the ECL'''
        return JSONResponse({'status': 'ok'})

    return server


# Read-only server, e.g. for `mcp dev` and tests
mcp = build_server()


def main(argv=None):
    '''Entry point of the ecl-mcp command'''
    parser = argparse.ArgumentParser(description='MCP server for the Fermilab ECL e-log.')
    parser.add_argument('--allow-write', action='store_true',
                        help='add the post_entry tool (also enabled by ECL_MCP_ALLOW_WRITE=1)')
    parser.add_argument('--http', action='store_true',
                        help='serve streamable HTTP at /mcp instead of stdio (no authentication)')
    parser.add_argument('--host', default='127.0.0.1', help='HTTP bind address')
    parser.add_argument('--port', type=int, default=8000, help='HTTP port')
    parser.add_argument('--allowed-hosts', default=os.environ.get('ECL_MCP_ALLOWED_HOSTS', ''),
                        help='comma-separated Host headers to accept in HTTP mode, '
                             'e.g. "ecl-mcp:*,localhost:*" (default: localhost only)')
    args = parser.parse_args(argv)
    allow_write = args.allow_write or os.environ.get('ECL_MCP_ALLOW_WRITE') == '1'
    server = build_server(allow_write=allow_write)

    if not args.http:
        server.run()
        return

    hosts = [h.strip() for h in args.allowed_hosts.split(',') if h.strip()]
    hosts = hosts or ['localhost:*', '127.0.0.1:*']
    security = TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                         allowed_hosts=hosts, allowed_origins=[])
    # Stateless JSON: each request stands alone, so pods can restart freely
    server.run(transport='streamable-http', host=args.host, port=args.port,
               stateless_http=True, json_response=True, transport_security=security)

if __name__ == '__main__':
    main()
