"""File discovery, optional text reading and collision-safe, verified copying."""
from __future__ import annotations

from pathlib import Path
import hashlib
import os
import re
import shutil
import stat
import subprocess
from contextlib import suppress
from concurrent.futures import ThreadPoolExecutor

import pymupdf
from .identify import identify, Paper
from .archive import short_subject, study_year, academic_range
from .acceleration import tesseract


def windows_exact(path):
    """Verbatim Windows names preserve spaces/dots and support deep directories."""
    name = str(path)
    if not path.is_absolute() or name.startswith(('\\\\?\\', '\\\\.\\')) or '..' in path.parts:
        return path
    prefix = '\\\\?\\'
    if name.startswith('\\\\'):
        name = 'UNC\\' + name[2:]
    return type(path)(prefix + name)


def native(path):
    return windows_exact(path) if os.name == 'nt' else path


def source_root(value):
    path = Path(value).expanduser()
    if os.name == 'nt' and path.is_absolute() and '..' not in path.parts:
        # Resolve via a verbatim path first: resolve() on an ordinary Win32
        # name may silently select a different directory without the space.
        name = str(native(path).resolve())
        if name.startswith('\\\\?\\UNC\\'):
            return Path('\\\\' + name[8:])
        if name.startswith('\\\\?\\') and name[5:7] == ':\\':
            return Path(name[4:])
    return path.resolve()


def linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0) &
                                     stat.FILE_ATTRIBUTE_REPARSE_POINT)


def validate(sources, output):
    if not sources or not output.strip():
        raise ValueError('Choose an input folder and a destination.')
    roots = list(dict.fromkeys(source_root(p) for p in sources if p.strip()))
    if not roots or not any(native(p).is_dir() for p in roots):
        raise ValueError('An input folder is unavailable. Check the path or reconnect the drive.')
    destination = Path(output).expanduser()
    if not destination.is_absolute():
        raise ValueError('Use the full destination path, or choose Browse.')
    root = destination.resolve()
    if root.exists() and not root.is_dir():
        raise ValueError('The destination must be a folder.')
    if any(p.is_relative_to(root) for p in roots):
        raise ValueError('Choose a destination separate from the input folders. A new subfolder is fine.')
    return roots,root


