#!/usr/bin/env python3
"""Discover verified sub-file pointer fields for resized script patches."""

from collections import Counter

from grammar_tools import SF0_HEADER_LEN, load_L, load_data, parse, subfile_layout
from repack import parse_index


# Aliases are opcode + 0x95 in the VM jump table (app0.elf 0x810b57c0).
BRANCH_FIELDS = {
    0x01: 1,   # unconditional jump (alias 0x96)
    0x03: 1,
    0x0d: 3,
    0x06: 5,
    0x07: 5,
    0x08: 5,
    0x09: 5,
    0x0a: 5,
    0x0b: 5,
    0x0c: 3,
    0x96: 1,
    0x98: 1,
    0x9b: 5,
    0x9c: 5,   # alias 0x07
    0x9d: 5,   # alias 0x08
    0x9e: 5,
    0x9f: 5,
    0xa0: 5,
    0xa1: 3,   # alias 0x0c
    0xa2: 3,
}

# Counted switch: 5-byte head, then count x (u16 value, u32 target).
SWITCH_OPCODES = (0x0e, 0xa3)
# Record switch: 7-byte head, then count x (6 bytes, u32 target, NUL-terminated label).
RECORD_SWITCH_OPCODES = (0x31, 0x32, 0xc6)

ROW_BREAK = b"\x48\xff\xff"   # newline between two text commands on a centered page

DATA_POINTER_FIELDS = {
    0x19: 3,
    0x24: 3,
    0x3a: 1,
    0xae: 3,   # alias 0x19
}


def _parse_gap(data, start, end, lengths):
    result, encoded = parse(data[start:end], lengths)
    if result is not None:
        blocker = data[start + result] if result >= 0 else None
        reason = "overrun" if blocker is None else f"unknown opcode {blocker:#04x}"
        raise ValueError(f"{reason} in gap {start:#x}..{end:#x}")

    cursor = 0
    instructions = []
    for item in encoded:
        while cursor < end - start and data[start + cursor] == 0xff:
            cursor += 1
        instruction = bytes.fromhex(item)
        if data[start + cursor:start + cursor + len(instruction)] != instruction:
            raise ValueError(f"decoder alignment mismatch in gap at {start + cursor:#x}")
        instructions.append((cursor, instruction))
        cursor += len(instruction)
    if any(value != 0xff for value in data[start + cursor:end]):
        raise ValueError(f"unparsed bytes remain in gap {start + cursor:#x}..{end:#x}")
    return instructions


def _map_offset(offset, patches):
    delta = 0
    for relative, old_len, new in sorted(patches):
        end = relative + old_len
        if offset < relative:
            break
        if relative < offset < end:
            raise ValueError(f"offset {offset:#x} falls inside replaced text")
        delta += len(new) - old_len
    return offset + delta


def _append_text_tokens(data, file_start, start, end, tokens):
    while start < end:
        command = data[file_start + start]
        if data[file_start + start:file_start + start + 3] == ROW_BREAK:
            # newline between rows; only present here when the builder inserted extra rows
            tokens.append(("instruction", start, ROW_BREAK))
            start += 3
            continue
        if command in (0x45, 0x47):
            mode = int.from_bytes(data[file_start + start + 1:file_start + start + 3], "little")
            prefix = 5 if mode in (10, 0xffff) else 3
        elif command == 0x46 and data[file_start + start + 1:file_start + start + 3] == b"\x0d\x00":
            prefix = 3
        else:
            raise ValueError(f"unknown text anchor at {start:#x}")
        terminator = data.find(b"\0", file_start + start + prefix, file_start + end)
        if terminator < 0:
            raise ValueError(f"unterminated text anchor at {start:#x}")
        text_end = terminator + 1 - file_start
        raw = data[file_start + start:file_start + text_end]
        if len(raw) <= prefix:
            raise ValueError(f"empty text anchor at {start:#x}")
        tokens.append(("text", start, raw[:prefix]))
        start = text_end



def _layout(data, entries, file_index):
    return subfile_layout(data, entries, file_index)


