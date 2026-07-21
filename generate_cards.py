import asyncio
import hashlib
import html
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd
from playwright.async_api import async_playwright


THEMES = {
    'youtube': ('#ff3838', '#7b0000', 'rgba(255,56,56,.28)', '&#9654;'),
    'instagram': ('#ff2fa3', '#ff8a35', 'rgba(255,47,163,.28)', '&#9679;'),
    'x': ('#2fa7ff', '#0b2b4d', 'rgba(47,167,255,.28)', 'X'),
    'twitter': ('#2fa7ff', '#0b2b4d', 'rgba(47,167,255,.28)', 'X'),
    'facebook': ('#2f83ff', '#082a66', 'rgba(47,131,255,.28)', 'f'),
    'tiktok': ('#ff2f99', '#00f0ff', 'rgba(255,47,153,.28)', '&#9834;'),
    'linkedin': ('#2d9cff', '#0b2d57', 'rgba(45,156,255,.28)', 'in'),
}

BASE = Path(__file__).parent

BADGE_RANKINGS = [
    (0.03, 'GOAT CREATOR'),
    (0.10, 'ELITE CREATOR'),
    (0.30, 'TOP VOICE'),
    (0.75, 'RISING AUTHORITY'),
    (1.50, 'BREAKOUT CREATOR'),
    (3.00, 'ESTABLISHED CREATOR'),
    (5.00, 'STRONG CREATOR'),
    (10.00, 'GROWING CREATOR'),
    (20.00, 'EMERGING CREATOR'),
    (35.00, 'DEVELOPING CREATOR'),
    (50.00, 'EARLY CREATOR'),
]

BADGE_BODY = {
    'GOAT CREATOR': 'Ranked at the very top of global creator influence',
    'ELITE CREATOR': 'Exceptional creator influence and audience performance',
    'TOP VOICE': 'Recognised as a leading voice in this category',
    'RISING AUTHORITY': 'Building significant authority and audience recognition',
    'BREAKOUT CREATOR': 'Breaking out with strong momentum and creator reach',
    'ESTABLISHED CREATOR': 'Established creator presence with proven audience strength',
    'STRONG CREATOR': 'Strong creator performance and category relevance',
    'GROWING CREATOR': 'Growing audience influence and creator momentum',
    'EMERGING CREATOR': 'Emerging creator presence with developing reach',
    'DEVELOPING CREATOR': 'Developing creator visibility and audience traction',
    'EARLY CREATOR': 'Early creator stage with room to grow',
    'NEW CREATOR': 'New creator profile starting to build audience reach',
}


def safe(v):
    if pd.isna(v):
        return ''
    return html.escape(str(v).strip())


def slug(s):
    return re.sub(r'[^a-zA-Z0-9_-]+', '_', str(s).strip('@ ').lower()) or 'creator'


def filename_rank_part(row):
    rank = first_value(row, 'viral_rank_display', 'Viral rank display', 'viral_rank', 'Viral rank', 'VIRAL_RANK')
    rank = str(rank or '').strip().replace('#', '')
    rank = re.sub(r'\.0$', '', rank)
    rank_slug = slug(rank)
    return rank_slug if rank_slug != 'creator' else 'rank_na'


def output_card_path(output, row, fallback_index):
    platform = canonical_platform(row) or first_value(row, 'platform', 'Platform') or 'platform'
    creator = first_value(row, 'creator_name', 'account_name', 'Account name', 'handle', 'account_handle')
    return output / f'{filename_rank_part(row)}_{slug(creator or fallback_index)}_{slug(platform)}.png'


def img_tag(url):
    url = str(url).strip() if not pd.isna(url) else ''
    if not url:
        return '<div class="profile-fallback">V</div>'
    if not re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', url):
        url = (BASE / url).resolve().as_uri()
    return f'<img src="{html.escape(url)}" onerror="this.dataset.failed=\'true\';this.style.display=\'none\'" />'


