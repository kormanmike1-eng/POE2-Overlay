import unittest
from item_upgrade import parse_item, compare, fits, KEYS

def ring(*stats):
    return 'Item Class: Rings\nRarity: Rare\nExample Ring\n--------\nRequires: Level 30\n--------\nItem Level: 50\n--------\n' + '\n'.join(stats)

class UpgradeTests(unittest.TestCase):
    def test_numeric_changes(self):
        old = parse_item(ring('+80 to maximum Life', '+35% to Cold Resistance', '+5 to Strength'))
        new = parse_item(ring('+110 to maximum Life', '+20% to Cold Resistance', '+12 to Dexterity'))
        rows = compare(old, new)
        self.assertIn(('+80 to maximum Life', '+110 to maximum Life', '+30'), rows)
        self.assertIn(('+35% to Cold Resistance', '+20% to Cold Resistance', '-15'), rows)
        self.assertIn(('+5 to Strength', '', 'Removed'), rows)
        self.assertIn(('', '+12 to Dexterity', 'Added'), rows)
        self.assertEqual(old['requirements'], ['Requires: Level 30'])
    def test_advanced_rolls_and_ranges(self):
        old = parse_item(ring('{ Prefix Modifier "Example" (Tier: 1) }', '+80(70-90) to maximum Life', 'Physical Damage: 10-20'))
        new = parse_item(ring('+100 to maximum Life', 'Physical Damage: 15-35'))
        self.assertIn(('+80 to maximum Life', '+100 to maximum Life', '+20'), compare(old, new))
        self.assertIn(('Physical Damage: 10-20', 'Physical Damage: 15-35', '+5 / +15'), compare(old, new))
    def test_slot_and_non_item(self):
        item = parse_item(ring('+10 to Strength'))
        self.assertTrue(fits('Ring 1', item))
        self.assertTrue(fits('Ring 2', item))
        self.assertFalse(fits('Helmet', item))
        with self.assertRaises(ValueError): parse_item('not an item')
        with self.assertRaises(ValueError): parse_item('Item Class: Currency\nRarity: Currency\nDivine Orb')
        self.assertIn('Ctrl+F', KEYS)
    def test_duplicate_mods_not_summed(self):
        old = parse_item(ring('+10 to Strength', '+20 to Strength'))
        new = parse_item(ring('+30 to Strength'))
        self.assertEqual(compare(old, new)[0][2], 'Changed (multiple lines)')

if __name__ == '__main__':
    unittest.main()
