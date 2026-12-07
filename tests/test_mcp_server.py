'''
Tests for the MCP server, with a fake ECL client and an in-memory MCP client.
'''
import pytest

mcp_lib = pytest.importorskip('mcp')

# pylint: disable=wrong-import-position
from mcp import Client

from ecl_api import ECLError, parse_entry, parse_search
from ecl_api import mcp_server
from tests.test_models import GET_XML, SEARCH_XML


class FakeECL:
    '''Returns the synthetic responses and records the search arguments'''

    def __init__(self, fail=False):
        self.fail = fail
        self.kwargs = None

    def search_entries(self, **kwargs):
        '''Fake search'''
        if self.fail:
            raise ECLError('server down')
        self.kwargs = kwargs
        return parse_search(SEARCH_XML)

    def fetch_entry(self, entry_id):
        '''Fake get'''
        return parse_entry(GET_XML, entry_id=entry_id)


@pytest.fixture(name='anyio_backend')
def fixture_anyio_backend():
    '''Run async tests with asyncio'''
    return 'asyncio'


@pytest.fixture(name='fake')
def fixture_fake(monkeypatch):
    '''Replaces the ECL connection'''
    fake = FakeECL()
    monkeypatch.setattr(mcp_server, 'get_client', lambda: fake)
    return fake


@pytest.mark.anyio
async def test_tools_are_read_only():
    '''Only read-only tools are exposed'''
    async with Client(mcp_server.mcp) as client:
        tools = (await client.list_tools()).tools
    assert sorted(t.name for t in tools) == ['get_entry', 'search_entries']
    assert all(t.annotations.read_only_hint for t in tools)


@pytest.mark.anyio
async def test_search(fake):
    '''Filters are passed on and text is truncated on request'''
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        result = await client.call_tool('search_entries', {
            'after': '2days', 'author': 'alice', 'form': 'Run start', 'max_text_chars': 4})
    assert not result.is_error
    entries = result.structured_content['result']
    assert fake.kwargs['username'] == 'alice'
    assert fake.kwargs['form_name'] == 'Run start'
    assert fake.kwargs['after'] == '2days'
    assert entries[0]['id'] == 101
    assert entries[0]['text'] == 'Beam'
    assert entries[0]['truncated'] is True
    assert entries[0]['time_iso'] == '2024-07-23T19:39:58'
    assert entries[1]['truncated'] is False


@pytest.mark.anyio
async def test_get_entry(fake):  # pylint: disable=unused-argument
    '''Fields are plain text; attachments are listed without content'''
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        result = await client.call_tool('get_entry', {'entry_id': 101})
    entry = result.structured_content
    assert entry['id'] == 101
    assert entry['text'] == 'All good'
    assert entry['fields'] == {'Run number': '12345'}
    assert [a['filename'] for a in entry['attachments']] == ['plot.png', 'log.txt']


@pytest.mark.anyio
async def test_errors_are_reported_to_the_model(monkeypatch):
    '''ECL errors and bad limits come back as tool errors'''
    monkeypatch.setattr(mcp_server, 'get_client', lambda: FakeECL(fail=True))
    async with Client(mcp_server.mcp) as client:
        down = await client.call_tool('search_entries', {})
        bad = await client.call_tool('search_entries', {'limit': 1000})
    assert down.is_error and 'server down' in down.content[0].text
    assert bad.is_error and 'limit' in bad.content[0].text


def test_missing_credentials(monkeypatch):
    '''A clear message when credentials are not set'''
    monkeypatch.delenv('ECL_USER', raising=False)
    monkeypatch.delenv('ECL_PASSWORD', raising=False)
    mcp_server.get_client.cache_clear()
    with pytest.raises(mcp_server.ToolError, match='ECL_USER'):
        mcp_server.get_client()
