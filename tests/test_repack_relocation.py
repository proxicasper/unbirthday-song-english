import _setup_path  # noqa: F401  (puts tools/ on sys.path)
import struct
import unittest
from unittest.mock import patch

from bytecode_relocator import discover_relocations, verify_resized_subfile
from repack import apply_patches, parse_index


def archive_with_payload(payload):
    entry = struct.pack("<II8s", 16, len(payload), b"\0" * 8)
    return entry + payload


def archive_with_payloads(*payloads):
    table_size = len(payloads) * 16
    entries, contents, cursor = bytearray(), bytearray(), table_size
    for payload in payloads:
        entries += struct.pack("<II8s", cursor, len(payload), b"\0" * 8)
        contents += payload
        cursor += len(payload)
    return bytes(entries + contents)


def bare_layout(data, entries, file_index):
    """Synthetic archives in these tests have no header/footer: all bytes are bytecode."""
    size = entries[file_index][1]
    return dict(header_len=0, header_pointers=[], code_end=size, footer_end=size, size=size)


class RepackRelocationTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("bytecode_relocator._layout", side_effect=bare_layout)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_discovers_opcode_0d_branch_target(self):
        payload = (
            bytes((0x0d, 1, 0, 14, 0, 0, 0))
            + b"\x45\xff\xff\x01\x00x\x00"
            + b"\x05"
        )
        original = archive_with_payload(payload)
        text_patch = (16 + 12, 2, b"longer\x00")

        with patch(
            "bytecode_relocator.load_data",
            return_value=(original, parse_index(original), [(16, 23, 0), (30, 31, 0)]),
        ):
            relocations = discover_relocations(original, [text_patch])

        self.assertEqual(relocations, [(0, 3, 14)])
        updated = apply_patches(original, [text_patch], relocations)
        start, _, _ = parse_index(updated)[0]
        self.assertEqual(int.from_bytes(updated[start + 3:start + 7], "little"), 19)

    def test_discovers_aliased_conditional_branch_targets(self):
        for opcode, field, length in ((0x9b, 5, 9), (0xa2, 3, 7)):
            with self.subTest(opcode=opcode):
                payload = bytearray(length + 7)
                payload[0] = opcode
                payload[field:field + 4] = len(payload).to_bytes(4, "little")
                payload[length:length + 5] = b"\x45\xff\xff\x01\x00"
                payload[length + 5:] = b"x\x00"
                original = archive_with_payload(payload)
                text_offset = 16 + length + 5

                with patch(
                    "bytecode_relocator.load_data",
                    return_value=(original, parse_index(original), [(16, 16 + len(payload), 0)]),
                ):
                    relocations = discover_relocations(
                        original,
                        [(text_offset, 2, b"longer\x00")],
                    )

                self.assertEqual(relocations, [(0, field, length + 7)])
                updated = apply_patches(
                    original,
                    [(text_offset, 2, b"longer\x00")],
                    relocations,
                )
                start, _, _ = parse_index(updated)[0]
                self.assertEqual(
                    int.from_bytes(updated[start + field:start + field + 4], "little"),
                    length + 12,
                )

    def test_rewrites_field_and_target_after_resize(self):
        payload = bytearray(range(24))
        payload[10:14] = (20).to_bytes(4, "little")
        original = archive_with_payload(payload)

        updated = apply_patches(
            original,
            [(18, 2, b"longer")],
            [(0, 10, 20)],
        )

        entry = parse_index(updated)[0]
        start, size, _ = entry
        self.assertEqual(size, len(payload) + 4)
        self.assertEqual(
            int.from_bytes(updated[start + 14:start + 18], "little"),
            24,
        )
        self.assertEqual(updated[start + 2:start + 8], b"longer")

    def test_refuses_unresolved_out_of_file_branch_targets(self):
        source = b"\x03" + (14).to_bytes(4, "little") + b"\x12" + b"\0" * 4
        original = archive_with_payloads(source, b"\x20" * 10)
        source_start = parse_index(original)[0][0]

        with (
            patch(
                "bytecode_relocator.load_data",
                return_value=(
                    original,
                    parse_index(original),
                    [(source_start, source_start + 5, 0)],
                ),
            ),
            patch("bytecode_relocator.load_L", return_value={0x03: 5}),
        ):
            with self.assertRaisesRegex(ValueError, "script-base-relative target"):
                discover_relocations(
                    original, [(source_start + 6, 1, b"expanded")]
                )

    def test_refuses_resize_when_active_base_switch_is_decoded(self):
        for instruction in (
            b"\x04\x00\x80\x04\x00",
            b"\x04\x01\x00\x04\x00",
            b"\x04\x00\x00\x04\x80",
        ):
            with self.subTest(instruction=instruction.hex()):
                original = archive_with_payload(instruction)
                source_start = parse_index(original)[0][0]

                with (
                    patch(
                        "bytecode_relocator.load_data",
                        return_value=(
                            original,
                            parse_index(original),
                            [(source_start, source_start + 5, 0)],
                        ),
                    ),
                    patch("bytecode_relocator.load_L", return_value={0x04: 5}),
                ):
                    with self.assertRaisesRegex(
                        ValueError, "cannot safely resize sub-file 0: .*opcode 0x04"
                    ):
                        discover_relocations(
                            original, [(source_start + 1, 1, b"longer")]
                        )

    def test_allows_constant_subfile_zero_call_if_subfile_zero_is_unresized(self):
        original = archive_with_payloads(b"unchanged", b"\x04\0\0\x04\0")
        source_start = parse_index(original)[1][0]
        with (
            patch(
                "bytecode_relocator.load_data",
                return_value=(
                    original,
                    parse_index(original),
                    [(source_start, source_start + 5, 1)],
                ),
            ),
            patch("bytecode_relocator.load_L", return_value={0x04: 5}),
        ):
            self.assertEqual(
                discover_relocations(
                    original,
                    [(source_start + 1, 1, b"longer")],
                    resized_file_indices={1},
                ),
                [],
            )

    def test_refuses_entrypoint_outside_subfile_zero_table(self):
        original = archive_with_payloads(b"unchanged", b"\x04\0\0\0\x10")
        source_start = parse_index(original)[1][0]
        with (
            patch(
                "bytecode_relocator.load_data",
                return_value=(
                    original,
                    parse_index(original),
                    [(source_start, source_start + 5, 1)],
                ),
            ),
            patch("bytecode_relocator.load_L", return_value={0x04: 5}),
        ):
            with self.assertRaisesRegex(ValueError, "sub-file 0, entry 4096"):
                discover_relocations(
                    original,
                    [(source_start + 1, 1, b"longer")],
                    resized_file_indices={1},
                )

    def test_allows_constant_subfile_zero_call_when_subfile_zero_is_resized(self):
        original = archive_with_payloads(b"unchanged", b"\x04\0\0\x04\0")
        source_start = parse_index(original)[1][0]
        with (
            patch(
                "bytecode_relocator.load_data",
                return_value=(
                    original,
                    parse_index(original),
                    [(source_start, source_start + 5, 1)],
                ),
            ),
            patch("bytecode_relocator.load_L", return_value={0x04: 5}),
        ):
            self.assertEqual(
                discover_relocations(
                    original,
                    [(source_start + 1, 1, b"longer")],
                    resized_file_indices={0, 1},
                ),
                [],
            )

    def test_verifies_resized_instruction_stream_and_relocated_target(self):
        payload = (
            b"\x03"
            + (12).to_bytes(4, "little")
            + b"\x45\xff\xff\x01\x00x\x00"
            + b"\x05"
        )
        original = archive_with_payload(payload)
        start = parse_index(original)[0][0]
        segments = [(start, start + 5, 0), (start + 12, start + 13, 0)]
        text_patch = (start + 10, 2, b"longer\x00")
        relocation = [(0, 1, 12)]
        with (
            patch(
                "bytecode_relocator.load_data",
                return_value=(original, parse_index(original), segments),
            ),
            patch("bytecode_relocator.load_L", return_value={0x03: 5, 0x05: 1}),
        ):
            updated = apply_patches(original, [text_patch], relocation)
            status = verify_resized_subfile(
                original, updated, 0, [text_patch], relocation
            )
            self.assertEqual(status["instructions"], 2)
            self.assertEqual(status["text_starts"], 1)
            self.assertEqual(status["relocations"], 1)

            wrong_target = apply_patches(original, [text_patch])
            with self.assertRaisesRegex(ValueError, "not a known instruction/text boundary"):
                verify_resized_subfile(
                    original, wrong_target, 0, [text_patch], relocation
                )

    def test_rebases_cross_file_target_from_explicit_base(self):
        source = b"\x03" + (24).to_bytes(4, "little") + b"\x12" + b"\0" * 4
        original = archive_with_payloads(b"abcdefghij", source, b"klmnopqrst")
        entries = parse_index(original)

        updated = apply_patches(
            original,
            [
                (entries[0][0], 1, b"first"),
                (entries[1][0] + 6, 1, b"source"),
                (entries[2][0] + 1, 1, b"target"),
            ],
            [(1, 1, 0, 0, 2, 4)],
        )

        source_start = parse_index(updated)[1][0]
        self.assertEqual(
            int.from_bytes(updated[source_start + 1:source_start + 5], "little"),
            38,
        )

    def test_maps_base_offset_when_text_before_it_grows(self):
        source = b"\x03" + (19).to_bytes(4, "little") + b"\x12" + b"\0" * 4
        original = archive_with_payloads(b"abcdefghij", source, b"klmnopqrst")
        entries = parse_index(original)

        updated = apply_patches(
            original,
            [(entries[0][0] + 1, 1, b"resize")],
            [(1, 1, 0, 5, 2, 4)],
        )

        source_start = parse_index(updated)[1][0]
        self.assertEqual(
            int.from_bytes(updated[source_start + 1:source_start + 5], "little"),
            19,
        )

    def test_rejects_pointer_target_inside_replaced_bytes(self):
        original = archive_with_payload(bytes(range(24)))

        with self.assertRaisesRegex(ValueError, "falls inside replaced data"):
            apply_patches(
                original,
                [(20, 4, b"replacement")],
                [(0, 0, 6)],
            )

    def test_preserves_legacy_patch_without_relocations(self):
        original = archive_with_payload(b"abcdefghijkl")

        updated = apply_patches(original, [(20, 2, b"XYZ")])

        start, size, _ = parse_index(updated)[0]
        self.assertEqual(updated[start:start + size], b"abcdXYZghijkl")


