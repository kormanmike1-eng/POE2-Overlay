import unittest
from decimal import Decimal
from weapon_dps import parse_weapon, KEYS

def weapon(*props):
    return 'Item Class: Bows\nRarity: Rare\nExample Bow\n--------\n' + '\n'.join(props) + '\n--------\nItem Level: 80\n--------\nAdds 100 to 200 Physical Damage\n'

class WeaponDPSTests(unittest.TestCase):
    def test_physical_and_elemental(self):
        result = parse_weapon(weapon('Physical Damage: 36-61', 'Elemental Damage: 27-36 (fire), 9-13 (cold), 5-82 (lightning)', 'Attacks per Second: 1.20', 'Critical Hit Chance: 5.00%'))
        self.assertEqual(result['dps']['Physical'], Decimal('58.2'))
        self.assertEqual(result['elemental'], Decimal('103.2'))
        self.assertEqual(result['total'], Decimal('161.4'))
    def test_separate_damage_and_thousands(self):
        result = parse_weapon(weapon('Physical Damage: 414-1,043 (augmented)', 'Lightning Damage: 1-50 (lightning)', 'Chaos Damage: 10-30', 'Attacks per Second: 2.00 (augmented)', 'Reload Time: 0.60 (augmented)'))
        self.assertEqual(result['dps']['Physical'], Decimal('1457'))
        self.assertEqual(result['total'], Decimal('1548'))
        self.assertEqual(result['reload'], Decimal('0.60'))
    def test_no_attack_speed_or_damage(self):
        for raw in (weapon('Physical Damage: 10-20'), weapon('Attacks per Second: 1.20'), 'not an item'):
            with self.assertRaises(ValueError): parse_weapon(raw)
    def test_duplicate_or_bad_range(self):
        with self.assertRaises(ValueError): parse_weapon(weapon('Fire Damage: 10-20', 'Elemental Damage: 10-20 (fire)', 'Attacks per Second: 1'))
        with self.assertRaises(ValueError): parse_weapon(weapon('Physical Damage: 20-10', 'Attacks per Second: 1'))
    def test_default_shortcut(self):
        self.assertIn('Ctrl+F', KEYS)

if __name__ == '__main__':
    unittest.main()
