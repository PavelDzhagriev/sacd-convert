import unittest

from kedr.layout import (
    WAVE_BITS,
    channel_map,
    channel_order,
    channelmap_filter,
    default_layout,
    ffmpeg_layout,
    resolve_layout,
    surround_variant,
    wave_mask,
)
from kedr.models import KedrError


class WaveBitsTests(unittest.TestCase):
    def test_wave_bits_are_not_reused(self) -> None:
        # SL/SR занимают 0x200/0x400, а не переиспользуют BL/BR (0x10/0x20).
        self.assertEqual(WAVE_BITS["FL"], 0x1)
        self.assertEqual(WAVE_BITS["FR"], 0x2)
        self.assertEqual(WAVE_BITS["FC"], 0x4)
        self.assertEqual(WAVE_BITS["LFE"], 0x8)
        self.assertEqual(WAVE_BITS["BL"], 0x10)
        self.assertEqual(WAVE_BITS["BR"], 0x20)
        self.assertEqual(WAVE_BITS["FLC"], 0x40)
        self.assertEqual(WAVE_BITS["FRC"], 0x80)
        self.assertEqual(WAVE_BITS["SL"], 0x200)
        self.assertEqual(WAVE_BITS["SR"], 0x400)

    def test_layout_masks(self) -> None:
        self.assertEqual(wave_mask("stereo"), "0x3")
        self.assertEqual(wave_mask("5.1(side)"), "0x60f")
        self.assertEqual(wave_mask("5.1"), "0x3f")
        self.assertEqual(wave_mask("5.0(side)"), "0x607")
        self.assertEqual(wave_mask("5.0"), "0x37")
        self.assertEqual(wave_mask("7.1"), "0x63f")

    def test_71_order(self) -> None:
        self.assertEqual(channel_order("7.1"), ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"])

    def test_71_mask_and_order_are_consistent(self) -> None:
        # Порядок и маска вместе: если перепутать WAVE_BITS и порядок, маска сойдётся случайно.
        self.assertEqual(channel_order("7.1"), ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"])
        self.assertEqual(wave_mask("7.1"), "0x63f")

    def test_unknown_layout_is_rejected(self) -> None:
        with self.assertRaises(KedrError):
            wave_mask("9.9")
        with self.assertRaises(KedrError):
            ffmpeg_layout("nope")


class DefaultLayoutTests(unittest.TestCase):
    def test_default_layout_values(self) -> None:
        self.assertEqual(default_layout(1), "mono")
        self.assertEqual(default_layout(2), "stereo")
        self.assertEqual(default_layout(5), "5.0(side)")
        self.assertEqual(default_layout(6), "5.1(side)")
        self.assertEqual(default_layout(8), "7.1")

    def test_default_layout_back(self) -> None:
        self.assertEqual(default_layout(5, "back"), "5.0")
        self.assertEqual(default_layout(6, "back"), "5.1")
        self.assertEqual(default_layout(2, "back"), "stereo")

    def test_default_layout_8_ignores_surround(self) -> None:
        self.assertEqual(default_layout(8, "side"), "7.1")
        self.assertEqual(default_layout(8, "back"), "7.1")

    def test_default_layout_unknown_channels(self) -> None:
        with self.assertRaises(KedrError):
            default_layout(3)


class SurroundVariantTests(unittest.TestCase):
    def test_surround_maps_51_and_50(self) -> None:
        self.assertEqual(surround_variant("5.1(side)", "back"), "5.1")
        self.assertEqual(surround_variant("5.1", "side"), "5.1(side)")
        self.assertEqual(surround_variant("5.0(side)", "back"), "5.0")
        self.assertEqual(surround_variant("5.0", "side"), "5.0(side)")

    def test_surround_noop_for_other_layouts(self) -> None:
        self.assertEqual(surround_variant("7.1", "side"), "7.1")
        self.assertEqual(surround_variant("7.1", "back"), "7.1")
        self.assertEqual(surround_variant("stereo", "back"), "stereo")


class ResolveLayoutTests(unittest.TestCase):
    def test_resolve_layout_handles_blank(self) -> None:
        self.assertEqual(resolve_layout(6, None, None), "5.1(side)")
        self.assertEqual(resolve_layout(6, "", ""), "5.1(side)")
        self.assertEqual(resolve_layout(6, " ", " "), "5.1(side)")
        self.assertEqual(resolve_layout(6, "5.1", " "), "5.1")

    def test_layout_flag_overrides_surround(self) -> None:
        self.assertEqual(resolve_layout(6, "5.1", "side"), "5.1")
        self.assertEqual(resolve_layout(6, "", "back"), "5.1")
        self.assertEqual(resolve_layout(6, "", "side"), "5.1(side)")


class ChannelMapTests(unittest.TestCase):
    def test_channel_map_is_identity_for_side_and_back(self) -> None:
        # side<->back не переставляет каналы: пары остаются identity.
        expected = [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (5, 5)]
        self.assertEqual(channel_map(6, "5.1(side)"), expected)
        self.assertEqual(channel_map(6, "5.1"), expected)
        self.assertEqual(channel_map(5, "5.0(side)"), [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)])

    def test_channelmap_filter_has_no_commas_in_map(self) -> None:
        text = channelmap_filter(6, "5.1(side)")
        self.assertIn("channelmap=", text)
        self.assertIn("channel_layout='5.1(side)'", text)
        self.assertIn("map=0-0|1-1|2-2|3-3|4-4|5-5", text)
        pairs = text.split("map=", 1)[1]
        self.assertNotIn(",", pairs)

    def test_channelmap_filter_back_uses_plain_name(self) -> None:
        self.assertIn("channel_layout='5.1'", channelmap_filter(6, "5.1"))
        self.assertIn("channel_layout='5.0'", channelmap_filter(5, "5.0"))


if __name__ == "__main__":
    unittest.main()
