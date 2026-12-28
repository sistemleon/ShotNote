"""Varno pisanje datotek: vsebina gre najprej v začasno datoteko, zato prekinitev ne pokvari prejšnje."""
import os
import tempfile

from gi.repository import GdkPixbuf


def write_atomic(path, data):
    path = os.path.realpath(path)
    fd, tmp = tempfile.mkstemp(prefix=".shotnote-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        umask = os.umask(0)
        os.umask(umask)
        os.chmod(tmp, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o666 & ~umask)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def image_bytes(pb, fmt="png"):
    """Slika v zapisu fmt. JPG in BMP nimata prosojnosti, zato dobita belo podlago (sicer bi bila črna)."""
    if fmt != "png" and pb.get_has_alpha():
        pb = pb.composite_color_simple(pb.get_width(), pb.get_height(), GdkPixbuf.InterpType.NEAREST, 255, 1,
                                       0xFFFFFF, 0xFFFFFF)
    _ok, data = pb.save_to_bufferv(fmt, [], [])
    return bytes(data)
