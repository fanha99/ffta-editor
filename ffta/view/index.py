"""Which pictures show each tile: {tile key: [(kind, key, frame)]} (see
kinds.tile_keys).  No Qt."""
from ffta.view import kinds


def build(rom, only=kinds.KINDS):
    reader = kinds.Reader.of(rom)
    out = {}
    for name in only:
        module = kinds.kind(name)
        for key, _ in module.listed(reader):
            for n, shot in enumerate(module.load(reader, key).shots):
                entry = name, key, n
                for tile in shot.keys():
                    out.setdefault(tile, []).append(entry)
    return out


def pictures(index, keys):
    """[(kind, key, first frame)] that show any of the tile keys."""
    found = {}
    for tile in keys:
        for name, key, frame in index.get(tile, ()):
            if (name, key) not in found or frame < found[name, key]:
                found[name, key] = frame
    return [(name, key, frame) for (name, key), frame in found.items()]
