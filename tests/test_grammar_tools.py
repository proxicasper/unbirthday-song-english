import _setup_path  # noqa: F401  (puts tools/ on sys.path)
import struct
import unittest

from grammar_tools import filter_speaker_anchors, load_L, parse, subfile_layout
from repack import parse_index


class GrammarParserTests(unittest.TestCase):
    def test_register_records_precede_the_real_switch_opcode(self):
        instruction = bytes.fromhex(
            "20 06 00 e0 01 0e 01 "
            "21 06 00 00 01 00 01 "
            "22 06 00 0e 00 "
            "25 06 00 01 00 "
            "34 02 00 fe ff 00 00 00 00 00 00 "
            "10 f7 80 00 00 "
            "04 00 00 02 00"
        )

        result, instructions = parse(instruction, load_L())

        self.assertIsNone(result)
        self.assertEqual(
            [len(bytes.fromhex(item)) for item in instructions],
            [7, 7, 5, 5, 11, 5, 5],
        )

    def test_return_opcode_05_precedes_counted_switch(self):
        instruction = b"\x05\x0e\x00\x00\x01\x00\x01\x00\x02\x00\x00\x00"

        result, instructions = parse(instruction, load_L())

        self.assertIsNone(result)
        self.assertEqual(instructions[0], "05")
        self.assertEqual(len(bytes.fromhex(instructions[1])), 11)

    def test_sentinel_branch_forms_consume_extra_operand(self):
        for opcode in (0x3e, 0xd3):
            with self.subTest(opcode=opcode):
                result, instructions = parse(
                    bytes((opcode, 0xff, 0xff, 0x12, 0x34)),
                    {},
                )
                self.assertIsNone(result)
                self.assertEqual(len(bytes.fromhex(instructions[0])), 5)

    def test_branch_with_register_value_remains_unknown(self):
        result, instructions = parse(bytes((0x3e, 0x01, 0x80)), {})

        self.assertEqual(result, 0)
        self.assertEqual(instructions, [])

    def test_fixed_branch_form_consumes_three_bytes(self):
        result, instructions = parse(bytes((0x3e, 0x01, 0x00)), {})

        self.assertIsNone(result)
        self.assertEqual(instructions, ["3e 01 00"])

    def test_speaker_name_instruction_parses_inline(self):
        result, instructions = parse(b"\x46\x0d\x00name\x00", {})

        self.assertIsNone(result)
        self.assertEqual(instructions, ["46 0d 00 6e 61 6d 65 00"])

    def test_speaker_anchor_inside_counted_branch_table_is_ignored(self):
        data = b"\x0e\x00\x00\x01\x00\x00\x00\x46\x0d\x00A\x00"

        anchors = filter_speaker_anchors(data, 0, [], [(7, 12)], {})

        self.assertEqual(anchors, [])

    def test_speaker_anchor_at_instruction_boundary_is_kept(self):
        data = b"\x00\x46\x0d\x00A\x00"

        anchors = filter_speaker_anchors(data, 0, [], [(1, 6)], {})

        self.assertEqual(anchors, [(1, 6)])

    def test_0x86_consumes_its_terminated_string(self):
        result, instructions = parse(b"\x86\x00\x00\x00\x00name\x00", {})

        self.assertIsNone(result)
        self.assertEqual(instructions, ["86 00 00 00 00 6e 61 6d 65 00"])

    def test_string_operand_aliases_share_their_handler_format(self):
        for opcode in (0xbc, 0xbe):
            with self.subTest(opcode=opcode):
                result, instructions = parse(
                    bytes((opcode, 1, 2, 3, 4)) + b"name\x00",
                    {},
                )

                self.assertIsNone(result)
                self.assertEqual(len(bytes.fromhex(instructions[0])), 10)

    def test_text_event_forms_include_optional_operand(self):
        ordinary, ordinary_instructions = parse(b"\x90\x01\x00line\x00", {})
        special, special_instructions = parse(
            b"\xda\x0a\x00\x34\x12line\x00",
            {},
        )

        self.assertIsNone(ordinary)
        self.assertEqual(len(bytes.fromhex(ordinary_instructions[0])), 8)
        self.assertIsNone(special)
        self.assertEqual(len(bytes.fromhex(special_instructions[0])), 10)

    def test_text_event_with_register_mode_remains_unknown(self):
        result, instructions = parse(b"\x90\x01\x80", {})

        self.assertEqual(result, 0)
        self.assertEqual(instructions, [])

    def test_0xc6_uses_counted_nul_terminated_records(self):
        instruction = b"\xc6\x00\x00\x01\x00\x00\x00" + b"\x00" * 10 + b"x\x00"

        result, instructions = parse(instruction, {})

        self.assertIsNone(result)
        self.assertEqual(len(bytes.fromhex(instructions[0])), len(instruction))

    def test_0xd9_uses_sentinel_controlled_length(self):
        ordinary, _ = parse(b"\xd9\x00\x00\x01\x00\x00\x00", {})
        extended, _ = parse(b"\xd9\x00\x00\xff\xff\x00\x00\x00", {})

        self.assertIsNone(ordinary)
        self.assertIsNone(extended)


    def test_0x4c_and_alias_0xe1_are_seven_bytes(self):
        for opcode in (0x4c, 0xe1):
            with self.subTest(opcode=opcode):
                result, instructions = parse(bytes((opcode, 1, 2, 3, 4, 5, 6, 0x05)), load_L())
                self.assertIsNone(result)
                self.assertEqual([len(bytes.fromhex(i)) for i in instructions], [7, 1])

    def test_0x5f_is_one_byte_not_a_string(self):
        result, instructions = parse(b"\x5f\x05", load_L())

        self.assertIsNone(result)
        self.assertEqual(instructions, ["5f", "05"])

    def test_0xa3_is_counted_switch_alias(self):
        instruction = b"\xa3\x00\x00\x01\x00" + b"\x01\x00" + (9).to_bytes(4, "little")

        result, instructions = parse(instruction, {})

        self.assertIsNone(result)
        self.assertEqual(len(bytes.fromhex(instructions[0])), 11)