def banner_tag(url):
    url = str(url).strip() if not pd.isna(url) else ''
    if url.lower() in ['no', 'none', 'nan', '0']:
        url = ''
    if url and not re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', url):
        url = (BASE / url).resolve().as_uri()
    return f'<img src="{html.escape(url)}" onerror="this.dataset.failed=\'true\';this.style.display=\'none\'" />' if url else ''


def strip_hash(v):
    return safe(v).lstrip('#')


def first_value(row, *names):
    for name in names:
        if name in row.index and not pd.isna(row.get(name)):
            value = str(row.get(name)).strip()
            if value:
                return value
    return ''


def canonical_platform(row):
    platform = first_value(row, 'platform', 'Platform', 'PLATFORM').lower()
    url = first_value(row, 'url', 'URL').lower()
    text = f'{platform} {url}'
    if 'tiktok.com' in text or platform in ['tiktok', 'tik tok']:
        return 'tiktok'
    if 'twitter.com' in text or 'x.com' in text or platform in ['x', 'twitter', 'x / twitter']:
        return 'twitter'
    if 'linkedin.com' in text or platform in ['linkedin', 'linkdin']:
        return 'linkedin'
    if 'instagram.com' in text or platform == 'instagram':
        return 'instagram'
    if 'facebook.com' in text or platform == 'facebook':
        return 'facebook'
    if 'youtube.com' in text or 'youtu.be' in text or platform == 'youtube':
        return 'youtube'
    return platform


def is_real_value(value):
    if pd.isna(value):
        return False
    text = str(value).strip()
    return bool(text) and text.lower() not in ['0', '0.0', 'nan', 'none', 'no', 'n/a']


def metric_percent(v):
    if pd.isna(v):
        return ''
    text = str(v).strip()
    if not text or text.endswith('%'):
        return text
    return f'{text}%'


def youtube_metric_percent(v):
    if pd.isna(v):
        return ''
    text = str(v).strip()
    if not text:
        return ''
    if text.endswith('%'):
        return text
    try:
        value = float(text.replace(',', ''))
    except ValueError:
        return f'{text}%'
    if abs(value) <= 2:
        value *= 100
    return f'{value:.2f}'.rstrip('0').rstrip('.') + '%'


def youtube_audience_count(v):
    if pd.isna(v):
        return ''
    text = str(v).strip()
    if not text:
        return ''
    try:
        value = float(text.replace(',', ''))
    except ValueError:
        return text
    if value.is_integer():
        return f'{int(value):,}'
    return text


def youtube_rank_count(v):
    if pd.isna(v):
        return ''
    text = str(v).strip()
    if not text:
        return ''
    try:
        value = float(text.replace(',', '').replace('#', ''))
    except ValueError:
        return text
    if value.is_integer():
        return f'{int(value):,}'
    return text


def platform_count(v, prefix_hash=False):
    if pd.isna(v):
        return ''
    text = str(v).strip()
    if not text:
        return ''
    cleaned = text.replace(',', '').replace('#', '')
    try:
        value = float(cleaned)
    except ValueError:
        return text
    if value.is_integer():
        number = f'{int(value):,}'
        return f'#{number}' if prefix_hash and text.startswith('#') else number
    return text


def percent_number(v):
    text = metric_percent(v).replace('%', '').strip()
    try:
        return float(text)
    except ValueError:
        return None


def automatic_badge(top_percent):
    value = percent_number(top_percent)
    if value is None:
        title = 'NEW CREATOR'
        return (title, 'Top % not available', BADGE_BODY[title])
    for threshold, title in BADGE_RANKINGS:
        if value <= threshold:
            return (title, f'Top {metric_percent(top_percent)} Worldwide', BADGE_BODY[title])
    title = 'NEW CREATOR'
    return (title, f'Top {metric_percent(top_percent)} Worldwide', BADGE_BODY[title])