def discover(roots, root, cancel, report, warnings):
    paths = set()
    pending = list(roots)
    visited = set()
    while pending:
        if cancel.is_set():
            return []
        base = pending.pop()
        if base in visited or base == root:
            continue
        visited.add(base)
        try:
            with os.scandir(native(base)) as entries:
                for entry in entries:
                    if cancel.is_set():
                        return []
                    child = base/entry.name
                    if child == root:
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISLNK(info.st_mode) or (getattr(info,'st_file_attributes',0)
                                                        & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(child)
                        elif stat.S_ISREG(info.st_mode) and entry.name.lower().endswith('.pdf'):
                            paths.add(child)
                            if len(paths)%100==0:
                                report(detail=f'{len(paths):,} PDFs found')
                    except OSError as exc:
                        warnings.append(f'Could not inspect "{child}" ({exc.strerror or exc}).')
        except OSError as exc:
            warnings.append(f'Could not read folder "{base}" ({exc.strerror or exc}).')
    return sorted(paths,key=lambda p:str(p).casefold())


def digest(path):
    h = hashlib.sha256()
    with native(path).open('rb') as file:
        for chunk in iter(lambda:file.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def engine():
    found = shutil.which('tesseract')
    if found:
        return found
    if os.name=='nt':
        for var in ['ProgramFiles','LOCALAPPDATA']:
            base = Path(os.environ.get(var,'C:/Program Files'))
            for parent in (base,base/'Programs'):
                exe = parent/'Tesseract-OCR'/'tesseract.exe'
                if exe.is_file():
                    return str(exe)
    return ''


def fingerprint_file(path):
    source = native(path)
    before = source.stat()
    if linked(source) or not stat.S_ISREG(before.st_mode):
        raise ValueError('Source unavailable')
    return before,digest(path)


def read_ahead(paths, cancel):
    """Hash the next file during OCR. All PDF rendering stays on one thread."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = None
        for i,path in enumerate(paths):
            if cancel.is_set():
                return
            current = pending
            pending = pool.submit(fingerprint_file,paths[i+1]) if i+1<len(paths) else None
            yield path,current


def read_paper(path, ocr, report, prefetched=None):
    """Use the first page for headers. Render only sparse, unresolved scans."""
    try:
        source = native(path)
        before,fingerprint = prefetched.result() if prefetched else fingerprint_file(path)
        # For unusual Windows paths, let Python open the exact file. Passing
        # a filename to the PDF library could lose its trailing spaces.
        special = os.name=='nt' and (len(str(path))>=248 or any(
            part.endswith((' ','.')) for part in path.parts))
        document = pymupdf.open(stream=source.read_bytes(),filetype='pdf') if special else pymupdf.open(path)
        with document as pdf:
            if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count:
                raise ValueError('Locked or unreadable PDF')
            first = pdf[0]
            text = first.get_text()[:3500]
            meta = identify(path,text)
            if (len(text.strip())<40 and ocr and meta.role!='Other' and
                    (meta.reason or not all((meta.subject,meta.academic,meta.sem,meta.branch,meta.exam)))):
                report(detail='Reading scan · '+path.name)
                try:
                    ratio = min(2.5,2400/max(1,first.rect.width,first.rect.height))
                    def render():
                        return first.get_pixmap(matrix=pymupdf.Matrix(ratio,ratio),colorspace=pymupdf.csGRAY)
                    header = ocr(fingerprint,render) if callable(ocr) else tesseract(ocr,render())
                    meta = identify(path,header or text)
                except (OSError,subprocess.SubprocessError,RuntimeError,ValueError):
                    if meta.reason or not (meta.subject and meta.academic):
                        meta.reason = meta.reason or 'OCR unavailable'
        after = source.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise ValueError('File changed while reading')
        meta.digest = fingerprint
        return meta
    except Exception as exc:
        return Paper(path,problem=str(exc) or 'Unreadable PDF')


def component(label, limit):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ',label)
    value = ' '.join(value.split())[:limit].strip(' .') or 'Untitled'
    if re.match(r'^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)',value,re.I):
        value = '_'+value
    return value


def target_dir(root, item):
    if (item.reason or item.role not in ('Paper','Answer key') or
            not item.academic or academic_range(item.academic)!=item.academic or
            item.sem not in map(str,range(1,13)) or not item.branch or not item.subject or
            item.exam not in ('ESE','RE-ESE')):
        raise ValueError('Incomplete website metadata. Check Review.')
    return (root/item.academic/('Sem '+item.sem)/component(item.branch,45)/
            component(short_subject(item.subject),62)/item.exam/
            ('AK' if item.role=='Answer key' else 'QP'))


def store_copy(root, item, paper_path=None):
    """Only verified PDFs are written to the website folders."""
    if item.problem:
        raise ValueError(item.problem)
    source = native(item.path)
    if linked(source) or not source.is_file():
        raise ValueError('Source unavailable')
    parent = target_dir(root,item)
    is_key = item.role=='Answer key'
    if is_key:
        if not paper_path or paper_path.parent != parent.parent/'QP':
            raise ValueError('The matching paper was not saved in this exam folder.')
        base = paper_path.stem
    else:
        base = f'{parent.parent.parent.name} {study_year(item.sem)} PYQ {item.academic[2:]}'
    if parent.resolve()!=parent or not parent.is_relative_to(root):
        raise ValueError('Output folder points outside the library')
    parent.mkdir(exist_ok=True,parents=True)
    if parent.resolve()!=parent:
        raise ValueError('Check the destination folder')
    # Additional keys use a distinct suffix so they cannot become another paper's key.
    label = 'AK ' if is_key else ''
    def candidate(number):
        extra = f' ({label}{number})' if number>1 else ''
        return parent/(base+extra+'.pdf')

    slot = re.compile(re.escape(base)+r'(?: \('+label+r'\d+\))?\.pdf$',re.I if os.name=='nt' else 0)
    for old in sorted(parent.iterdir(),key=lambda p:p.name):
        if slot.fullmatch(old.name) and not linked(old) and old.is_file() and digest(old)==item.digest:
            if digest(item.path)!=item.digest:
                raise ValueError('Source changed. Run again.')
            return old,'Existing'
    for number in range(1,100001):
        free = candidate(number)
        if os.path.lexists(free):
            continue
        if not is_key and os.path.lexists(parent.parent/'AK'/free.name):
            continue
        break
    else:
        raise ValueError('Too many filename collisions')
    created = False
    try:
        with source.open('rb') as src,free.open('xb') as dst:
            created = True
            shutil.copyfileobj(src,dst,1024*1024)
            dst.flush()
            os.fsync(dst.fileno())
        if digest(free)!=item.digest:
            raise ValueError('Copy verification failed. Run again.')
    except Exception:
        if created:
            with suppress(OSError):
                free.unlink()
        raise
    return free,'Copied'
