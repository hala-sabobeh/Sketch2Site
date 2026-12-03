from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["widgets"])

WIDGET_POLICY = (
    "sandbox allow-scripts allow-forms; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src 'self' data:; font-src data:; form-action 'self'; base-uri 'none'"
)

LOADER = """<!doctype html><meta charset="utf-8"><script>
(function () {
  var bytes = Uint8Array.from(atob(location.hash.slice(1).replace(/-/g, '+').replace(/_/g, '/')),
    function (c) { return c.charCodeAt(0); });
  var widget = JSON.parse(new TextDecoder().decode(bytes));
  var colors = ['bg', 'text', 'accent'].map(function (name) {
    return name + '=' + encodeURIComponent(widget.vars['--' + name] || '');
  }).join('&');
  var orderUrl = location.pathname.replace('/api/public/widget/', '/api/public/orders/') + '?embedded=1&' + colors;
  var vars = Object.keys(widget.vars).map(function (key) { return key + ':' + widget.vars[key]; }).join(';');
  document.open();
  document.write('<!doctype html><html dir="auto"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1"><style>:root{' + vars + '}' +
    'body{margin:0;padding:4px;color:var(--text);font-family:var(--font-body,system-ui)}' +
    'input,button,select{font:inherit}</style></head><body>' + widget.code + '</body></html>');
  document.close();
  document.addEventListener('submit', function (event) {
    var table = event.target.getAttribute('data-table');
    if (table && /^[a-z][a-z0-9_]{0,39}$/.test(table)) {
      event.target.method = 'post';
      event.target.action = orderUrl.replace('/api/public/orders/', '/api/public/records/').replace('?', '/' + table + '?');
    } else if (event.target.hasAttribute('data-order')) {
      event.target.method = 'post';
      event.target.action = orderUrl;
    }
  }, true);
})();
</script>"""


@router.get("/api/public/widget/{project_id}", response_class=HTMLResponse)
def widget_loader(project_id: str) -> HTMLResponse:
    return HTMLResponse(LOADER, headers={
        "Content-Security-Policy": WIDGET_POLICY,
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "public, max-age=3600",
    })
