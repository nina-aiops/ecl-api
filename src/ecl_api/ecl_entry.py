'''
Contains the class used to build an ECL entry for posting
'''
import os
import base64
import xml.etree.ElementTree as ET


def _encode(data):
    '''
    Base64-encodes bytes and returns the result as a str, ready to be
    stored as XML text.
    '''
    return base64.b64encode(data).decode('ascii')


class ECLEntry:
    '''
    A class representing a single ECL entry
    '''
    #pylint: disable=too-many-arguments,too-many-positional-arguments

    def __init__(self, category, tags=(), formname='default', text='', preformatted=False,
                 private=False, related_entry=None):
        '''
        Constructor

        Args:
            category (str): the category to post the entry in
            tags (iterable of str): tags to attach to the entry
            formname (str): the name of the form, 'default' for a plain text entry
            text (str): the text of the entry
            preformatted (bool): if True, the text is shown as-is (not as HTML)
            private (bool): if True, the entry is marked private
            related_entry (int): the ID of a related entry, if any
        '''

        # Create the top level element
        self._entry = ET.Element('entry', category=category)

        self._entry.attrib['formatted'] = 'no' if preformatted else 'formatted'
        self._entry.attrib['private'] = 'yes' if private else 'no'

        if related_entry:
            self._entry.attrib['related'] = str(related_entry)

        # Create the form
        self._form = ET.SubElement(self._entry, 'form', name=formname)
        if text:
            self.set_value('text', text)
        for tag in tags:
            ET.SubElement(self._entry, 'tag', name=tag)

    def set_value(self, name, value):
        '''
        Sets a single value to the entry form. Non-string values are
        converted with str().
        '''

        field = ET.SubElement(self._form, 'field', name=name)
        field.text = str(value)

    def set_author(self, name):
        '''
        Sets the author
        '''
        self._entry.attrib['author'] = name

    def set_form_elements(self, form):
        '''
        Sets a form

        Args:
            form (dict): A dictionary containing the form field names and values
        '''
        for name, value in form.items():
            self.set_value(name, value)

    def add_attachment(self, name, filename, data=None):
        '''
        Adds a generic file attachment

        Args:
            name (str): the attachment name
            filename (str): the file name; the file is read from this path
                            unless data is given
            data (bytes): the file content, if not reading from filename
        '''

        field = ET.SubElement(self._entry, 'attachment', type='file',
            name=name, filename=os.path.basename(filename))

        if data is None:
            with open(filename, 'rb') as file:
                data = file.read()
        field.text = _encode(data)

    def add_image(self, name, filename, image=None, caption=''):
        '''
        Adds an image attachment

        Args:
            name (str): the attachment name
            filename (str): the image file name; the image is read from this path
                            unless image is given
            image (bytes): the image content, if not reading from filename
            caption (str): the image caption
        '''

        field = ET.SubElement(self._entry, 'attachment', type='image',
            name=name, filename=os.path.basename(filename), caption=caption)

        if image is None:
            with open(filename, 'rb') as image_file:
                image = image_file.read()
        field.text = _encode(image)

    def show(self, pretty=False):
        '''
        Returns the entry in str format

        Args:
            pretty (bool): If True, adds indentations
        '''

        def indent(elem, level=0):
            '''
            Indents xml text (ET.indent is not available in Python 3.8)
            '''
            i = "\n" + level*"  "
            j = "\n" + (level-1)*"  "
            if len(elem):
                if not elem.text or not elem.text.strip():
                    elem.text = i + "  "
                if not elem.tail or not elem.tail.strip():
                    elem.tail = i
                for subelem in elem:
                    indent(subelem, level+1)
                if not elem.tail or not elem.tail.strip():
                    elem.tail = j
            else:
                if level and (not elem.tail or not elem.tail.strip()):
                    elem.tail = j
            return elem

        if pretty:
            indent(self._entry)
        return ET.tostring(self._entry).decode('UTF-8')