def scripted_archive(sf1_code):
    """sf0 (7-entry header), sf1 with the given bytecode, sf2 metadata; like sn.bin."""
    rows = [b"\x01" + b"\0" * 15, b"\x02" + b"\0" * 15]

    def pad(blob):
        return blob + b"\0" * (-len(blob) % 16)

    files = [
        pad((0x1c).to_bytes(4, "little") * 7 + b"\x05" + rows[0]),
        pad((4).to_bytes(4, "little") + sf1_code + rows[1]),
        b"".join(rows),
    ]
    return archive_with_payloads(*files)


# sf1 bytecode (offsets relative to sf1): header 0..4, then
#   0x04: 01 <50>                     unconditional jump to the final return
#   0x09: 31 .. count=2 ..            choice switch, 7-byte head
#   0x10: record 1: 6 bytes, target 42, label "ab"
#   0x1d: record 2: 6 bytes, target 50, label "cd"
#   0x2a: 47 ff ff 01 00 "xy"         text command
#   0x32: 05                          return; footer follows
CHOICE_CODE = (
    b"\x01" + (50).to_bytes(4, "little")
    + b"\x31\x00\x00\x02\x00\x00\x00"
    + b"\0" * 6 + (42).to_bytes(4, "little") + b"ab\x00"
    + b"\0" * 6 + (50).to_bytes(4, "little") + b"cd\x00"
    + b"\x47\xff\xff\x01\x00xy\x00"
    + b"\x05"
)