def layout_archive(sf0_code=b"\x05", sf1_code=b"\x05"):
    """3 sub-files like sn.bin: sf0 (7-entry header), sf1 (1-entry header), sf2 metadata rows."""
    rows = [b"\x01" + b"\0" * 15, b"\x02" + b"\0" * 15]

    def pad(blob):
        return blob + b"\0" * (-len(blob) % 16)

    sf0 = pad((0x1c).to_bytes(4, "little") * 7 + sf0_code + rows[0])
    sf1 = pad((4).to_bytes(4, "little") + sf1_code + rows[1])
    meta = b"".join(rows)
    files = [sf0, sf1, meta]
    table, cursor = bytearray(), 16 * len(files)
    for blob in files:
        table += struct.pack("<II8s", cursor, len(blob), b"\0" * 8)
        cursor += len(blob)
    return bytes(table) + b"".join(files)


class SubfileLayoutTests(unittest.TestCase):
    def test_header_footer_and_padding_are_found(self):
        data = layout_archive(sf1_code=b"\x5f\x05")
        entries = parse_index(data)

        sf0 = subfile_layout(data, entries, 0)
        sf1 = subfile_layout(data, entries, 1)
        meta = subfile_layout(data, entries, 2)

        self.assertEqual(sf0["header_len"], 0x1c)
        self.assertEqual(len(sf0["header_pointers"]), 7)
        self.assertEqual((sf0["code_end"], sf0["footer_end"], sf0["size"]), (0x1d, 0x2d, 0x30))
        self.assertEqual(sf1["header_pointers"], [(0, 4)])
        self.assertEqual((sf1["code_end"], sf1["footer_end"], sf1["size"]), (6, 22, 32))
        self.assertEqual(meta["header_len"], meta["code_end"])

    def test_missing_footer_row_is_rejected(self):
        data = bytearray(layout_archive())
        start = parse_index(bytes(data))[1][0]
        data[start + 5] = 0x09          # corrupt sf1's footer record

        with self.assertRaisesRegex(ValueError, "footer record not found"):
            subfile_layout(bytes(data), parse_index(bytes(data)), 1)

    def test_wrong_first_entrypoint_is_rejected(self):
        data = bytearray(layout_archive())
        start = parse_index(bytes(data))[1][0]
        data[start] = 8

        with self.assertRaisesRegex(ValueError, "first entrypoint"):
            subfile_layout(bytes(data), parse_index(bytes(data)), 1)


if __name__ == "__main__":
    unittest.main()
