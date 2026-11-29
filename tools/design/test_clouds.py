"""Run in the optional design venv: python -m unittest discover -s tools/design."""
import tempfile
from pathlib import Path
import unittest
import numpy as np
from PIL import Image
from generate_clouds import clean_text, insights, load_mask, silhouette


class CloudPipelineTests(unittest.TestCase):
    def test_text_keeps_colon_content_and_important_arabic(self):
        text = clean_text("Speaker 1: Don't [noise] ignore Python: معالجة البيانات (aside)")
        self.assertIn('do not', text)
        self.assertIn('python', text)
        self.assertIn('معالجة البيانات', text)
        self.assertNotIn('noise', text)
        self.assertNotIn('aside', text)

    def test_transparent_black_and_near_white_are_outside(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'mask.png'
            image = Image.new('RGBA',(3,1))
            image.putdata([(0,0,0,0),(250,250,250,255),(0,0,0,255)])
            image.save(path)
            self.assertEqual(load_mask(path,size=(3,1)).tolist(),[[255,255,0]])

    def test_empty_and_noisy_description(self):
        self.assertEqual(insights('في على من هذا وصف توضيحي لا يمثل إعلاناً.'), ({}, []))
        weights, phrases = insights('بناء منصات بيانات ومعالجة البيانات. هذا وصف تجريبي لا يمثل إعلاناً فعلياً.')
        self.assertIn('منصات بيانات', phrases)
        self.assertNotIn('تجريبي', weights)
        self.assertNotIn('إعلانا', weights)

    def test_silhouettes_are_distinct_and_keep_white_margins(self):
        masks = [silhouette(name) for name in ['orbit','horizon','compass','wave']]
        self.assertEqual(len({mask.tobytes() for mask in masks}),4)
        for mask in masks:
            self.assertEqual(set(np.unique(mask)),{0,255})
            self.assertTrue(np.all(mask[0] == 255))
            self.assertTrue(np.all(mask[:,0] == 255))
