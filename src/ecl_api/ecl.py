'''
Contains code to talk to the ECL API
'''
import uuid
import hashlib
import logging
import xml.etree.ElementTree as ET
from urllib.parse import urlparse, urlencode

import requests

from .models import parse_entry, parse_search

logger = logging.getLogger(__name__)

# Host that redirects to the currently active ECL server
REDIRECT_HOST = 'https://dbweb0.fnal.gov'


class ECLError(Exception):
    '''
    Raised when the ECL cannot be reached or returns an error
    '''


class ECL:
    '''
    The main ECL class that handles the connection with the ECL
    '''

    #pylint: disable=too-many-arguments,too-many-positional-arguments

    def __init__(self, url, user, password, timeout=60, debug=False):
        '''
        Constructor

        If the given URL does not respond, the active server is looked up
        through the dbweb0 redirect, for the same logbook path.

        Args:
            url (str): the logbook URL, e.g. 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'
            user (str): the username
            password (str): the password
            timeout (int): request timeout in seconds
            debug (bool): if True, log requests at INFO level

        Raises:
            ECLError: if no responsive server can be found
        '''

        self._password = password
        self._user = user
        self._to = timeout
        self._debug = debug

        if self.check_server(url):
            self._url = url.rstrip('/')
        else:
            path = urlparse(url).path if url else ''
            self._url = self.get_active_server(path=path or '/ECL/sbnd/E')

    @property
    def url(self):
        '''
        The URL of the server in use
        '''
        return self._url

    def entry_url(self, entry_id):
        '''
        A link to view an entry in the browser. It goes through dbweb0, which
        redirects to the active server, so it keeps working when the server
        changes.

        Args:
            entry_id (int): the ID of the entry
        '''
        return f'{REDIRECT_HOST}{urlparse(self._url).path}/show?e={int(entry_id)}'

    @staticmethod
    def check_server(base_url, timeout=5):
        """
        Check if a server is responsive.
        Returns True if server responds, False otherwise.
        """
        if not base_url:
            return False
        try:
            response = requests.get(base_url, timeout=timeout)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False

    @staticmethod
    def get_active_server(path='/ECL/sbnd/E'):
        """
        Follow the redirect from dbweb0 to find the active server.

        Args:
            path (str): the logbook path, e.g. '/ECL/sbnd/E'

        Returns:
            str: the base URL of the logbook on the active server

        Raises:
            ECLError: if the active server cannot be found
        """
        path = path.rstrip('/')
        try:
            response = requests.get(f'{REDIRECT_HOST}{path}/index',
                                    allow_redirects=True, timeout=10)
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            raise ECLError(f'Cannot find the active ECL server: {e}') from e

        # Keep scheme and host of the final URL, e.g. https://dbweb1.fnal.gov:8443
        parsed = urlparse(response.url)
        return f"{parsed.scheme}://{parsed.netloc}{path}"

    @staticmethod
    def generate_salt():
        '''
        Generates the salt random string
        '''

        return 'salt=' + str(uuid.uuid4())

    def signature(self, arguments, data=''):
        '''
        Constructs the signature: the MD5 hash of the arguments passed to
        the API (exactly as sent), the password and the data (if POST),
        separated by ":".
        '''

        string = f'{arguments}:{self._password}:{data}'
        return hashlib.md5(string.encode('utf-8')).hexdigest()

    def _headers(self, arguments, data=''):
        '''
        Returns the authentication headers for a request
        '''
        return {
            'X-Signature-Method': 'md5',
            'X-User': self._user,
            'X-Signature': self.signature(arguments, data),
        }

    def _get(self, endpoint, params):
        '''
        Sends a signed GET request and returns the response text.

        Args:
            endpoint (str): e.g. 'xml_search'
            params (dict): the query parameters, not yet URL-encoded

        Raises:
            ECLError: if the request fails or the server returns an error
        '''

        # The signature must be computed on the query string exactly as sent.
        # ':', '+' and '/' are left as-is, as earlier versions sent them, so
        # that values like 'Purity+Monitors' or '2012-04-01+12:00:00' still
        # work. Spaces become '+'.
        arguments = urlencode(params, safe=':+/')
        arguments += ('&' if arguments else '') + self.generate_salt()

        url = f'{self._url}/{endpoint}?{arguments}'
        if self._debug:
            logger.info('GET %s', url)

        try:
            r = requests.get(url, headers=self._headers(arguments), timeout=self._to)
            r.raise_for_status()
        except requests.exceptions.RequestException as e:
            raise ECLError(f'ECL request to {endpoint} failed: {e}') from e

        return r.text

    #pylint: disable=too-many-locals
    def search(self,
               category='',
               after='',
               before='',
               form_name='',
               tag='',
               username='',
               substring='',
               words='',
               limit=100):
        '''
        Searches the last entries matching the given criteria.
        Empty arguments are ignored.

        Args:
            category (str): the category to search in, e.g. 'Purity Monitors'
                            (all categories if empty)
            after (str): searches for entries after a certain date, in one of these formats:
                            <n>days (ex: "1days" for the last 24h entries)
                            <n>hours (ex: "1hours" for the last hour entries)
                            <n>minutes (ex: "1minutes" for the last minute entries)
                            yyyy-mm-dd hh:mm:ss (ex: "2012-04-01 12:00:00" or "2012-04-01+12:00:00")
            before (str): searches for entries before a certain date, same formats as after
            form_name (str): searches entries that have "form_name" only
            tag (str): searches entries with a certain tag only
            username (str): searches entries from a particular user only
            substring (str): search for entries having specified text as substring - can be slow
            words (str): indexed search for entries having the words
            limit (int): limit to the number of entries (no limit if None)

        Returns:
            str: the XML response

        Raises:
            ECLError: if the request fails
        '''

        params = {
            'c': category,
            'a': after,
            'b': before,
            'f': form_name,
            't': tag,
            'u': username,
            'st': substring,
            'si': words,
            'l': limit,
        }
        params = {k: v for k, v in params.items() if v not in ('', None)}

        return self._get('xml_search', params)

    def get_entry(self, entry_id):
        '''
        Gets a particular entry.

        Args:
            entry_id (int): The ID of the entry

        Returns:
            str: the XML response

        Raises:
            ECLError: if the request fails
        '''

        return self._get('xml_get', {'e': entry_id})

    def search_entries(self, **kwargs):
        '''
        Like search(), but returns parsed entries.

        Returns:
            list of Entry

        Raises:
            ECLError: if the request fails or the response cannot be parsed
        '''
        text = self.search(**kwargs)
        try:
            return parse_search(text)
        except ET.ParseError as e:
            raise ECLError(f'Cannot parse the search response: {e}') from e

    def fetch_entry(self, entry_id):
        '''
        Like get_entry(), but returns a parsed entry.

        Returns:
            Entry

        Raises:
            ECLError: if the request fails or the response cannot be parsed
        '''
        text = self.get_entry(entry_id)
        try:
            return parse_entry(text, entry_id=entry_id)
        except (ET.ParseError, ValueError) as e:
            raise ECLError(f'Cannot parse entry {entry_id}: {e}') from e

    def post(self, entry, do_post=False):
        '''
        Posts an entry to the e-log

        Args:
            entry (ECLEntry): the entry
            do_post (bool): set this to True to submit the entry to the ECL;
                            if False, nothing is sent (dry run)

        Returns:
            str: the server response, or None for a dry run

        Raises:
            ECLError: if the request fails
        '''

        entry.set_author(self._user)

        xml_data = entry.show()

        arguments = self.generate_salt()
        url = f'{self._url}/xml_post?{arguments}'

        headers = self._headers(arguments, xml_data)
        headers['content-type'] = 'text/xml'

        if self._debug:
            logger.info('POST %s', url)

        if not do_post:
            logger.info('Dry run: entry not posted (set do_post=True to post).')
            return None

        try:
            r = requests.post(url, headers=headers, data=xml_data.encode('utf-8'),
                              timeout=self._to)
            r.raise_for_status()
        except requests.exceptions.RequestException as e:
            raise ECLError(f'ECL post failed: {e}') from e

        if self._debug:
            logger.info('Response: %s', r.text)

        logger.info('Posted.')
        return r.text
