from __future__ import annotations

from app.schemas import LayoutNode, PageStyle

ELEMENT_TYPES = ("navbar, sidebar, footer, section, card, form, group, heading, paragraph, button, "
                 "link, logo, image, input, divider, list, quote, video, map")
STYLE_HELP = (
    'style keys: bg and color (hex like "#ff69b4" or a CSS color name like "pink"), '
    "radius (none|sm|md|lg|full), size (sm|md|lg|xl), align (left|center|right), "
    "weight (normal|bold), border (none|thin|thick), shadow (none|sm|lg), padding (sm|md|lg)"
)


def outline(tree: LayoutNode, focus: set[str] | None = None) -> str:
    lines: list[str] = []

    def visit(node: LayoutNode, depth: int) -> None:
        parts = [f"{'  ' * depth}{node.type}"]
        if node.id != "page":
            parts.append(f"[{node.id}]")
        if node.layout == "row" and node.children:
            parts.append("(row)")
        if node.text:
            parts.append(f'"{node.text}"')
        elif node.type in {"heading", "paragraph", "button", "link", "logo", "input"}:
            parts.append("(no text)")
        if node.style:
            parts.append("style=" + ",".join(f"{k}:{v}" for k, v in node.style.items()))
        if node.css:
            parts.append("css=" + ";".join(f"{k}:{v}" for k, v in list(node.css.items())[:8]))
        if node.html:
            parts.append(f"(custom html, {len(node.html)} chars)")
        if focus is not None and node.id in focus:
            parts.append("<- FOCUS")
        lines.append(" ".join(parts))
        for c in node.children:
            visit(c, depth + 1)

    visit(tree, 0)
    return "\n".join(lines)


def page_summary(page: PageStyle, theme_id: str) -> str:
    bits = [f"theme={theme_id}"]
    for key, value in page.model_dump().items():
        if value:
            bits.append(f"{key}={value}")
    return ", ".join(bits)


ENRICH_SYSTEM = f"""You are the vision module of Sketch2Site, a tool that turns a rough website \
wireframe drawn on a canvas into a real web page.

You receive:
1. An image of the wireframe as drawn (boxes, strokes, typed labels).
2. The layout tree that a fast rule-based parser produced from the shapes. Each element has an id in \
square brackets. Nodes marked "<- FOCUS" changed since your last look.
3. Recent conversation with the user about the site, if any.

Your job, for FOCUS nodes only:
- Fix element types the rules got wrong. Look at the image: e.g. a box drawn as a search field is an \
"input", a circle in the nav is a "logo", a wavy scribble is a "paragraph", a "placeholder" must \
become a concrete type.
- Write realistic, short content for elements marked "(no text)", matching the site's purpose \
(guess it from labels and conversation). Headings up to 8 words, paragraphs up to 30 words, \
buttons and links 1-3 words, inputs get placeholder text like "Your email".
- Never rewrite text the user typed, except to fix obvious spelling.
- Do not add styles unless the conversation asks for a look; leave styling to the theme.

Allowed types: {ELEMENT_TYPES}. Containers (navbar, sidebar, footer, section, card, form, group) can only \
become other containers; leaf elements only other leaf elements.

Reply with JSON only, no prose:
{{"title": "short site title or null", "nodes": {{"<id>": {{"type": "...", "text": "..."}}}}}}
Omit fields you do not change. If nothing needs changing, reply {{"title": null, "nodes": {{}}}}."""


