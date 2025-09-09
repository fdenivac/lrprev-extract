# -*- encoding: utf-8 -*-

'''
class LRPrevFile :
    Read Lightroom preview files (.lrprev)

improve from project https://github.com/arnar/lightroommate
'''

import os
import struct
from lrtools.slpp import SLPP

class LRPrevFile():
    """
    datas access to Lightroom preview files (.lrprev)
    """

    def __init__(self, path):
        self._file = open(path, "rb")
        self._sections = []
        self._section_idxs = {}
        self._level_sizes = []
        self._parse_headers()

    @property
    def sections(self):
        ''' return section names list'''
        return [s["name"] for s in self._sections]


    def load(self, section_name):
        '''return specific section'''
        idx = self._section_idxs[section_name]
        hdr = self._sections[idx]
        self._file.seek(hdr["offset"])
        data = self._file.read(hdr["length"])
        return data

    def level_sizes(self, section_name=None):
        '''return sizes for section_name or all levels sizes '''
        if section_name:
            _, level = section_name.split('_')
            return self._level_sizes[int(level) -1]
        return self._level_sizes

    def section_info(self, section_name):
        ''' return section datas'''
        return self._sections[self._section_idxs[section_name]]

    def close(self):
        ''' close preview file'''
        self._file.close()

    def _parse_headers(self):
        '''parse header and lua pyramid'''
        self._file.seek(0)
        i = 0
        while self._file.read(4) == b"AgHg":
            (header_length,) = struct.unpack(">H", self._file.read(2))
            header = self._file.read(header_length - 6)
            (version, kind, length, padding) = struct.unpack(">BBQQ", header[:18])
            name = header[18:].split(b"\0")[0].decode()
            self._sections.append(dict(
                name = name,
                length = length,
                version = version,
                kind = kind,
                offset = self._file.tell()))
            self._section_idxs[name] = i
            i += 1
            self._file.seek(length + padding, os.SEEK_CUR)
        # parse lua pyramid
        datas = self.load('header').decode()[10:]
        header = SLPP().decode(datas)
        self._level_sizes = [(level['width'], level['height']) for level in header['levels']]
