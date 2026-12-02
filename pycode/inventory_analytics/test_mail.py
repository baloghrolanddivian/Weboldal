import tempfile
import unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

from inventory_analytics.mail import build_order_draft, open_order_draft


class OrderMailTests(unittest.TestCase):
    def test_draft_retains_unicode_and_html_and_opens_as_unsent(self):
        body = '<div style="background:#394552">Árvíztűrő termék – 12 db</div>'
        payload = build_order_draft('rendeles@example.invalid', 'Megrendelés – őű', body)
        message = BytesParser(policy=policy.default).parsebytes(payload)
        self.assertEqual(str(message['To']), 'rendeles@example.invalid')
        self.assertEqual(str(message['Subject']), 'Megrendelés – őű')
        self.assertEqual(message['X-Unsent'], '1')
        self.assertEqual(message.get_content_type(), 'text/html')
        self.assertEqual(message.get_content().strip(), body)
        self.assertIsNone(message['Bcc'])

    def test_header_injection_and_missing_inputs_are_rejected(self):
        for recipient, subject, body in (
            ('', 'Rendelés', '<p>Test</p>'),
            ('no-address', 'Rendelés', '<p>Test</p>'),
            ('test@example.invalid\r\nBcc: other@example.invalid', 'Rendelés', '<p>Test</p>'),
            ('test@example.invalid', 'Rendelés\nBcc: other@example.invalid', '<p>Test</p>'),
            ('test@example.invalid', '', '<p>Test</p>'),
            ('test@example.invalid', 'Rendelés', ''),
        ):
            with self.subTest(recipient=recipient, subject=subject):
                with self.assertRaises(ValueError):
                    build_order_draft(recipient, subject, body)

    def test_launch_passes_only_a_generated_draft_path_to_thunderbird(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with patch('inventory_analytics.mail.find_thunderbird', return_value=folder / 'thunderbird.exe'), \
                 patch('inventory_analytics.mail.subprocess.Popen') as launch:
                payload = build_order_draft('test@example.invalid', 'Rendelés', '<p>Test</p>')
                open_order_draft(payload, folder)
                args, kwargs = launch.call_args
                self.assertEqual(len(args[0]), 2)
                self.assertEqual(Path(args[0][1]).read_bytes(), payload)
                self.assertFalse(kwargs['shell'])


if __name__ == '__main__':
    unittest.main()
