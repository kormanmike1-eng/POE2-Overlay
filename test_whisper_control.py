import tempfile
import unittest
import wave
from pathlib import Path
from whisper_control import WhisperTail, is_incoming, make_chime, whisper_player, resolve_last

PREFIX = b'2026/12/05 12:34:56 1234567 abcd1234 [INFO Client 1234] '
INCOMING = PREFIX + b'@From Example: Hello!\r\n'
OUTGOING = PREFIX + b'@To Example: Hello!\r\n'

class WhisperTests(unittest.TestCase):
    def test_direction(self):
        self.assertTrue(is_incoming(INCOMING))
        self.assertTrue(is_incoming(PREFIX + '@From <Guild> Éxample: trade?'.encode()))
        self.assertFalse(is_incoming(OUTGOING))
        self.assertFalse(is_incoming(PREFIX + b'#Example: @From Other: hello'))
        self.assertFalse(is_incoming(PREFIX + b'@Example: no direction'))
        self.assertFalse(is_incoming(PREFIX + b': system notice'))

    def test_tail_only_new_complete_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'Client.txt'
            p.write_bytes(INCOMING)
            tail = WhisperTail()
            self.assertEqual(tail.poll(p), 0)
            with p.open('ab') as f:
                f.write(INCOMING[:40])
            self.assertEqual(tail.poll(p), 0)
            with p.open('ab') as f:
                f.write(INCOMING[40:] + OUTGOING + INCOMING)
            self.assertEqual(tail.poll(p), 2)
            self.assertEqual(tail.poll(p), 0)
            tail.reset()
            self.assertEqual(tail.poll(p), 0)

    def test_truncated_log_and_partial_at_attach(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'Client.txt'
            p.write_bytes(INCOMING * 4 + INCOMING[:40])
            tail = WhisperTail()
            self.assertEqual(tail.poll(p), 0)
            with p.open('ab') as f:
                f.write(INCOMING[40:] + INCOMING)
            self.assertEqual(tail.poll(p), 1)
            p.write_bytes(b'')
            self.assertEqual(tail.poll(p), 0)
            with p.open('ab') as f:
                f.write(INCOMING)
            self.assertEqual(tail.poll(p), 1)

    def test_last_player(self):
        self.assertEqual(whisper_player(INCOMING), 'Example')
        self.assertEqual(whisper_player(PREFIX + '@To <Guild> Éxample: hi'.encode()), 'Éxample')
        self.assertEqual(whisper_player(PREFIX + b'@Legacy: hi'), 'Legacy')
        self.assertIsNone(whisper_player(PREFIX + b'#Other: @From Example: hi'))
        self.assertEqual(resolve_last('/invite @last', 'Example'), '/invite Example')
        self.assertEqual(resolve_last('/hideout @last', 'Example'), '/hideout Example')
        self.assertEqual(resolve_last('@last Thank you!', 'Example'), '@Example Thank you!')
        self.assertEqual(resolve_last('/hideout', None), '/hideout')
        self.assertEqual(resolve_last('@lastly', None), '@lastly')
        with self.assertRaises(ValueError):
            resolve_last('/invite @last', None)

    def test_last_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'Client.txt'
            p.write_bytes(INCOMING)
            tail = WhisperTail()
            tail.poll(p)
            self.assertIsNone(tail.last_player)
            with p.open('ab') as f:
                f.write(INCOMING + PREFIX + b'@To <Guild> Other: hi\r\n')
            self.assertEqual(tail.poll(p), 1)
            self.assertEqual(tail.last_player, 'Other')
            p.write_bytes(b'')
            tail.poll(p)
            self.assertIsNone(tail.last_player)

    def test_builtin_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'chime.wav'
            make_chime(p)
            with wave.open(str(p), 'rb') as f:
                self.assertEqual(f.getnchannels(), 1)
                self.assertEqual(f.getsampwidth(), 2)
                self.assertGreater(f.getnframes(), 1000)
                self.assertLess(f.getnframes() / f.getframerate(), 1)

if __name__ == '__main__':
    unittest.main()