def linkedin_badge(top_percent):
    return automatic_badge(top_percent)


def instagram_badge(top_percent):
    return automatic_badge(top_percent)


def facebook_badge(top_percent):
    return automatic_badge(top_percent)


def social_badge(top_percent):
    return automatic_badge(top_percent)


def youtube_badge(top_percent):
    return automatic_badge(top_percent)[0]


def badge_style_class(title):
    return slug(title).replace('_', '-')


def normalized_row(row):
    values = row.copy()
    values['platform'] = first_value(row, 'platform', 'Platform', 'PLATFORM')
    values['creator_name'] = first_value(row, 'creator_name', 'account_name', 'Account name', 'ACCOUNT_NAME')
    values['handle'] = first_value(row, 'handle', 'account_handle', 'Account handle', 'ACCOUNT_HANDLE')
    values['category_1'] = first_value(row, 'category_1', 'Category 1', 'CATEGORY_1')
    values['category_2'] = first_value(row, 'category_2', 'Category 2', 'CATEGORY_2')
    values['category_3'] = first_value(row, 'category_3', 'Category 3', 'CATEGORY_3')
    values['followers'] = first_value(row, 'followers_display', 'Followers display', 'followers', 'subscribers', 'Subscribe', 'FOLLOWERS')
    top_percent_source = first_value(row, 'top_percentage_display', 'Top percentage display', 'top_percent', 'top_percentage', 'Top percentage', 'TOP_PERCENTAGE')
    values['top_percent'] = metric_percent(top_percent_source)
    values['viral_rank'] = first_value(row, 'viral_rank_display', 'Viral rank display', 'viral_rank', 'Viral rank', 'VIRAL_RANK')
    values['profile_image_url'] = first_value(row, 'profile_image_url', 'Profile URL', 'PROFILE_IMAGE_URL')
    values['banner_image_url'] = first_value(row, 'banner_image_url', 'Banner URL', 'BANNER_IMAGE_URL')
    values['profile_image_file'] = first_value(row, 'profile_image_file', 'Profile image file', 'PROFILE_IMAGE_FILE')
    values['banner_image_file'] = first_value(row, 'banner_image_file', 'Banner image file', 'BANNER_IMAGE_FILE')
    values['badge_title'] = first_value(row, 'badge', 'creator_badge', 'Creator badge', 'auto_badge', 'AUTO_BADGE')
    values['badge_description'] = first_value(row, 'badge_description', 'Badge description')
    values['ai_insight_body'] = first_value(row, 'ai_insight_body', 'ai_insight', 'AI_INSIGHT')
    values['ai_insight_title'] = first_value(row, 'ai_insight_title')
    values['hashtag_1'] = first_value(row, 'hashtag_1', 'HASHTAG_1')
    values['hashtag_2'] = first_value(row, 'hashtag_2', 'HASHTAG_2')
    values['hashtag_3'] = first_value(row, 'hashtag_3', 'HASHTAG_3')
    platform = canonical_platform(values)
    values['platform'] = platform
    if platform == 'youtube':
        values['followers'] = youtube_audience_count(values['followers'])
        values['viral_rank'] = youtube_rank_count(values['viral_rank'])
        values['top_percent'] = youtube_metric_percent(top_percent_source)
        values['badge_title'] = youtube_badge(values['top_percent'])
        values['badge_description'] = f'TOP {values["top_percent"]} WORLDWIDE'
    if platform in ['twitter', 'tiktok']:
        values['followers'] = platform_count(values['followers'])
        values['viral_rank'] = platform_count(values['viral_rank'])
        badge_title, badge_line_one, badge_line_two = social_badge(values['top_percent'])
        values['badge_title'] = badge_title
        values['badge_description'] = badge_line_one
        values['badge_body'] = badge_line_two
        values['badge_icon_class'] = 'leadership'
        values['badge_style_class'] = badge_style_class(values['badge_title'])
    if platform in ['linkedin', 'instagram', 'facebook']:
        if platform == 'instagram':
            badge_title, badge_line_one, badge_line_two = instagram_badge(values['top_percent'])
        elif platform == 'facebook':
            badge_title, badge_line_one, badge_line_two = facebook_badge(values['top_percent'])
        else:
            badge_title, badge_line_one, badge_line_two = linkedin_badge(values['top_percent'])
        values['badge_title'] = badge_title
        values['badge_description'] = badge_line_one
        values['badge_body'] = badge_line_two
        values['badge_icon_class'] = 'microphone' if values['badge_title'].upper() == 'TOP VOICE' else 'leadership'
        values['badge_style_class'] = badge_style_class(values['badge_title'])
    return values


