# -*- encoding: utf-8 -*-
# pylint: disable=line-too-long

"""

Show Lightroom preview files infos and extract thumbnails on photos selection

"""

import sys
import os
import argparse
from argparse import RawTextHelpFormatter
import sqlite3
import io

from PIL import Image

from lrtools.lrtoolconfig import lrt_config, LRConfigException
from lrtools.lrcat import LRCatDB, LRCatException
from lrtools.lrselectgeneric import LRSelectException

from lrprev import LRPrevFile


class LRPrevException(Exception):
    ''' LRPrevException generic Exception '''

class LRPreviewsDB():
    '''
    manage Lightroom previews.db database
    '''

    def __init__(self, prevdb_file, open_options="mode=ro"):
        self.conn = self.cursor = None
        def open_db(uri):
            try:
                self.conn = sqlite3.connect(uri, uri='?' in  uri)
                self.cursor = self.conn.cursor()
                return True
            except sqlite3.OperationalError:
                self.conn.close()
                return False
        self.prevdb_file = prevdb_file
        self.root_prev, _ = os.path.split(self.prevdb_file)
        if not os.path.exists(self.prevdb_file):
            raise LRCatException('LR catalog doesn\'t exist')
        modes = f"?{open_options if open_options else ''}"
        if not open_db(f"file:{self.prevdb_file}{modes}"):
            raise LRCatException('Unable to open LR catalog')


    def get_prev_infos(self, lr_id):
        '''Get preview infos from lightroom id_local
        Returns:
            - preview filename or empty string if not exists
            - image orientation
        '''
        rows = self.cursor.execute('SELECT uuid, digest,orientation FROM ImageCacheEntry WHERE imageId=?', (lr_id, )).fetchone()
        if not rows:
            raise LRPrevException
        uuid, digest, orientation = rows
        fname_prev = f'{self.root_prev}/{uuid[:1]}/{uuid[:4]}/{uuid}-{digest}.lrprev'
        if not os.path.exists(fname_prev):
            raise LRPrevException
        return (fname_prev, orientation)


