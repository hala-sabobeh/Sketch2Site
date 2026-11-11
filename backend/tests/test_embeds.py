from app.pipeline.layout_to_html import map_query, render_html, youtube_id
from app.pipeline.sanitize import sanitize_html
from app.schemas import LayoutNode


def _published(**node) -> str:
    tree = LayoutNode(id="page", type="page", children=[LayoutNode(id="n", **node)])
    return sanitize_html(render_html(tree, "clean"))


def test_youtube_links_in_every_common_form_give_the_video_id():
    for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=3",
                 "youtube.com/shorts/dQw4w9WgXcQ", "https://m.youtube.com/watch?feature=x&v=dQw4w9WgXcQ"):
        assert youtube_id(link) == "dQw4w9WgXcQ"
    assert youtube_id("Restaurants") is None and youtube_id("https://vimeo.com/123") is None


def test_video_with_a_youtube_link_plays_on_the_published_page():
    html = _published(type="video", text="https://youtu.be/dQw4w9WgXcQ")
    assert 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"' in html
    assert "<svg" not in html.split('data-id="n"')[1][:200]


def test_map_with_an_address_shows_that_place():
    html = _published(type="map", text="Rainbow St, Amman")
    assert 'src="https://maps.google.com/maps?q=Rainbow+St%2C+Amman&amp;output=embed"' in html
    assert 'title="Map: Rainbow St, Amman"' in html


def test_arabic_address_is_kept_safely():
    html = _published(type="map", text='شارع الرينبو، عمّان "><script>')
    assert "maps.google.com/maps?q=" in html and "<script>" not in html


def test_empty_or_generic_text_keeps_the_placeholder():
    assert map_query("Map") is None and map_query("موقعنا") is None
    assert "<iframe" not in _published(type="map", text="")
    assert "<iframe" not in _published(type="video", text="Our story")


def test_other_frames_are_still_removed():
    fake = ('<iframe sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox '
            'allow-presentation" src="https://evil.test/embed/dQw4w9WgXcQ" title="x" loading="lazy" '
            'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>')
    assert "<iframe" not in sanitize_html(fake)