def render(row):
    row = normalized_row(row)
    platform_key = canonical_platform(row)
    if platform_key == 'linkedin':
        template_name = 'linkedin_template.html'
        style_name = 'linkedin_style.css'
    elif platform_key == 'instagram':
        template_name = 'instagram_template.html'
        style_name = 'instagram_style.css'
    elif platform_key == 'facebook':
        template_name = 'facebook_template.html'
        style_name = 'facebook_style.css'
    elif platform_key == 'twitter':
        template_name = 'twitter_template.html'
        style_name = 'twitter_style.css'
    elif platform_key == 'tiktok':
        template_name = 'tiktok_template.html'
        style_name = 'tiktok_style.css'
    elif platform_key == 'youtube':
        template_name = 'youtube_square_template.html'
        style_name = 'youtube_square_style.css'
    else:
        template_name = 'template.html'
        style_name = 'style.css'
    template = (BASE / template_name).read_text(encoding='utf-8')
    primary, secondary, glow, icon = THEMES.get(platform_key, THEMES['youtube'])
    audience_label = 'Subscribers' if platform_key == 'youtube' else 'Followers'
    values = {k: safe(row.get(k, '')) for k in row.index}
    values.update({
        'primary': primary,
        'secondary': secondary,
        'glow_soft': glow,
        'style_href': html.escape((BASE / style_name).resolve().as_uri()),
        'logo_src': html.escape((BASE / 'assets' / 'viralizer_logo.png').resolve().as_uri()),
        'platform_icon': icon,
        'audience_label': audience_label,
        'profile_img': img_tag(row.get('profile_image_url', '')),
        'banner_img': banner_tag(row.get('banner_image_url', '')),
        'profile_label': safe(row.get('profile_label', '')),
        'badge_title': safe(row.get('badge_title', 'Creator Badge')) or 'Creator Badge',
        'badge_description': safe(row.get('badge_description', '')),
        'badge_body': safe(row.get('badge_body', '')),
        'badge_icon_class': safe(row.get('badge_icon_class', 'leadership')),
        'badge_style_class': safe(row.get('badge_style_class', 'emerging-creator')),
        'hashtag_1': strip_hash(row.get('hashtag_1', '')),
        'hashtag_2': strip_hash(row.get('hashtag_2', '')),
        'hashtag_3': strip_hash(row.get('hashtag_3', '')),
    })
    for k, v in values.items():
        template = template.replace('{{' + k + '}}', v)
    return template


def uses_native_square(row):
    return canonical_platform(row) in ['youtube', 'linkedin', 'instagram', 'facebook', 'twitter', 'tiktok']


def is_remote_cacheable_image(url):
    text = str(url).strip() if not pd.isna(url) else ''
    return text.startswith('http') and (
        'instagram.' in text or
        'cdninstagram.com' in text or
        'scontent-' in text or
        'fbcdn.net' in text or
        'facebook.' in text or
        'fbsbx.com' in text or
        'licdn.com' in text or
        'linkedin.com' in text or
        'googleusercontent.com' in text or
        'ytimg.com' in text or
        'pbs.twimg.com' in text or
        'twimg.com' in text or
        'tiktok-img' in text or
        'tiktokcdn.com' in text
    )


