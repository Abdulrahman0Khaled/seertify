#!/usr/bin/env python3
"""Build local, Arabic-safe masked word clouds for the Horizon pilot.

No user data or API access. Input is the pilot jobs.json; output is static PNG
assets plus generated jobs-data.js. All weighting is visual relevance, not a
claim about corpus frequency or candidate fit.
"""
import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path
import re
import unicodedata

import arabic_reshaper
from bidi.algorithm import get_display
from nltk.corpus import stopwords
import numpy as np
from PIL import Image, ImageDraw, features
from wordcloud import WordCloud, ImageColorGenerator

ROOT = Path(__file__).resolve().parents[2]
PHRASES = ['منصات بيانات', 'معالجة البيانات', 'فرق التحليل', 'لوحات معلومات',
           'مؤشرات', 'قرارات الأعمال', 'بيانات العمليات', 'تقارير دورية',
           'تحسين الأداء', 'تعلم آلي', 'فرق المنتج', 'حلول عملية']
DOMAIN_STOPWORDS = set('المساهمة التعاون بالتعاون صممت وظيفة الوظيفة وصف توضيحي توضيحية تجريبي تجريبية هذا هذه مثال يمثل فعليا فعلي إعداد معاينة تصميم تتطلب ضمن إلى من في على مع عن أن إن لا أو و هو هي'.split())
SHAPES = [('orbit', 'مدار'), ('horizon', 'أفق'), ('compass', 'بوصلة'), ('wave', 'موجة')]


def clean_text(text):
    text = unicodedata.normalize('NFKC', html.unescape(text)).lower().replace('’', "'")
    text = re.sub(r'<[^>]*>|https?://\S+|[\w.+-]+@[\w.-]+', ' ', text)
    # Only known standalone speaker labels: do not erase arbitrary colon content.
    text = re.sub(r'(?im)^\s*(?:speaker\s*\d*|المتحدث\s*\d*)\s*:\s*', '', text)
    text = re.sub(r'\([^)]*\)|\[[^]]*\]', ' ', text)
    text = re.sub(r'(?:هذا وصف|وصف توضيحي|هذه بيانات|وصف افتراضي).*', '', text)
    for source, target in {"don't":'do not',"can't":'cannot',"won't":'will not',"it's":'it is',"we're":'we are'}.items():
        text = text.replace(source, target)
    text = re.sub(r'[\u064b-\u065f\u0670\u0640]', '', text)
    return re.sub(r'[^\w\s+#]', ' ', text, flags=re.UNICODE)


def insights(text):
    cleaned = clean_text(text)
    # Install the small corpus explicitly; never silently download during builds.
    try:
        ignored = set(stopwords.words('arabic')) | set(stopwords.words('english')) | DOMAIN_STOPWORDS
    except LookupError as exc:
        raise SystemExit('Install NLTK corpus once: python -m nltk.downloader stopwords') from exc
    counts = Counter(word for word in cleaned.split() if len(word) > 2 and not word.isnumeric() and word not in ignored)
    if not counts:
        return {}, []
    phrases = [phrase for phrase in PHRASES if phrase in cleaned][:5]
    # Keep collocations intact; they are weighted for useful visual hierarchy.
    weights = {word: min(count, 3) + 1 for word, count in counts.most_common(24)}
    for index, phrase in enumerate(phrases):
        weights[phrase] = 8 - index * .7
    return weights, phrases


def silhouette(name, size=(760, 300)):
    image = Image.new('L', size, 255)
    draw = ImageDraw.Draw(image)
    if name == 'orbit':
        draw.ellipse((35, 22, 725, 278), fill=0)
    elif name == 'horizon':
        draw.polygon([(35,265),(35,130),(150,95),(245,115),(380,25),(505,90),(600,65),(725,130),(725,265)], fill=0)
    elif name == 'compass':
        draw.polygon([(380,15),(700,95),(735,150),(700,205),(380,285),(60,205),(25,150),(60,95)], fill=0)
    else:
        points = []
        for x in range(35, 726):
            y = 65 + 24*np.sin((x-35)/690*2*np.pi)
            points.append((x, int(y)))
        for x in range(725, 34, -1):
            y = 235 + 24*np.sin((x-35)/690*2*np.pi + .5)
            points.append((x, int(y)))
        draw.polygon(points, fill=0)
    return np.array(image)