def _subfile_stream(data, file_start, file_size, gaps, lengths, layout=None):
    """Decode header, gaps, anchor spans and footer into an ordered, text-payload-independent stream."""
    if layout is None:
        layout = dict(header_len=0, code_end=file_size, footer_end=file_size, size=file_size)
    header_len, code_end = layout["header_len"], layout["code_end"]
    tokens = []
    if header_len:
        tokens.append(("header", 0, data[file_start:file_start + header_len]))
    cursor = header_len
    for index, (start, end) in enumerate(gaps):
        relative_start, relative_end = start - file_start, end - file_start
        if relative_start > cursor:
            _append_text_tokens(data, file_start, cursor, relative_start, tokens)
            cursor = relative_start
        if relative_start != cursor:
            raise ValueError(
                f"gap coverage mismatch in sub-file: expected {cursor:#x}, "
                f"found {relative_start:#x}"
            )
        for offset, instruction in _parse_gap(data, start, end, lengths):
            absolute = start + offset
            while cursor < absolute - file_start:
                tokens.append(("padding", cursor, b"\xff"))
                cursor += 1
            tokens.append(("instruction", cursor, instruction))
            cursor += len(instruction)

        while cursor < relative_end:
            tokens.append(("padding", cursor, b"\xff"))
            cursor += 1
        if index + 1 < len(gaps):
            next_start = gaps[index + 1][0]
            text_end = next_start - file_start
            if text_end < cursor:
                raise ValueError("overlapping decoder gaps")
            if text_end > cursor:
                _append_text_tokens(data, file_start, cursor, text_end, tokens)
                cursor = text_end
    if cursor < code_end:
        _append_text_tokens(data, file_start, cursor, code_end, tokens)
        cursor = code_end
    if cursor != code_end:
        raise ValueError(
            f"sub-file stream ends at {cursor:#x}, expected {code_end:#x}"
        )
    if layout["footer_end"] > code_end:
        tokens.append(("footer", code_end, data[file_start + code_end:file_start + layout["footer_end"]]))
    return tokens


def verify_resized_subfile(
    old_data, new_data, file_index, patches, relocations, *, segments=None, lengths=None
):
    """Fail closed unless resized bytecode preserves its decoded stream and targets."""
    old_entries = parse_index(old_data)
    new_entries = parse_index(new_data)
    old_start, old_size, _ = old_entries[file_index]
    new_start, new_size, _ = new_entries[file_index]
    old_layout = _layout(old_data, old_entries, file_index)
    new_layout = _layout(new_data, new_entries, file_index)
    local_patches = sorted(
        (offset - old_start, old_len, new)
        for offset, old_len, new in patches
    )
    if segments is None:
        _, _, segments = load_data(old_data)
    gaps = [
        (start, end)
        for start, end, index in segments
        if index == file_index
    ]
    if lengths is None:
        lengths = load_L()
    old_tokens = _subfile_stream(old_data, old_start, old_size, gaps, lengths, old_layout)
    new_gaps = [
        (new_start + _map_offset(start - old_start, local_patches),
         new_start + _map_offset(end - old_start, local_patches))
        for start, end in gaps
    ]
    new_tokens = _subfile_stream(new_data, new_start, new_size, new_gaps, lengths, new_layout)
    # Rows the builder inserted (row break + text command) lie inside a replacement: drop them.
    inserted_ranges, shift = [], 0
    for relative, old_len, replacement in local_patches:      # sorted by offset
        inserted_ranges.append((relative + shift, relative + shift + len(replacement)))
        shift += len(replacement) - old_len
    new_tokens = [
        token
        for token in new_tokens
        if not any(lo < token[1] < hi for lo, hi in inserted_ranges)
    ]
    if len(old_tokens) != len(new_tokens):
        raise ValueError(
            f"sub-file {file_index}: token count changed "
            f"{len(old_tokens)} -> {len(new_tokens)}"
        )

    relocation_fields = {}
    for source_file, field, target in relocations:
        if source_file == file_index:
            relocation_fields[field] = target

    old_starts = {
        start: index
        for index, (kind, start, _) in enumerate(old_tokens)
        if kind in ("instruction", "text")
    }
    new_starts = {
        start: index
        for index, (kind, start, _) in enumerate(new_tokens)
        if kind in ("instruction", "text")
    }
    pointer_checks = []

    for index, (old_token, new_token) in enumerate(zip(old_tokens, new_tokens)):
        old_kind, old_offset, old_raw = old_token
        new_kind, new_offset, new_raw = new_token
        if old_kind != new_kind:
            raise ValueError(f"sub-file {file_index}: token kind changed at {index}")
        if old_kind == "text":
            if old_raw != new_raw:
                raise ValueError(f"sub-file {file_index}: text command changed at {index}")
            continue
        if old_kind in ("padding", "footer"):
            if old_raw != new_raw:
                raise ValueError(f"sub-file {file_index}: {old_kind} changed at {index}")
            continue
        opcode = old_raw[0] if old_kind == "instruction" else None
        old_end = old_offset + len(old_raw)
        # Text patches inside an instruction are allowed only for choice labels of a record switch.
        inner_patches = [
            (relative - old_offset, old_len, replacement)
            for relative, old_len, replacement in local_patches
            if old_offset <= relative < old_end
        ]
        # Allowed: choice labels in record switches, and a speaker name inline in 0x46 0d 00.
        if inner_patches and opcode not in RECORD_SWITCH_OPCODES and not (
            opcode == 0x46 and all(inner == 3 for inner, _, _ in inner_patches)
        ):
            raise ValueError(f"sub-file {file_index}: text patch inside instruction at {index}")
        if any(inner + old_len > len(old_raw) for inner, old_len, _ in inner_patches):
            raise ValueError(f"sub-file {file_index}: text patch crosses instruction at {index}")
        if new_offset != _map_offset(old_offset, local_patches):
            raise ValueError(f"sub-file {file_index}: token {index} moved unexpectedly")
        expected = bytearray()
        cursor = 0
        for inner, old_len, replacement in sorted(inner_patches):
            expected += old_raw[cursor:inner] + replacement
            cursor = inner + old_len
        expected += old_raw[cursor:]
        if len(expected) != len(new_raw) or (
            old_kind == "instruction" and old_raw[0] != new_raw[0]
        ):
            raise ValueError(f"sub-file {file_index}: instruction changed at {index}")
        new_pointer_bytes = set()
        for field, target in relocation_fields.items():
            if old_offset <= field < old_end:
                if field + 4 > old_end:
                    raise ValueError(f"sub-file {file_index}: pointer field crosses instruction")
                new_inner = _map_offset(field, local_patches) - new_offset
                pointer_checks.append((index, new_inner, target, opcode))
                new_pointer_bytes.update(range(new_inner, new_inner + 4))
        for byte_index, (expected_byte, new_byte) in enumerate(zip(expected, new_raw)):
            if byte_index in new_pointer_bytes:
                continue
            if expected_byte != new_byte:
                raise ValueError(
                    f"sub-file {file_index}: non-pointer byte changed at "
                    f"instruction {index}+{byte_index:#x}"
                )

    new_local_patches = local_patches
    for token_index, inner, old_target, opcode in pointer_checks:
        new_field = new_tokens[token_index][1] + inner
        new_raw = new_tokens[token_index][2]
        new_target = int.from_bytes(new_raw[inner:inner + 4], "little")
        if opcode in DATA_POINTER_FIELDS:
            expected = _map_offset(old_target, new_local_patches)
            if new_target != expected:
                raise ValueError(
                    f"sub-file {file_index}: data pointer at "
                    f"{new_field:#x} maps to {new_target:#x}, expected {expected:#x}"
                )
        else:
            if old_target not in old_starts:
                raise ValueError(
                    f"sub-file {file_index}: pointer target {old_target:#x} "
                    "is not a known instruction/text boundary"
                )
            if new_target not in new_starts:
                raise ValueError(
                    f"sub-file {file_index}: relocated target {new_target:#x} "
                    "is not a known instruction/text boundary"
                )
            if old_starts[old_target] != new_starts[new_target]:
                raise ValueError(
                    f"sub-file {file_index}: pointer at {new_field:#x} changed "
                    f"target instruction index {old_starts[old_target]} -> "
                    f"{new_starts[new_target]}"
                )

    return {
        "instructions": sum(kind == "instruction" for kind, _, _ in old_tokens),
        "text_starts": sum(kind == "text" for kind, _, _ in old_tokens),
        "relocations": len(pointer_checks),
    }


