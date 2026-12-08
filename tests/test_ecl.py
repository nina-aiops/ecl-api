'''
Offline tests for ECL; all network calls are replaced by fakes.
'''
import hashlib
from urllib.parse import urlsplit

import pytest
import requests

from ecl_api import ECL, ECLEntry, ECLError
from ecl_api import ecl as ecl_module

URL = 'https://ecl.example/ECL/test/E'


class FakeResponse:  # pylint: disable=too-few-public-methods
    '''Minimal stand-in for requests.Response'''

    def __init__(self, text='<entries/>', status=200, url=URL):
        self.text = text
        self.status_code = status
        self.url = url

    def raise_for_status(self):
        '''Raises like requests does for 4xx/5xx'''
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f'{self.status_code} Error')


@pytest.fixture(name='calls')
def fixture_calls(monkeypatch):
    '''Records requests; the server check always succeeds'''
    calls = []

    def fake_get(url, headers=None, **kwargs):
        calls.append(('GET', url, headers, kwargs))
        return FakeResponse()

    def fake_post(url, headers=None, data=None, **kwargs):
        calls.append(('POST', url, headers, data, kwargs))
        return FakeResponse(text='ok')

    monkeypatch.setattr(ecl_module.requests, 'get', fake_get)
    monkeypatch.setattr(ecl_module.requests, 'post', fake_post)
    return calls


def make_ecl(calls):
    '''Creates an ECL and forgets the server-check request'''
    ecl = ECL(url=URL + '/', user='me', password='secret')
    calls.clear()
    return ecl


def query(url):
    '''Returns the query string of a URL'''
    return urlsplit(url).query


def expected_signature(arguments, data=''):
    '''The signature as the server computes it'''
    return hashlib.md5(f'{arguments}:secret:{data}'.encode()).hexdigest()


def test_search_encodes_and_signs_exact_query(calls):
    '''Special characters are encoded and the signature covers the sent string'''
    ecl = make_ecl(calls)
    ecl.search(category='Purity Monitors', words='run start', substring='a&b #c=d', limit=5)

    _, url, headers, _ = calls[0]
    assert url.startswith(URL + '/xml_search?')
    q = query(url)
    assert 'c=Purity+Monitors' in q
    assert 'si=run+start' in q
    assert 'st=a%26b+%23c%3Dd' in q
    assert 'l=5' in q
    assert headers['X-User'] == 'me'
    assert headers['X-Signature'] == expected_signature(q)


def test_search_keeps_old_style_values(calls):
    '''Values written for older versions are sent unchanged'''
    ecl = make_ecl(calls)
    ecl.search(category='Purity+Monitors', after='2012-04-01+12:00:00')
    q = query(calls[0][1])
    assert 'c=Purity+Monitors' in q
    assert 'a=2012-04-01+12:00:00' in q


def test_search_defaults_to_all_categories(calls):
    '''No category filter unless one is given'''
    ecl = make_ecl(calls)
    ecl.search()
    q = query(calls[0][1])
    assert 'c=' not in q
    assert q.startswith('l=100&salt=')


def test_search_without_limit(calls):
    '''limit=None sends no limit'''
    ecl = make_ecl(calls)
    ecl.search(limit=None)
    assert query(calls[0][1]).startswith('salt=')


def test_get_entry(calls):
    '''Entry ID is sent and signed'''
    ecl = make_ecl(calls)
    ecl.get_entry(7252)
    _, url, headers, _ = calls[0]
    assert url.startswith(URL + '/xml_get?e=7252&salt=')
    assert headers['X-Signature'] == expected_signature(query(url))


def test_http_error_raises(calls, monkeypatch):
    '''Server errors are no longer returned as if they were results'''
    ecl = make_ecl(calls)
    monkeypatch.setattr(ecl_module.requests, 'get',
                        lambda *a, **k: FakeResponse(text='denied', status=401))
    with pytest.raises(ECLError):
        ecl.search()


def test_post_dry_run_sends_nothing(calls):
    '''do_post=False is a dry run'''
    ecl = make_ecl(calls)
    assert ecl.post(ECLEntry(category='Shift', text='x')) is None
    assert not calls


def test_post_signs_body(calls):
    '''The signature includes the XML body; the author is set'''
    ecl = make_ecl(calls)
    entry = ECLEntry(category='Shift', text='héllo')
    assert ecl.post(entry, do_post=True) == 'ok'
    _, url, headers, data, _ = calls[0]
    assert url.startswith(URL + '/xml_post?salt=')
    xml = data.decode('utf-8')
    assert 'author="me"' in xml
    assert headers['content-type'] == 'text/xml'
    assert headers['X-Signature'] == expected_signature(query(url), xml)


def test_fallback_to_active_server(monkeypatch):
    '''If the URL does not respond, the redirect is followed for the same logbook'''
    requested = []

    def fake_get(url, **_kwargs):
        requested.append(url)
        if url.startswith('https://down.example'):
            raise requests.exceptions.ConnectionError('down')
        return FakeResponse(url='https://dbweb5.fnal.gov:8443/ECL/dune/E/index')

    monkeypatch.setattr(ecl_module.requests, 'get', fake_get)
    ecl = ECL(url='https://down.example/ECL/dune/E', user='me', password='secret')
    assert requested[1] == 'https://dbweb0.fnal.gov/ECL/dune/E/index'
    assert ecl.url == 'https://dbweb5.fnal.gov:8443/ECL/dune/E'


def test_no_server_raises(monkeypatch):
    '''A clear error instead of a URL set to None'''
    def fake_get(url, **_kwargs):
        raise requests.exceptions.ConnectionError(f'{url} down')

    monkeypatch.setattr(ecl_module.requests, 'get', fake_get)
    with pytest.raises(ECLError):
        ECL(url='https://down.example/ECL/sbnd/E', user='me', password='secret')


def test_entry_url_goes_through_redirect_host(calls):
    '''Links use dbweb0 and the logbook path, not the current server'''
    ecl = make_ecl(calls)
    assert ecl.entry_url(44916) == 'https://dbweb0.fnal.gov/ECL/test/E/show?e=44916'
