from app.pipeline.sanitize import sanitize_html


def test_page_text_that_looks_like_an_attribute_is_unchanged():
    html = '<p class="a">Pay online = save 10%</p><img alt="Order online = now" src="https://x.test/a.png">'
    assert sanitize_html(html) == html


def test_event_handlers_are_removed_in_every_spelling():
    cleaned = sanitize_html("""<img src="x" onerror="a()"><svg/onload=b()><a href="#"onclick='c()'>x</a>""")
    assert "onerror" not in cleaned and "onload" not in cleaned and "onclick" not in cleaned


def test_script_urls_are_neutralised_even_when_obfuscated():
    cleaned = sanitize_html('<a href="java&#10;script:a()">x</a><form action=" JavaScript:b()"></form>')
    assert "script:" not in cleaned.lower()


def test_scripts_and_frames_are_removed_but_widgets_stay():
    frame = '<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/abc#e30" title="Cart"></iframe>'
    cleaned = sanitize_html(f'<script>a()</script><iframe src="https://x.test"></iframe>{frame}')
    assert cleaned == frame