def _check_target(file_index, relative, target, file_size, boundaries, what):
    if target > file_size:
        raise ValueError(
            f"cannot safely resize sub-file {file_index}: {what} at "
            f"{relative:#x} has script-base-relative target {target:#x} "
            "outside the sub-file"
        )
    if target not in boundaries:
        raise ValueError(
            f"cannot safely resize sub-file {file_index}: {what} at "
            f"{relative:#x} targets non-boundary {target:#x}"
        )


def discover_relocations(
    data, patches, resized_file_indices=None, *, entries=None, segments=None, lengths=None
):
    """Return local pointer relocations for completely decoded patched sub-files.

    Files with resized text must have every text-to-text gap decoded exactly.
    Header entrypoints, branches, switch tables and data pointers are relocated.
    Cross-file calls (0x02/0x97 and 0x04/0x99) select a sub-file's header
    entrypoint by index, so they stay valid when only constant forms are used.
    """
    if entries is None:
        entries = parse_index(data)
    patched_files = set()
    for offset, old_len, _ in patches:
        for file_index, (start, size, _) in enumerate(entries):
            if start <= offset and offset + old_len <= start + size:
                patched_files.add(file_index)
                break
        else:
            raise ValueError(f"patch at {offset:#x} is outside every sub-file")

    if segments is None:
        _, _, segments = load_data(data)
    if lengths is None:
        lengths = load_L()
    gaps_by_file = {file_index: [] for file_index in patched_files}
    for start, end, file_index in segments:
        if file_index in gaps_by_file:
            gaps_by_file[file_index].append((start, end))

    decoded_by_file = {}
    failures = Counter()
    for file_index in sorted(patched_files):
        file_start, file_size, _ = entries[file_index]
        layout = _layout(data, entries, file_index)
        instructions = []
        boundaries = set()
        for start, end in gaps_by_file[file_index]:
            try:
                decoded = _parse_gap(data, start, end, lengths)
            except ValueError:
                result, _ = parse(data[start:end], lengths)
                blocker = (
                    data[start + result]
                    if result is not None and result >= 0
                    else None
                )
                failures[(file_index, blocker)] += 1
                continue
            for offset, instruction in decoded:
                relative = start - file_start + offset
                instructions.append((relative, instruction))
                boundaries.add(relative)
            boundaries.add(end - file_start)
        decoded_by_file[file_index] = (file_size, layout, instructions, boundaries)

    if failures:
        failure_items = sorted(
            failures.items(),
            key=lambda item: (
                item[0][0],
                -1 if item[0][1] is None else item[0][1],
            ),
        )
        summary = ", ".join(
            f"{file_index}:{'overrun' if blocker is None else hex(blocker)} ({count})"
            for (file_index, blocker), count in failure_items[:12]
        )
        remaining = sum(count for _, count in failure_items[12:])
        if remaining:
            summary += f", and {remaining} more"
        raise ValueError(
            "cannot safely resize text in sub-files with undecoded gaps: " + summary
        )

    relocations = set()
    for file_index, (file_size, layout, instructions, boundaries) in decoded_by_file.items():
        for field, target in layout["header_pointers"]:
            _check_target(file_index, field, target, file_size, boundaries, "header entrypoint")
            relocations.add((file_index, field, target))

        for relative, instruction in instructions:
            opcode = instruction[0]
            if opcode in (0x02, 0x97, 0x04, 0x99):
                if len(instruction) != 5:
                    raise ValueError(
                        f"cannot safely resize sub-file {file_index}: "
                        f"malformed opcode {opcode:#04x} at {relative:#x}"
                    )
                target_file = int.from_bytes(instruction[1:3], "little")
                entry = int.from_bytes(instruction[3:5], "little")
                if instruction[2] & 0x80 or instruction[4] & 0x80:
                    raise ValueError(
                        f"cannot safely resize sub-file {file_index}: "
                        f"dynamic or nonzero-base opcode {opcode:#04x} at {relative:#x}"
                    )
                if target_file >= len(entries) - 1:
                    raise ValueError(
                        f"cannot safely resize sub-file {file_index}: opcode "
                        f"{opcode:#04x} at {relative:#x} selects unknown sub-file {target_file}"
                    )
                entry_count = SF0_HEADER_LEN // 4 if target_file == 0 else 1
                if opcode in (0x02, 0x97):
                    allowed = entry == 0
                else:
                    allowed = entry < entry_count if target_file == 0 else entry == 0
                if not allowed:
                    raise ValueError(
                        f"cannot safely resize sub-file {file_index}: "
                        f"dynamic or nonzero-base opcode {opcode:#04x} at {relative:#x} "
                        f"(sub-file {target_file}, entry {entry})"
                    )
                continue

            if opcode in BRANCH_FIELDS:
                field = BRANCH_FIELDS[opcode]
                if field + 4 > len(instruction):
                    raise ValueError(
                        f"truncated branch opcode {opcode:#04x} in sub-file {file_index}"
                    )
                target = int.from_bytes(instruction[field:field + 4], "little")
                _check_target(file_index, relative, target, file_size, boundaries, "branch")
                relocations.add((file_index, relative + field, target))
                continue

            if opcode in SWITCH_OPCODES:
                count = int.from_bytes(instruction[3:5], "little", signed=True)
                for case in range(max(count, 0)):
                    field = 7 + case * 6
                    target = int.from_bytes(instruction[field:field + 4], "little")
                    _check_target(file_index, relative, target, file_size, boundaries, "switch")
                    relocations.add((file_index, relative + field, target))
                continue

            if opcode in RECORD_SWITCH_OPCODES:
                count = int.from_bytes(instruction[3:5], "little", signed=True)
                record = 7
                for case in range(max(count, 0)):
                    field = record + 6
                    target = int.from_bytes(instruction[field:field + 4], "little")
                    _check_target(file_index, relative, target, file_size, boundaries, "switch")
                    relocations.add((file_index, relative + field, target))
                    terminator = instruction.find(b"\x00", record + 10)
                    if terminator < 0:
                        raise ValueError(
                            f"malformed opcode {opcode:#04x} in sub-file {file_index}"
                        )
                    record = terminator + 1
                continue

            if opcode in DATA_POINTER_FIELDS:
                field = DATA_POINTER_FIELDS[opcode]
                if field + 4 > len(instruction):
                    raise ValueError(
                        f"truncated data pointer opcode {opcode:#04x} "
                        f"in sub-file {file_index}"
                    )
                target = int.from_bytes(instruction[field:field + 4], "little")
                if 0 < target <= file_size:
                    relocations.add((file_index, relative + field, target))

    return sorted(relocations)