def is_truncated_url(url):
    text = str(url).strip() if not pd.isna(url) else ''
    return text.startswith('http') and '...' in text


def is_likely_image_bytes(body):
    return (
        body.startswith(b'\xff\xd8\xff') or
        body.startswith(b'\x89PNG\r\n\x1a\n') or
        body.startswith(b'GIF87a') or
        body.startswith(b'GIF89a') or
        body.startswith(b'RIFF') and body[8:12] == b'WEBP'
    )


def is_likely_image_file(path):
    try:
        return is_likely_image_bytes(path.read_bytes()[:16])
    except OSError:
        return False


def existing_asset_path(value):
    text = str(value).strip() if not pd.isna(value) else ''
    if not is_real_value(text):
        return ''
    path = Path(text)
    if not path.is_absolute():
        path = BASE / path
    if path.exists() and path.is_file():
        return Path(text).as_posix()
    return ''


async def recover_og_image_url(cache_page, page_url, label):
    page_url = str(page_url).strip() if not pd.isna(page_url) else ''
    if not page_url.startswith('http'):
        return ''
    try:
        await cache_page.goto(page_url, wait_until='domcontentloaded', timeout=30000)
        image_url = await cache_page.evaluate(
            "() => document.querySelector('meta[property=\"og:image\"]')?.content || ''"
        )
        return str(image_url).strip()
    except Exception as exc:
        print(f'warning: could not recover {label} image from page: {exc}')
    return ''


async def cache_platform_image(cache_page, url, cache_dir, prefix):
    url = str(url).strip() if not pd.isna(url) else ''
    if not is_remote_cacheable_image(url):
        return url
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
    path = cache_dir / f'{prefix}_{digest}.jpg'
    if path.exists() and path.stat().st_size > 0 and is_likely_image_file(path):
        return path.relative_to(BASE).as_posix()
    if path.exists():
        path.unlink()
    try:
        response = await cache_page.goto(url, wait_until='networkidle', timeout=30000)
        if response and response.ok:
            content_type = response.headers.get('content-type', '')
            body = await response.body()
            if body and content_type.startswith('image/') and is_likely_image_bytes(body[:16]):
                path.write_bytes(body)
                return path.relative_to(BASE).as_posix()
    except Exception as exc:
        print(f'warning: could not cache platform image {prefix}: {exc}')
    try:
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
        if body and is_likely_image_bytes(body[:16]):
            path.write_bytes(body)
            return path.relative_to(BASE).as_posix()
    except Exception as exc:
        print(f'warning: could not cache platform image {prefix} with fallback: {exc}')
    return ''


async def prepare_row_assets(row, cache_page, cache_dir):
    row = row.copy()
    platform = canonical_platform(row)
    row['platform'] = platform
    if platform not in ['youtube', 'linkedin', 'instagram', 'facebook', 'twitter', 'tiktok']:
        return row
    profile_url = first_value(row, 'profile_image_url', 'Profile URL', 'PROFILE_IMAGE_URL')
    banner_url = first_value(row, 'banner_image_url', 'Banner URL', 'BANNER_IMAGE_URL')
    profile_file = existing_asset_path(first_value(row, 'profile_image_file', 'Profile image file', 'PROFILE_IMAGE_FILE'))
    banner_file = existing_asset_path(first_value(row, 'banner_image_file', 'Banner image file', 'BANNER_IMAGE_FILE'))
    if platform == 'instagram' and is_truncated_url(profile_url):
        recovered_profile_url = await recover_og_image_url(cache_page, first_value(row, 'url', 'URL'), 'Instagram profile')
        if recovered_profile_url:
            profile_url = recovered_profile_url
    if platform == 'facebook' and 'facebook.com/photo' in banner_url:
        recovered_banner_url = await recover_og_image_url(cache_page, banner_url, 'Facebook banner')
        if recovered_banner_url:
            banner_url = recovered_banner_url
    cached_profile = await cache_platform_image(cache_page, profile_url, cache_dir, 'profile')
    cached_banner = await cache_platform_image(cache_page, banner_url, cache_dir, 'banner')
    profile_asset = cached_profile or profile_file
    if not profile_asset and is_real_value(profile_url) and not is_truncated_url(profile_url):
        profile_asset = profile_url
    banner_asset = cached_banner or banner_file
    if not banner_asset and is_real_value(banner_url) and not is_truncated_url(banner_url):
        banner_asset = banner_url
    if platform == 'facebook' and not is_real_value(banner_asset) and is_real_value(profile_asset):
        banner_asset = profile_asset
    row['profile_image_url'] = profile_asset
    row['banner_image_url'] = banner_asset
    return row


