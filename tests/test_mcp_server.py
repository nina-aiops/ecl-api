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
from tests.test_shift import FakeECL as ShiftFakeECL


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

    @staticmethod
    def entry_url(entry_id):
        '''Fake link'''
        return f'https://ecl.example/show?e={entry_id}'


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
    assert sorted(t.name for t in tools) == ['current_shift_from_checklist', 'get_entry',
                                             'search_entries']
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
    assert entries[0]['url'] == 'https://ecl.example/show?e=101'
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
    assert entry['url'] == 'https://ecl.example/show?e=101'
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


class FakeWriteECL(FakeECL):
    '''Records posted entries'''

    def __init__(self):
        super().__init__()
        self.posted = []

    def post(self, entry, do_post=False):
        '''Fake post'''
        self.posted.append((entry.show(), do_post))
        return '<ok/>'


@pytest.mark.anyio
async def test_current_shift_from_checklist(monkeypatch):
    '''The newest checklist is returned, without phone numbers'''
    fake = ShiftFakeECL()
    monkeypatch.setattr(mcp_server, 'get_client', lambda: fake)
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        result = await client.call_tool('current_shift_from_checklist', {'lookback': '1days'})
    assert not result.is_error
    shift = result.structured_content
    assert fake.search_kwargs['after'] == '1days'
    assert shift['entry_id'] == 302
    assert shift['url'] == 'https://ecl.example/show?e=302'
    assert shift['posted'] == '01/06/2026 07:50:00'
    assert shift['shifter'] == 'Ada Lovelace'
    assert shift['run_coordinators'] == ['Alan Turing', 'Grace Hopper']
    assert shift['on_call'][0] == {
        'name': 'Ada Lovelace', 'institution': 'LAB A', 'role': 'Expert 1',
        'area': 'Slow Controls', 'start': '2026-01-05 00:00:00',
        'end': '2026-01-11 23:59:00', 'complete': True}
    assert shift['on_call'][2]['complete'] is False
    assert '555' not in str(shift)


@pytest.mark.anyio
async def test_current_shift_none_found(monkeypatch):
    '''A clear error when no checklist was posted'''
    monkeypatch.setattr(mcp_server, 'get_client',
                        lambda: ShiftFakeECL(search_xml='<entry_list ids_only="no"/>'))
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool('current_shift_from_checklist', {})
    assert result.is_error
    assert 'No start-of-shift checklist' in result.content[0].text


@pytest.mark.anyio
async def test_write_tool_hidden_by_default():
    '''Without --allow-write, post_entry does not exist'''
    async with Client(mcp_server.build_server()) as client:
        names = [t.name for t in (await client.list_tools()).tools]
        result = await client.call_tool('post_entry', {'category': 'Shift', 'text': 'x'})
    assert 'post_entry' not in names
    assert result.is_error


@pytest.mark.anyio
async def test_post_dry_run_then_post(monkeypatch):
    '''Dry run by default; posting adds the AI note'''
    fake = FakeWriteECL()
    monkeypatch.setattr(mcp_server, 'get_client', lambda: fake)
    server = mcp_server.build_server(allow_write=True)
    args = {'category': 'Shift', 'text': 'Beam is back', 'tags': ['Beam']}
    async with Client(server, raise_exceptions=True) as client:
        tool = {t.name: t for t in (await client.list_tools()).tools}['post_entry']
        dry = (await client.call_tool('post_entry', args)).structured_content
        assert not fake.posted
        real = (await client.call_tool('post_entry', {**args, 'dry_run': False})).structured_content
    assert tool.annotations.read_only_hint is False
    assert dry['posted'] is False and 'Beam is back' in dry['entry_xml']
    assert real['posted'] is True and real['response'] == '<ok/>'
    xml, do_post = fake.posted[0]
    assert do_post is True
    assert mcp_server.POST_NOTE in xml and 'name="Beam"' in xml


def test_main_flag(monkeypatch):
    '''--allow-write or ECL_MCP_ALLOW_WRITE=1 enable writing'''
    seen = []

    def fake_build(allow_write=False):
        seen.append(allow_write)
        return type('S', (), {'run': lambda self, **kwargs: None})()

    monkeypatch.setattr(mcp_server, 'build_server', fake_build)
    monkeypatch.delenv('ECL_MCP_ALLOW_WRITE', raising=False)
    mcp_server.main([])
    mcp_server.main(['--allow-write'])
    monkeypatch.setenv('ECL_MCP_ALLOW_WRITE', '1')
    mcp_server.main([])
    assert seen == [False, True, True]


def test_main_http_options(monkeypatch):
    '''--http serves stateless streamable HTTP with the allowed hosts'''
    runs = []

    class FakeServer:  # pylint: disable=too-few-public-methods
        '''Records run() arguments'''
        def run(self, **kwargs):
            '''Fake run'''
            runs.append(kwargs)

    monkeypatch.setattr(mcp_server, 'build_server', lambda allow_write=False: FakeServer())
    monkeypatch.delenv('ECL_MCP_ALLOWED_HOSTS', raising=False)
    mcp_server.main(['--http', '--host', '0.0.0.0', '--port', '9000',
                     '--allowed-hosts', 'ecl-mcp:*, localhost:*'])
    mcp_server.main([])
    http, stdio = runs[0], runs[1]
    assert http['transport'] == 'streamable-http'
    assert (http['host'], http['port'], http['stateless_http']) == ('0.0.0.0', 9000, True)
    assert http['transport_security'].allowed_hosts == ['ecl-mcp:*', 'localhost:*']
    assert stdio == {}