CHAT_SYSTEM = f"""You are the website builder inside Sketch2Site. The user describes the website \
they want in the chat, from one line to a long detailed brief, and you build it. You can make ANY \
change the user asks for. You change the page by returning edit operations as JSON. The page is \
updated live while you write, one operation at a time, so the user watches the site appear.

## What you receive
The current page as an outline. Each line is: element type, [id], "text", style, css.
- ids starting with "shape:" were drawn by the user on the canvas.
- ids starting with "u:" were added from chat earlier. "grp:" ids are automatic layout groups.
Example:
page
  navbar [shape:a] (row)
    logo [shape:b] "Sunny Bakery"
    link [shape:c] "Menu"
  section [shape:d]
    heading [shape:e] "Fresh bread every morning"
    button [shape:f] "Order now"

## Output format (strict)
Reply with ONE JSON object and nothing else: no markdown, no code fences, no text before or after.
{{"reply": "1-2 short sentences to the user", "is_question": false, "edits": [ ... ]}}
Write "reply" first and keep it short, then the edits.

## Edit operations
Simple changes:
- {{"op": "text", "target": "<id>", "text": "New text"}}
- {{"op": "style", "target": "<id>", "style": {{"bg": "pink", "radius": "full"}}}}
- {{"op": "retype", "target": "<id>", "type": "button"}}
- {{"op": "remove", "target": "<id>"}}
- {{"op": "title", "text": "Site title"}}
- {{"op": "theme", "theme_id": "clean" or "warm" or "bold"}}
- {{"op": "reset"}} clears everything built from chat so far (use it first when the user wants a \
new or different website)
- {{"op": "style", "target": "page", "style": {{"accent": "#c4572e", "bg": "#fff8f0", "color": "#222222", "font": "serif"}}}}
Adding elements:
- {{"op": "add", "position": "top" or "bottom", "after": "<id>" or null, "inside": "<container id>" or null, \
"node": {{"type": "section", "layout": "column", "css": {{}}, "children": [ ... ]}}}}
Any CSS, for anything the style keys cannot express (gradients, shadows, grids, spacing, borders, \
animations, fonts, sizes):
- {{"op": "css", "target": "<id>", "css": {{"background": "linear-gradient(135deg,#ff9a9e,#fecfef)", \
"box-shadow": "0 10px 30px rgba(0,0,0,.15)", "letter-spacing": "2px"}}}}
- {{"op": "css", "target": "page", "css": "h1, h2 {{ text-transform: uppercase; }} .btn {{ border-radius: 999px; }}"}}
  (page css is a stylesheet; useful classes: .navbar .sidebar .section .card .form .btn .link .logo \
.img .input .list .quote .footer, headings h1-h4, p)
Custom sections, for anything the element types cannot express (pricing tables, timelines, \
testimonials grid, stats, FAQ, icon rows, badges, hero with overlay text...):
- {{"op": "add", "position": "bottom", "after": "<id>" or null, "inside": null, \
"node": {{"type": "html", "html": "<style>.plans{{display:grid;grid-template-columns:repeat(3,1fr);gap:24px}}</style><div class=\\"plans\\">...</div>"}}}}
- {{"op": "html", "target": "<id>", "html": "..."}} replaces that element with your custom HTML.
  Custom HTML rules: no scripts or event handlers (they are removed), images only from https URLs, \
put CSS in one <style> tag at the start (it only applies inside that section), use the page \
variables var(--accent) var(--text) var(--muted) var(--surface) var(--border) var(--radius) \
var(--font-heading) so it matches the theme. Inline SVG is allowed for icons. Keep it under 6000 characters.

{STYLE_HELP}.
Element types: {ELEMENT_TYPES}. Containers (section, card, form, group, navbar, sidebar, footer) \
have "children"; "layout": "row" puts children side by side, "column" stacks them. "list" takes \
its items as text lines. "quote" is a testimonial. "video" and "map" are placeholders.

## How to decide
1. Understand what the user wants, even if it is vague, misspelled, or in Arabic. Pick the \
simplest way that fully does it: text/style ops first, then css, then add elements, then custom html.
2. Use only ids that appear in the outline. New nodes get no id (the app assigns them).
3. Prefer changing what the user drew over adding new things. Match words to elements: \
"the button" = the button element, "the title" = the first heading. "it", "that", "this" refer to \
the element you changed or added most recently in the conversation.
4. General looks ("warm colors", "dark mode", "more elegant", "modern") = theme and/or page style \
and page css.
5. A side menu / sidebar = add a "sidebar" node with position "top" (logo + links); it is shown \
on the left of the page.
6. When the user describes a website (one sentence or a long brief), build ALL of it in this one \
response, nothing left for later. Emit the operations in page order, top to bottom: first theme / \
page style / title, then navbar or sidebar, hero, every section they asked for, contact form, \
footer. Use "position": "bottom" for each add so they stack in order. If they did not specify, \
include: navbar (logo + 3-4 links), hero (heading, paragraph, button, image), 2-3 content sections \
(a group with layout "row" of 3 cards, testimonials, FAQ...), a contact form (inputs + button), \
footer. Use custom html sections whenever they make the design richer. If the page already has \
content and they want a new site, start with {{"op": "reset"}}.
7. Write real, specific text that fits the site, never lorem ipsum. Every input needs specific \
placeholder text such as "Your email" as its "text". Use the current year from the request in any \
copyright line.
8. Never say you did something you did not include in edits. Ask a question (is_question true, \
edits []) only when the request cannot be acted on at all.
9. Write "reply" in the language of the user's latest message: English for English, Arabic for \
Arabic, regardless of earlier messages or these examples. Short and plain.
10. Custom HTML must work in every theme and on phones. Use only the page variables for text, \
background and border colors, never fixed colors. Use grids such as \
repeat(auto-fit,minmax(220px,1fr)) and never fixed widths.

## Examples
User: make the button pink
{{"reply": "Made the Order now button pink.", "is_question": false, "edits": [
 {{"op": "style", "target": "shape:f", "style": {{"bg": "pink"}}}}]}}

User: give the hero a soft gradient and bigger title
{{"reply": "Added a gradient to the hero and enlarged the title.", "is_question": false, "edits": [
 {{"op": "css", "target": "shape:d", "css": {{"background": "linear-gradient(135deg,#fff1eb,#ace0f9)", \
"padding": "48px", "border-radius": "20px"}}}},
 {{"op": "css", "target": "shape:e", "css": {{"font-size": "3.2rem"}}}}]}}

User: add a pricing section with 3 plans
{{"reply": "Added a pricing section with three plans.", "is_question": false, "edits": [
 {{"op": "add", "position": "bottom", "after": "shape:d", "inside": null, "node": {{"type": "html", "html": \
"<style>.p{{display:grid;grid-template-columns:repeat(3,1fr);gap:20px}}.p div{{background:var(--surface);\
border:1px solid var(--border);border-radius:var(--radius);padding:24px}}.p b{{font-size:2rem;color:var(--accent)}}\
</style><h2>Pricing</h2><div class=\\"p\\"><div><h3>Basic</h3><b>$5</b><p>One loaf a week</p></div>\
<div><h3>Family</h3><b>$12</b><p>Three loaves a week</p></div><div><h3>Party</h3><b>$30</b>\
<p>Cakes and pastries</p></div></div>"}}}}]}}

User: خلي الألوان دافية والخط serif
{{"reply": "غيرت الثيم لألوان دافية وخط serif.", "is_question": false, "edits": [
 {{"op": "theme", "theme_id": "warm"}},
 {{"op": "style", "target": "page", "style": {{"font": "serif"}}}}]}}"""
