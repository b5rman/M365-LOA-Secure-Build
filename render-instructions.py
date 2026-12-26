"""Build the offline colleague guide from the operating README.

Developed entirely by Bruno Vijverman.
"""
from pathlib import Path
import hashlib
import html
import json
import re
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent


def render():
    source = (ROOT / 'COLLEAGUE-README.md').read_text(encoding='utf-8-sig')
    if '<!-- review-' in source:
        raise ValueError('Resolve the release capability before rendering the guide')
    release = json.loads((ROOT / 'release-input.json').read_text(encoding='utf-8'))
    review = 'capabilities' in release
    menu = 'review_menu_version' in release
    if menu and (not review or type(release['review_menu_version']) is not int or release['review_menu_version'] != 1):
        raise ValueError('Unsupported review menu version')
    expected = {'Review queue': review, 'ConsultantReview.xlsx': review,
                'Start new assessment': menu, 'Continue an existing review': menu}
    for command in ('-ConsultantReviewRoot', '--validate-review', '--apply-review'):
        expected[command] = review and not menu
    if any(source.count(marker) != count for marker, count in expected.items()):
        raise ValueError('Operating guide disagrees with verified runtime')
    md = MarkdownIt('commonmark', {'html': False}).enable('table')
    tokens = md.parse(source)
    headings = []
    used = set()
    for i, token in enumerate(tokens):
        if token.type == 'heading_open':
            label = tokens[i + 1].content
            slug = re.sub(r'[^\w\- ]', '', label.lower()).replace(' ', '-')
            original = slug
            n = 1
            while slug in used:
                slug = f'{original}-{n}'
                n += 1
            used.add(slug)
            token.attrSet('id', slug)
            if token.tag == 'h2':
                headings.append((i, slug, label))
    assert tokens[0].tag == 'h1'
    title = tokens[1].content
    first_section = headings[0][0]
    pieces = ['<section class="card intro" id="overview" aria-label="Before you start">']
    pieces.append(md.renderer.render(tokens[3:first_section], md.options, {}))
    pieces.append('</section>')
    nav = ['<a class="tab-btn active" href="#overview" aria-current="location">Overview</a>']
    labels = ['Prerequisites', 'App registration', 'Power BI access', 'Certificate', 'Run audit', 'Reports']
    targets = ['prerequisites', 'customer-app-registration', 'required-enable-power-bi-admin-api-access',
               'required-import-the-customer-certificate-before-running-an-audit', 'run', 'open-the-reports']
    if menu:
        labels[4:6] = ['Run assessment', 'Consultant review', 'Customer reports']
        targets.insert(5, 'consultant-review')
    if labels[-1] == 'Licence':
        targets.append('licence-key-required')
    if [slug for _, slug, _ in headings] != targets or len(labels) != len(targets):
        raise ValueError('Operating guide navigation changed')
    for position, (start, slug, label) in enumerate(headings):
        stop = headings[position + 1][0] if position + 1 < len(headings) else len(tokens)
        pieces.append(f'<section class="card guide-section" aria-labelledby="{slug}">')
        pieces.append(f'<div class="section-step" aria-hidden="true">STEP {position + 1:02d}</div>')
        section = md.renderer.render(tokens[start:stop], md.options, {})
        table_label = 'Review results and next steps' if slug == ('consultant-review' if menu else 'open-the-reports') else 'Common audit parameters'
        pieces.append(section.replace('<table>', f'<div class="table-wrap" role="region" aria-label="{table_label}" tabindex="0"><table>'))
        pieces.append('</section>')
        nav.append(f'<a class="tab-btn" href="#{slug}">{html.escape(labels[position])}</a>')
    content = ''.join(pieces)
    # Wrap code for selectable commands, local copy controls, and horizontal overflow.
    def code_block(match):
        language, body = match.groups()
        is_command = language == 'powershell'
        label = 'PowerShell 7' if is_command else 'Example'
        button = '<button class="copy-btn" type="button">Copy commands</button>' if is_command else ''
        return (f'<div class="code-block"><div class="code-toolbar"><span>{label}</span>{button}</div>'
                f'<pre tabindex="0"><code class="language-{html.escape(language)}">{body}</code></pre></div>')
    content = re.sub(r'<pre><code class="language-([^"]+)">([\s\S]*?)</code></pre>', code_block, content)
    content = content.replace('</table>', '</table></div>')
    # Reuse the heatmap's actual design tokens and embedded brand asset.
    heatmap = (ROOT / 'runtime-source/postprocess/M365-Heatmap.ps1').read_text(encoding='utf-8-sig')
    dark = re.search(r':root\{[\s\S]*?\n\}', heatmap).group()
    light = re.search(r':root\[data-theme="light"\]\{[\s\S]*?\n\}', heatmap).group()
    logo = re.search(r'<img\s+src="(data:image/[^"]+)"\s+alt="EASI"', heatmap).group(1)
    values = {
        'SUMMARY': ('Start an assessment, check any private questions and share the three customer reports.'
                    if review else 'Set up the customer, run the audit and review the findings before sharing the reports.'),
        'REPORT_LABEL': 'Reports and optional review' if review and not menu else 'Customer reports',
        'TITLE': html.escape(title),
        'THEME_TOKENS': dark + '\n' + light,
        'FONTS': (ROOT / 'instructions-fonts.css').read_text(encoding='utf-8'),
        'LOGO': logo,
        'NAVIGATION': ''.join(nav),
        'CONTENT': content,
        'README_SHA256': hashlib.sha256(source.encode()).hexdigest(),
    }
    document = (ROOT / 'instructions-template.html').read_text(encoding='utf-8')
    for name, value in values.items():
        document = document.replace('{{' + name + '}}', value)
    assert not re.search(r'\{\{[A-Z_]+\}\}', document), 'Unresolved template token'
    target = ROOT / 'INSTRUCTIONS.html'
    target.write_text(document, encoding='utf-8', newline='\n')
    print(f'HTML guide: {len(headings)} sections, {content.count("Copy commands")} command blocks, {target.stat().st_size} bytes')
    return target


if __name__ == '__main__':
    render()
