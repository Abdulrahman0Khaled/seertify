#!/usr/bin/env python3
"""Isolated word-cloud worker; one JSON input and one JSON output on stdio."""
import base64
from io import BytesIO
import json
import sys
import hashlib
import arabic_reshaper
from bidi.algorithm import get_display
import numpy as np
from PIL import Image, features
from wordcloud import WordCloud
from generate_clouds import insights, silhouette, SHAPES, ROOT


def render(payload):
    weights, phrases = insights(str(payload.get('description') or '')[:16000])
    weights = dict(sorted(weights.items(), key=lambda item: item[1], reverse=True)[:5])
    if not weights:
        return {}
    seed = int(hashlib.sha256(str(payload.get('identity') or '').encode()).hexdigest()[:8],16)
    shape, name = SHAPES[seed % len(SHAPES)]
    mask = np.array(Image.fromarray(silhouette(shape)).resize((460,300),Image.Resampling.NEAREST))
    shaped = weights if features.check_feature('raqm') else {get_display(arabic_reshaper.reshape(word)):value for word,value in weights.items()}
    cloud = WordCloud(font_path=str(ROOT/'static/redesign/fonts/plex-arabic-semibold.ttf'),
                      mask=mask, background_color=None, mode='RGBA', scale=2,
                      max_words=5, max_font_size=90, min_font_size=24,
                      margin=10, prefer_horizontal=1, random_state=seed,
                      repeat=False, collocations=False, relative_scaling=.35)
    cloud.generate_from_frequencies(shaped)
    result = {'keywords':list(weights),'shape':name}
    for theme in ('light','dark'):
        palette = ['#087e8b','#0b3954','#315f79'] if theme=='light' else ['#bfd7ea','#78d1d9','#ecf6fc']
        def color(word, font_size, **_):
            return palette[0] if font_size >=48 else palette[int(hashlib.sha256(word.encode()).hexdigest()[:4],16)%len(palette)]
        cloud.recolor(color_func=color,random_state=seed)
        output=BytesIO()
        cloud.to_image().save(output,format='PNG',optimize=True)
        result[theme]='data:image/png;base64,'+base64.b64encode(output.getvalue()).decode('ascii')
    return result


if __name__=='__main__':
    print(json.dumps(render(json.loads(sys.stdin.read(100000))),ensure_ascii=False))
