#!/usr/bin/env python3
"""Rebuild the decompressed sn.bin archive after replacing strings with texts of ANY length.

Archive layout (decompressed): 276 index entries of 16 bytes (u32 offset, u32 size, 8 bytes kept as-is) followed by the
sub-files, contiguous, no padding. This tool applies byte patches inside sub-files, then rewrites every offset/size.

    from repack import apply_patches
    new_data = apply_patches(data, patches, relocations)

`apply_patches` only fixes offsets explicitly supplied in its relocation list. `build_patch.py` discovers those with
`bytecode_relocator.py` and refuses to resize files whose instruction gaps are not fully decoded. Patches must not
overlap or cross a sub-file boundary. A local relocation is (source file, field offset, target offset); an explicit
base-relative relocation is (source file, field offset, base file, base offset, target file, target offset); each
offset is relative to the file immediately before it.
"""
import struct


def parse_index(data):
    first = struct.unpack_from('<I', data, 0)[0]
    n = first // 16
    return [list(struct.unpack_from('<II8s', data, i * 16)) for i in range(n)]


def _map_offset(offset, patches):
    delta = 0
    for rel, old_len, new in sorted(patches):
        end = rel + old_len
        if offset < rel:
            break
        if offset == rel:
            return rel + delta
        if rel < offset < end:
            raise ValueError(f"pointer target {offset:#x} falls inside replaced data")
        delta += len(new) - old_len
    return offset + delta


def apply_patches(data, patches, relocations=()):
    """Apply string patches and local or explicitly based pointer relocations."""
    ents = parse_index(data)
    table_size = len(ents) * 16
    assert ents[0][0] == table_size, "unexpected archive layout"
    blobs = [bytearray(data[o:o + s]) for o, s, _ in ents]
    per_file = {}
    for off, old_len, new in sorted(patches):
        for k, (o, s, _) in enumerate(ents):
            if o <= off and off + old_len <= o + s:
                per_file.setdefault(k, []).append((off - o, old_len, new))
                break
        else:
            raise ValueError(f"patch at {off:#x} is outside every sub-file")
    for k, plist in per_file.items():
        blob, out, pos = blobs[k], bytearray(), 0
        for rel, old_len, new in sorted(plist):
            assert rel >= pos, "overlapping patches"
            out += blob[pos:rel] + new
            pos = rel + old_len
        out += blob[pos:]
        blobs[k] = out
    normalized_relocations = []
    for relocation in relocations:
        if len(relocation) == 3:
            source_file, field, target = relocation
            base_file, base_offset = source_file, 0
            target_file, target_offset = source_file, target
        elif len(relocation) == 6:
            (
                source_file,
                field,
                base_file,
                base_offset,
                target_file,
                target_offset,
            ) = relocation
        else:
            raise ValueError(f"invalid relocation tuple: {relocation!r}")
        if source_file < 0 or source_file >= len(blobs):
            raise ValueError(f"invalid relocation source sub-file index {source_file}")
        if base_file < 0 or base_file >= len(blobs):
            raise ValueError(f"invalid relocation base sub-file index {base_file}")
        if base_offset < 0 or base_offset > ents[base_file][1]:
            raise ValueError(
                f"invalid relocation base offset {base_offset:#x} "
                f"in sub-file {base_file}"
            )
        if target_file < 0 or target_file >= len(blobs):
            raise ValueError(f"invalid relocation target sub-file index {target_file}")
        normalized_relocations.append(
            (
                source_file,
                field,
                base_file,
                base_offset,
                target_file,
                target_offset,
            )
        )

    new_starts = []
    cursor = table_size
    for blob in blobs:
        new_starts.append(cursor)
        cursor += len(blob)

    for (
        file_index,
        field,
        base_file,
        base_offset,
        target_file,
        target,
    ) in normalized_relocations:
        old_patches = per_file.get(file_index, [])
        target_patches = per_file.get(target_file, [])
        base_patches = per_file.get(base_file, [])
        old_size = ents[file_index][1]
        target_size = ents[target_file][1]
        if target < 0 or target > target_size:
            raise ValueError(
                f"pointer target {target:#x} is outside sub-file {target_file}"
            )
        if field < 0 or field + 4 > old_size:
            raise ValueError(
                f"pointer field {field:#x} is outside sub-file {file_index}"
            )
        if any(field < rel + old_len and rel < field + 4
               for rel, old_len, _ in old_patches):
            raise ValueError(
                f"pointer field {field:#x} overlaps replaced data in sub-file {file_index}"
            )
        new_field = _map_offset(field, old_patches)
        new_target = _map_offset(target, target_patches)
        new_base = _map_offset(base_offset, base_patches)
        new_target = (
            new_starts[target_file] + new_target
            - new_starts[base_file] - new_base
        )
        if new_target < 0 or new_target > 0xffffffff:
            raise ValueError(f"relocated target {new_target:#x} exceeds u32")
        if new_field + 4 > len(blobs[file_index]):
            raise ValueError(
                f"relocated pointer field {new_field:#x} is outside sub-file {file_index}"
            )
        blobs[file_index][new_field:new_field + 4] = new_target.to_bytes(4, "little")
    index, cur = bytearray(), table_size
    for k, (_, _, tail) in enumerate(ents):
        index += struct.pack('<II8s', cur, len(blobs[k]), tail)
        cur += len(blobs[k])
    return bytes(index) + b''.join(bytes(b) for b in blobs)