def load_mask(path, size=(760,300)):
    # Composite alpha onto white before thresholding; transparent black is outside.
    source = Image.open(path).convert('RGBA')
    white = Image.new('RGBA', source.size, 'white')
    white.alpha_composite(source)
    grayscale = white.convert('L').resize(size, Image.Resampling.LANCZOS)
    mask = np.where(np.array(grayscale) >= 245, 255, 0).astype(np.uint8)
    if not np.any(mask == 0):
        raise ValueError('Mask has no non-white silhouette')
    return mask


def build(args):
    jobs = json.loads(args.jobs.read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    color_image = None
    if args.colors:
        color_image = np.array(Image.open(args.colors).convert('RGB').resize((460,300)))
    for index, job in enumerate(jobs):
        shape, name = SHAPES[index % len(SHAPES)]
        mask = load_mask(args.mask, size=(460,300)) if args.mask else np.array(Image.fromarray(silhouette(shape)).resize((460,300), Image.Resampling.NEAREST))
        weights, phrases = insights(job['description'])
        if not weights:
            job['cloud'] = None
            continue
        # Five high-value terms keep the emblem readable next to a title.
        weights = dict(sorted(weights.items(), key=lambda item: item[1], reverse=True)[:5])
        seed = int(hashlib.sha256(str(job['id']).encode()).hexdigest()[:8], 16)
        # Modern Pillow RAQM already shapes Arabic and resolves bidi; shaping twice
        # reverses the words. Fall back only on builds without RAQM.
        shaped = weights if features.check_feature('raqm') else {get_display(arabic_reshaper.reshape(word)): weight for word, weight in weights.items()}
        wc = WordCloud(font_path=str(args.font), mask=mask, background_color=None,
                       mode='RGBA', width=760, height=300, scale=2,
                       max_words=5, max_font_size=90, min_font_size=24,
                       margin=10, prefer_horizontal=1.0, random_state=seed,
                       collocations=False, repeat=False, relative_scaling=.35)
        wc.generate_from_frequencies(shaped)
        for theme in ['light','dark']:
            palette = ['#087e8b','#0b3954','#315f79'] if theme == 'light' else ['#bfd7ea','#78d1d9','#ecf6fc']
            def color(word, font_size, position, **kwargs):
                # Stable color mapping; most prominent phrase remains teal.
                return palette[0] if font_size >= 48 else palette[int(hashlib.sha256(word.encode()).hexdigest()[:4],16) % len(palette)]
            wc.recolor(color_func=ImageColorGenerator(color_image) if color_image is not None else color, random_state=seed)
            words = wc.to_image()
            # Pure transparency: the words themselves form the silhouette.
            words.save(args.output / f"job-{job['id']}-{theme}.png", optimize=True)
        job['cloud'] = {'shape':name if not args.mask else 'شكل مخصص','keywords':phrases,
                        'terms':list(weights),'placed':len(wc.layout_),
                        'light':f"clouds/job-{job['id']}-light.png",'dark':f"clouds/job-{job['id']}-dark.png"}
        print(f"Job {job['id']}: {name}, {len(wc.layout_)} distinct placements, seed {seed}")
    target = args.output.parent / 'jobs-data.js'
    target.write_text('// Generated by tools/design/generate_clouds.py; edit jobs.json.\nwindow.HORIZON_JOBS = '+json.dumps(jobs, ensure_ascii=False, separators=(',',':'))+';\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=Path, default=ROOT/'static/redesign/jobs.json')
    parser.add_argument('--output', type=Path, default=ROOT/'static/redesign/clouds')
    parser.add_argument('--font', type=Path, default=ROOT/'static/redesign/fonts/plex-arabic-semibold.ttf')
    parser.add_argument('--mask', type=Path, help='Optional arbitrary silhouette; near-white/transparent background is excluded')
    parser.add_argument('--colors', type=Path, help='Optional source image for ImageColorGenerator recoloring')
    build(parser.parse_args())
