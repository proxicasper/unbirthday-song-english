import _setup_path  # noqa: F401  (puts tools/ on sys.path)
import unittest

from build_patch import passage_groups


class PassageGroupTests(unittest.TestCase):
    def test_strings_joined_by_0x48_share_a_box_until_click_wait(self):
        # box 1 = "aa" + "bb" (joined by 48 ff ff); click wait; box 2 = "cc"
        data = (
            b"\x47\xff\xff\x01\x00aa\x00"
            b"\x48\xff\xff"
            b"\x47\xff\xff\x02\x00bb\x00"
            b"\x2d\x08\x00\x02\x00"
            b"\x47\xff\xff\x03\x00cc\x00"
        )
        records = [(5, 3, "a"), (16, 3, "b"), (29, 3, "c")]

        groups = passage_groups(data, records, {0x2d: 5, 0x48: 3})

        self.assertEqual([[r[2] for r in g] for g in groups], [["a", "b"], ["c"]])

    def test_adjacent_without_0x48_are_separate(self):
        data = b"\x47\xff\xff\x01\x00aa\x00\x47\xff\xff\x02\x00bb\x00"

        groups = passage_groups(data, [(5, 3, "a"), (13, 3, "b")], {0x48: 3})

        self.assertEqual(len(groups), 2)


if __name__ == "__main__":
    unittest.main()