def main():
    ''' Main entry from command line  '''

    #
    # command parser
    #

    parser = argparse.ArgumentParser(description='View infos about Lightroom preview files, extract thumbnails',
                                     formatter_class=RawTextHelpFormatter)
    parser.add_argument('criteria', help='Criteria of select (for syntax: see project "Lightroom-SQL-tools" on github)', nargs='?')
    parser.add_argument('-b', '--lrcat', default=lrt_config.default_lrcat, help='Ligthroom catalog file for database request (default:"%(default)s"), or INI file (lrtools.ini form)')
    parser.add_argument('-t', '--sections', action='store_true', help='Show sections levels name')
    parser.add_argument('-i', '--infos', action='store_true', help='Show sections infos')
    parser.add_argument('-s', '--sizes', action='store_true', help='Show thumbnails size by level')
    parser.add_argument('-e', '--thumb-level',
                        help='Thumbnail level to extract (default: no extract) :\n'
                        '- "1" to "9" : level number\n'
                        '- "max : select max level\n'
                        '- ">NUM" : select level where thumbnail width and height > NUM (ex: ">100")\n'
                        )
    parser.add_argument('-d', '--thumb-dir', help='Directory to extract thumbnails')

    args = parser.parse_args()
    # check thumb-level argument
    try:
        if args.thumb_level:
            if args.thumb_level.startswith('>'):
                int(args.thumb_level[1:])
            else:
                if args.thumb_level.isnumeric():
                    if int(args.thumb_level) < 1:
                        raise ValueError
                elif not args.thumb_level.lower() == 'max':
                    raise ValueError
    except ValueError as _e:
        raise LRPrevException('value invalid for thumb-level option (see --help)') from _e

    # open Lightroom database
    if not args.lrcat.endswith('lrcat'):
        # not a catalog but an INI file
        lrt_config.load(args.lrcat)
        args.lrcat = lrt_config.default_lrcat
    lrdb = LRCatDB(args.lrcat)
    # columns to select
    columns = 'id,name=full'
    columns = [col.strip() for col in columns.split(",")]

    # build previews directory
    base, _ = os.path.splitext(lrdb.lrcat_file)
    root_previews =f'{base} Previews.lrdata'
    print(root_previews)
    if not os.path.exists(root_previews):
        sys.exit(f'Previews path not exists ({root_previews})')
    # open previews database
    prevdb = LRPreviewsDB(os.path.join(root_previews, 'previews.db'))

    # select photos
    try:
        rows = lrdb.lrphoto.select_generic(','.join(columns), args.criteria).fetchall()
    except (LRSelectException)  as _e:
        print(' ==> FAILED:', _e, file=sys.stderr)
        return
    print(f'{len(rows)} photos selected')

    # process photo
    for row in rows:
        lr_id, original_name = row
        print(f'photo_id {lr_id} : {original_name}')
        try:
            fname_preview, orientation = prevdb.get_prev_infos(lr_id)
        except LRPrevException:
            print('  no preview file')
            continue

        # open/decode preview file
        prev = LRPrevFile(fname_preview)

        if args.sections:
            print('  sections: ', prev.sections)
        if args.infos:
            for section in prev.sections:
                print(f'  section_info[{section}]: {prev.section_info(section)}')
        datas = prev.load('header').decode()[10:]
        if args.sizes:
            levels = [ f"{num+1}:{width}x{height}" for num, (width, height) in enumerate(prev.level_sizes())]
            levels = f"{', '.join(levels)}"
            print('  available levels: ', levels)
        if args.thumb_level:
            try:
                if args.thumb_level.lower() == 'max':
                    thumb_level = prev.sections[-1]
                elif args.thumb_level.startswith('>'):
                    size = int(args.thumb_level[1:])
                    for num, (width, height) in enumerate(prev.level_sizes()):
                        if height > size and width > size:
                            thumb_level = f'level_{num + 1}'
                            break
                else:
                    thumb_level = f'level_{args.thumb_level}'
                datas = prev.load(thumb_level)
            except KeyError:
                print('  No datas')
                continue
            width, height = prev.level_sizes(thumb_level)
            print(f'  selected level: {thumb_level} ({width} x {height}). image datas: {len(datas)} bytes')
            fname = f'{lr_id}.jpg'
            if args.thumb_dir:
                fname = os.path.join(args.thumb_dir, fname)
            # support image orientation
            if orientation == 'AB':     # exif orientation = 1
                with open(fname, 'wb') as f:
                    f.write(datas)
                continue
            img = Image.open(io.BytesIO(datas))
            if orientation == 'BA':     # exif orientation = 2
                img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            elif orientation == 'CD':    # exif orientation = 3
                img = img.transpose(Image.Transpose.ROTATE_180)
            elif orientation == 'DC':    # exif orientation = 4
                img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            elif orientation == 'CB':    # exif orientation = 5
                img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM).transpose(Image.Transpose.ROTATE_270)
            elif orientation == 'BC':    # exif orientation = 6
                img = img.transpose(Image.Transpose.ROTATE_270)
            elif orientation == 'AD':    # exif orientation = 7
                img = img.transpose(Image.Transpose.ROTATE_90).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            elif orientation == 'DA':    # exif orientation = 8
                img = img.transpose(Image.Transpose.ROTATE_90)
            else:
                print("  Bad orientation")
                continue
            img.save(fname)
            img.close()



if __name__ == '__main__':
    # protect main from IOError occuring with a pipe command
    try:
        main()
    except IOError as _e:
        if _e.errno not in [22, 32]:
            raise _e
    except (LRConfigException,
            LRSelectException,
            LRCatException,
            LRPrevException) as _e:
        print(' ==> FAILED:', _e, file=sys.stderr)
    except sqlite3.OperationalError as _e:
        print(' ==> FAILED SQL :', _e, file=sys.stderr)
    except KeyboardInterrupt:
        pass