class HeaderFooterRelocationTests(unittest.TestCase):
    def setUp(self):
        self.original = scripted_archive(CHOICE_CODE)
        self.entries = parse_index(self.original)
        self.start = self.entries[1][0]
        start = self.start
        self.segments = [
            (self.entries[0][0] + 0x1c, self.entries[0][0] + 0x1d, 0),
            (start + 4, start + 0x2a, 1),
            (start + 0x32, start + 0x33, 1),
        ]
        self.lengths = {0x01: 5, 0x05: 1}

    def discover(self, patches, data=None):
        data = self.original if data is None else data
        return discover_relocations(
            data, patches, entries=parse_index(data),
            segments=self.segments, lengths=self.lengths,
        )

    def test_record_switch_targets_use_label_terminated_stride(self):
        relocations = self.discover([(self.start + 0x2f, 3, b"xy\x00")])

        self.assertEqual(
            relocations,
            [(1, 0, 4), (1, 0x05, 50), (1, 0x16, 42), (1, 0x23, 50)],
        )

    def test_resized_text_and_choice_label_relocate_and_verify(self):
        from build_patch import padding_patch

        text = [
            (self.start + 0x1a, 3, b"Choice A\x00"),
            (self.start + 0x2f, 3, b"longer text\x00"),
        ]
        patches = text + [padding_patch(self.original, self.entries, 1, text)]
        relocations = self.discover(patches)
        updated = apply_patches(self.original, patches, relocations)
        new_start, new_size, _ = parse_index(updated)[1]
        blob = updated[new_start:new_start + new_size]

        self.assertEqual(new_size % 16, 0)
        self.assertEqual(int.from_bytes(blob[0:4], "little"), 4)
        self.assertEqual(int.from_bytes(blob[0x05:0x09], "little"), 50 + 15)
        self.assertEqual(int.from_bytes(blob[0x16:0x1a], "little"), 42 + 6)
        self.assertEqual(blob[0x1a:0x23], b"Choice A\x00")
        self.assertEqual(int.from_bytes(blob[0x29:0x2d], "little"), 50 + 15)
        status = verify_resized_subfile(
            self.original, updated, 1, patches, relocations,
            segments=self.segments, lengths=self.lengths,
        )
        self.assertEqual(status["relocations"], 4)

        unrelocated = apply_patches(self.original, patches)
        with self.assertRaises(ValueError):
            verify_resized_subfile(
                self.original, unrelocated, 1, patches, relocations,
                segments=self.segments, lengths=self.lengths,
            )

    def test_header_entrypoint_must_be_a_boundary(self):
        data = bytearray(self.original)
        data[self.start:self.start + 4] = (4).to_bytes(4, "little")
        sf0 = self.entries[0][0]
        data[sf0 + 4:sf0 + 8] = (0x1e).to_bytes(4, "little")    # not an instruction start
        with self.assertRaisesRegex(ValueError, "header entrypoint"):
            discover_relocations(
                bytes(data), [(sf0 + 0x1c, 1, b"\x05\x05")], entries=self.entries,
                segments=self.segments, lengths=self.lengths,
            )

    def test_cross_file_calls_must_use_header_entrypoints(self):
        cases = (
            (b"\x04\x01\x00\x00\x00", None),                  # sub-file 1, entry 0
            (b"\x04\x00\x00\x06\x00", None),                  # sub-file 0, entry 6 of 7
            (b"\x02\x01\x00\x00\x00", None),
            (b"\x04\x00\x00\x07\x00", "entry 7"),
            (b"\x02\x01\x00\x01\x00", "entry 1"),
            (b"\x04\x02\x00\x00\x00", "unknown sub-file 2"),  # the metadata table
            (b"\x02\x01\x80\x00\x00", "dynamic"),
        )
        for instruction, error in cases:
            with self.subTest(instruction=instruction.hex(" ")):
                code = instruction + b"\x47\xff\xff\x01\x00xy\x00\x05"
                original = scripted_archive(code)
                start = parse_index(original)[1][0]
                segments = [(start + 4, start + 9, 1), (start + 17, start + 18, 1)]
                call = lambda: discover_relocations(
                    original, [(start + 14, 3, b"longer\x00")],
                    segments=segments, lengths={0x02: 5, 0x04: 5, 0x05: 1},
                )
                if error is None:
                    self.assertEqual(call(), [(1, 0, 4)])
                else:
                    with self.assertRaisesRegex(ValueError, error):
                        call()

    def test_opcode_01_is_a_relocated_jump(self):
        relocations = self.discover([(self.start + 0x2f, 3, b"longer\x00")])

        self.assertIn((1, 0x05, 50), relocations)


if __name__ == "__main__":
    unittest.main()