async def main(input_file, output_dir):
    input_path = Path(input_file)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if input_path.suffix.lower() in ['.xlsx', '.xls']:
        book = pd.ExcelFile(input_path)
        if 'Codex_Ready' in book.sheet_names:
            sheet_name = 'Codex_Ready'
        elif 'youtube' in input_path.stem.lower() and 'Source Data' in book.sheet_names:
            sheet_name = 'Source Data'
        else:
            sheet_name = 'Codex Export'
        df = pd.read_excel(input_path, sheet_name=sheet_name)
        if sheet_name != 'Source Data' and 'Source Data' in book.sheet_names:
            source = pd.read_excel(input_path, sheet_name='Source Data')
            source_map = {
                'hashtag_1': 'hashtag_1',
                'hashtag_2': 'hashtag_2',
                'hashtag_3': 'hashtag_3',
                'creator_badge': 'Creator badge',
                'badge_description': 'Badge description',
            }
            for target, source_col in source_map.items():
                if target in df.columns and source_col in source.columns:
                    df[target] = df[target].where(df[target].notna(), source[source_col])
    else:
        df = pd.read_csv(input_path)

    if 'output_filename' in df.columns:
        df = df[df['output_filename'].apply(is_real_value)]
    df = df[df.apply(lambda row: is_real_value(first_value(row, 'creator_name', 'account_name', 'Account name', 'ACCOUNT_NAME')), axis=1)]

    temp = output / '_temp_html'
    temp.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1080, "height": 1080}, device_scale_factor=1)
        cache_page = await browser.new_page()
        image_cache = BASE / 'assets' / 'platform_image_cache'
        seen_paths = {}
        for i, row in df.iterrows():
            row = await prepare_row_assets(row, cache_page, image_cache)
            html_file = temp / f'card_{i}.html'
            html_file.write_text(render(row), encoding='utf-8')
            await page.goto(html_file.resolve().as_uri(), wait_until='networkidle')
            try:
                await page.wait_for_function('''
                    () => Array.from(document.images).every((img) => img.dataset.failed === 'true' || (img.complete && img.naturalWidth > 0))
                ''', timeout=20000)
            except Exception:
                print('warning: one or more remote images did not fully load before screenshot')
            if not uses_native_square(row):
                await page.add_style_tag(content='''
                    html, body { width: 1080px !important; height: 1080px !important; overflow: hidden !important; }
                    body { display: grid !important; place-items: start center !important; background: #000 !important; }
                    .card { transform: scale(0.703125); transform-origin: top center; }
                ''')
            path = output_card_path(output, row, i)
            path_key = path.name.lower()
            seen_paths[path_key] = seen_paths.get(path_key, 0) + 1
            if seen_paths[path_key] > 1:
                path = path.with_name(f'{path.stem}_{seen_paths[path_key]}{path.suffix}')
            await page.screenshot(path=str(path), full_page=False)
            print('saved', path)
        await browser.close()


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('Usage: python generate_cards.py input.xlsx output_folder')
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
